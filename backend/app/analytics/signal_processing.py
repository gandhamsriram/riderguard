"""
RIDERGUARD Advanced Signal Processing (Phase 2)
Provides gravity removal, optional orientation estimation, uniform timestamp
resampling, and improved linear acceleration / jerk features.

Strict principle: RAW sensor columns (accel_x, accel_y, accel_z, accel_magnitude)
are ALWAYS preserved untouched alongside processed columns (linear_accel_*,
gravity_*, tilt_*).
"""
import numpy as np
import pandas as pd
from typing import Dict, Any, Tuple


def _estimate_sampling_hz(df: pd.DataFrame) -> Tuple[float, bool]:
    """
    Estimate median sampling frequency (Hz) from timestamps.
    Returns (freq_hz, is_irregular).
    """
    if "timestamp" not in df.columns or df["timestamp"].isna().all():
        return 0.0, False

    deltas = df["timestamp"].diff().dt.total_seconds().dropna()
    positive = deltas[deltas > 0]
    if len(positive) < 2:
        return 0.0, False

    median_dt = float(positive.median())
    mean_dt = float(positive.mean())
    std_dt = float(positive.std())
    if median_dt <= 0:
        return 0.0, False

    is_irregular = bool(mean_dt > 0 and std_dt > mean_dt * 0.5)
    freq_hz = min(100.0, max(0.5, 1.0 / median_dt))
    return freq_hz, is_irregular


def apply_gravity_removal(df: pd.DataFrame, alpha: float = 0.8) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Separate gravity from raw triaxial acceleration using a causal exponential
    moving average (low-pass filter for gravity, high-pass residual for linear accel).

    Preserves raw accel_x/y/z and accel_magnitude.
    Adds:
      - gravity_x, gravity_y, gravity_z
      - linear_accel_x, linear_accel_y, linear_accel_z
      - linear_accel_magnitude
    """
    out = df.copy()
    meta: Dict[str, Any] = {
        "gravity_removed": False,
        "gravity_filter_alpha": alpha,
        "gravity_method": "ema_low_pass_high_pass_v1",
    }

    accel_cols = ["accel_x", "accel_y", "accel_z"]
    if not all(c in out.columns for c in accel_cols):
        return out, meta

    if out[accel_cols].isna().all().any():
        return out, meta

    # Use forward/backward fill on temporary copies so NaNs don't break filter state
    ax = out["accel_x"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    ay = out["accel_y"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    az = out["accel_z"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)

    n = len(ax)
    if n == 0:
        return out, meta

    gx = np.empty(n, dtype=float)
    gy = np.empty(n, dtype=float)
    gz = np.empty(n, dtype=float)

    gx[0], gy[0], gz[0] = ax[0], ay[0], az[0]
    one_minus_a = 1.0 - alpha

    for i in range(1, n):
        gx[i] = alpha * gx[i - 1] + one_minus_a * ax[i]
        gy[i] = alpha * gy[i - 1] + one_minus_a * ay[i]
        gz[i] = alpha * gz[i - 1] + one_minus_a * az[i]

    lx = ax - gx
    ly = ay - gy
    lz = az - gz

    # Mask back rows where original raw reading was missing
    for raw_col, lin_arr, grav_arr, lin_col, grav_col in (
        ("accel_x", lx, gx, "linear_accel_x", "gravity_x"),
        ("accel_y", ly, gy, "linear_accel_y", "gravity_y"),
        ("accel_z", lz, gz, "linear_accel_z", "gravity_z"),
    ):
        raw_na = out[raw_col].isna().to_numpy()
        lin_copy = lin_arr.copy()
        grav_copy = grav_arr.copy()
        lin_copy[raw_na] = np.nan
        grav_copy[raw_na] = np.nan
        out[grav_col] = grav_copy
        out[lin_col] = lin_copy

    out["linear_accel_magnitude"] = np.sqrt(
        out["linear_accel_x"] ** 2 + out["linear_accel_y"] ** 2 + out["linear_accel_z"] ** 2
    )

    meta["gravity_removed"] = True
    lin_valid = out["linear_accel_magnitude"].dropna()
    if len(lin_valid) > 0:
        meta["linear_accel_mean_g"] = round(float(lin_valid.mean()), 4)
        meta["linear_accel_max_g"] = round(float(lin_valid.max()), 4)
        meta["linear_accel_std_g"] = round(float(lin_valid.std()), 4)

    return out, meta


def estimate_orientation(df: pd.DataFrame, comp_alpha: float = 0.96) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Estimate roll and pitch angles (degrees) using a complementary filter when
    BOTH 3-axis accelerometer and 3-axis gyroscope + timestamps are available.

    When gyroscope or timestamps are absent, orientation estimation is explicitly
    marked unavailable (never fabricated).
    """
    out = df.copy()
    has_accel = all(c in out.columns and not out[c].isna().all() for c in ("accel_x", "accel_y", "accel_z"))
    has_gyro = all(c in out.columns and not out[c].isna().all() for c in ("gyro_x", "gyro_y", "gyro_z"))
    has_dt = "time_delta_s" in out.columns and not out["time_delta_s"].isna().all()

    meta: Dict[str, Any] = {
        "orientation_estimated": False,
        "orientation_method": None,
        "orientation_note": None,
    }

    if not has_accel:
        meta["orientation_note"] = "Orientation estimation unavailable: missing 3-axis accelerometer."
        return out, meta

    if not (has_gyro and has_dt):
        meta["orientation_note"] = (
            "Orientation estimation unavailable: requires 3-axis gyroscope and valid timestamps "
            "for complementary filter fusion."
        )
        return out, meta

    ax = out["accel_x"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    ay = out["accel_y"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    az = out["accel_z"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    gx = out["gyro_x"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    gy = out["gyro_y"].interpolate(method="linear", limit=5).ffill().bfill().to_numpy(dtype=float)
    dt = out["time_delta_s"].fillna(0.1).clip(lower=0.001, upper=2.0).to_numpy(dtype=float)

    n = len(ax)
    if n < 2:
        meta["orientation_note"] = "Orientation estimation unavailable: insufficient samples."
        return out, meta

    # Accelerometer-derived roll/pitch (degrees)
    accel_roll = np.degrees(np.arctan2(ay, az))
    accel_pitch = np.degrees(np.arctan2(-ax, np.sqrt(ay ** 2 + az ** 2)))

    roll = np.empty(n, dtype=float)
    pitch = np.empty(n, dtype=float)
    roll[0] = accel_roll[0]
    pitch[0] = accel_pitch[0]

    for i in range(1, n):
        gyro_roll = roll[i - 1] + gx[i] * dt[i]
        gyro_pitch = pitch[i - 1] + gy[i] * dt[i]
        roll[i] = comp_alpha * gyro_roll + (1.0 - comp_alpha) * accel_roll[i]
        pitch[i] = comp_alpha * gyro_pitch + (1.0 - comp_alpha) * accel_pitch[i]

    out["estimated_roll_deg"] = np.round(roll, 2)
    out["estimated_pitch_deg"] = np.round(pitch, 2)

    meta["orientation_estimated"] = True
    meta["orientation_method"] = f"complementary_filter_alpha_{comp_alpha}"
    meta["orientation_note"] = "Roll/pitch estimated via complementary filter (accel + gyro fusion)."
    meta["roll_abs_max_deg"] = round(float(np.nanmax(np.abs(roll))), 2)
    meta["pitch_abs_max_deg"] = round(float(np.nanmax(np.abs(pitch))), 2)

    return out, meta


def compute_uniform_resampled_stats(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compute uniform-grid resampled jerk/acceleration diagnostics when timestamps
    are irregular or contain gaps. Does NOT alter raw row indices.
    """
    info: Dict[str, Any] = {
        "resampling_applied": False,
        "target_hz": None,
        "irregular_sampling_detected": False,
        "resampled_sample_count": 0,
    }

    freq_hz, is_irregular = _estimate_sampling_hz(df)
    if freq_hz <= 0 or "timestamp" not in df.columns:
        return info

    info["target_hz"] = round(freq_hz, 2)
    info["irregular_sampling_detected"] = is_irregular

    # Only build resampled diagnostic grid when there are valid timestamps and accel data
    target_col = "linear_accel_magnitude" if "linear_accel_magnitude" in df.columns else "accel_magnitude"
    if target_col not in df.columns:
        return info

    sub = df[["timestamp", target_col]].dropna(subset=["timestamp"]).copy()
    if len(sub) < 5:
        return info

    sub = sub.sort_values("timestamp").drop_duplicates(subset=["timestamp"])
    sub = sub.set_index("timestamp")

    period_ms = max(10, int(round(1000.0 / freq_hz)))
    try:
        # Cap resampled grid size to prevent memory bloat on huge spans
        span_s = (sub.index[-1] - sub.index[0]).total_seconds()
        if span_s <= 0 or (span_s * freq_hz) > 100_000:
            return info

        resampled = sub[target_col].resample(f"{period_ms}ms").mean().interpolate(method="linear", limit=3)
        valid = resampled.dropna()
        if len(valid) < 3:
            return info

        dt_s = period_ms / 1000.0
        jerk_vals = valid.diff().dropna() / dt_s

        info["resampling_applied"] = True
        info["resampled_sample_count"] = int(len(valid))
        if len(jerk_vals) > 0:
            info["resampled_jerk_abs_max_g_s"] = round(float(jerk_vals.abs().max()), 3)
            info["resampled_jerk_abs_p95_g_s"] = round(float(jerk_vals.abs().quantile(0.95)), 3)
    except Exception:
        return info

    return info


def process_signals(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Run full Phase 2 signal processing pipeline without mutating raw sensor columns.
    Returns (processed_df, processing_metadata).
    """
    processed, grav_meta = apply_gravity_removal(df)
    processed, orient_meta = estimate_orientation(processed)
    resample_meta = compute_uniform_resampled_stats(processed)

    # Improved linear jerk computed from gravity-removed magnitude when available
    if "linear_accel_magnitude" in processed.columns and "time_delta_s" in processed.columns:
        smoothed_lin = processed["linear_accel_magnitude"].rolling(3, min_periods=1, center=True).mean()
        safe_dt = processed["time_delta_s"].replace(0, np.nan)
        safe_dt = safe_dt.where(safe_dt > 0, np.nan)
        processed["linear_accel_jerk"] = smoothed_lin.diff() / safe_dt
    else:
        processed["linear_accel_jerk"] = np.nan

    metadata: Dict[str, Any] = {
        **grav_meta,
        **orient_meta,
        **resample_meta,
    }
    return processed, metadata
