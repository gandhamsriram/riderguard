"""
RIDERGUARD ML Feature Extractor (Phase 3)
Extracts validated time-domain and frequency-domain (FFT) sliding-window features
from accelerometer, gyroscope, and speed signals.

Reuses Phase 2 processed signals (linear_accel_*, accel_magnitude, gyro_magnitude)
while preserving all raw sensor columns untouched.
"""
import numpy as np
import pandas as pd
from typing import Dict, List, Any, Tuple

# Canonical ordered feature list used by both training and inference.
# Changing this order requires retraining and bumping MODEL_SCHEMA_VERSION.
FEATURE_SCHEMA_VERSION = "1.0"

ML_FEATURE_NAMES: List[str] = [
    "accel_mean",
    "accel_std",
    "accel_rms",
    "accel_max",
    "accel_p2p",
    "accel_energy",
    "linear_accel_mean",
    "linear_accel_std",
    "linear_accel_max",
    "jerk_abs_mean",
    "jerk_abs_max",
    "gyro_mean",
    "gyro_std",
    "gyro_var",
    "gyro_max",
    "accel_gyro_corr",
    "speed_mean",
    "speed_change_rate_mean",
    "speed_change_rate_min",
    "speed_post_drop_ratio",
    "fft_dom_freq_hz",
    "fft_spectral_energy",
    "fft_high_freq_ratio",
]

# Human-readable labels for Explainable AI tooltips and reports
FEATURE_LABELS: Dict[str, str] = {
    "accel_mean": "Mean Acceleration (g)",
    "accel_std": "Acceleration Variability (g)",
    "accel_rms": "Acceleration RMS (g)",
    "accel_max": "Peak Acceleration (g)",
    "accel_p2p": "Peak-to-Peak Acceleration (g)",
    "accel_energy": "Acceleration Signal Energy",
    "linear_accel_mean": "Mean Linear Accel (no gravity, g)",
    "linear_accel_std": "Linear Accel Variability (g)",
    "linear_accel_max": "Peak Linear Accel (g)",
    "jerk_abs_mean": "Mean |Jerk| (g/s)",
    "jerk_abs_max": "Peak |Jerk| (g/s)",
    "gyro_mean": "Mean Angular Rate (deg/s)",
    "gyro_std": "Angular Rate Std (deg/s)",
    "gyro_var": "Angular Rate Variance",
    "gyro_max": "Peak Angular Rate (deg/s)",
    "accel_gyro_corr": "Accel–Gyro Correlation",
    "speed_mean": "Mean Speed (km/h)",
    "speed_change_rate_mean": "Mean Speed Change (km/h/s)",
    "speed_change_rate_min": "Max Deceleration Rate (km/h/s)",
    "speed_post_drop_ratio": "Post-Window Speed Ratio",
    "fft_dom_freq_hz": "Dominant Frequency (Hz)",
    "fft_spectral_energy": "FFT Spectral Energy",
    "fft_high_freq_ratio": "High-Frequency Energy Ratio",
}


def estimate_sampling_hz(df: pd.DataFrame, default_hz: float = 10.0) -> float:
    """Estimate sampling frequency safely from timestamps."""
    if "timestamp" not in df.columns or df["timestamp"].isna().all():
        return default_hz
    deltas = df["timestamp"].diff().dt.total_seconds().dropna()
    pos = deltas[deltas > 0]
    if len(pos) < 2:
        return default_hz
    med = float(pos.median())
    if med <= 0 or np.isnan(med):
        return default_hz
    return float(min(100.0, max(0.5, 1.0 / med)))


def _safe_stat(arr: np.ndarray, fn, default: float = 0.0) -> float:
    valid = arr[np.isfinite(arr)]
    if len(valid) == 0:
        return default
    val = float(fn(valid))
    return val if np.isfinite(val) else default


def extract_window_features(
    window_df: pd.DataFrame,
    sampling_hz: float = 10.0,
) -> Dict[str, float]:
    """
    Extract all canonical ML features from a single sensor window.
    Handles missing channels gracefully by returning 0.0 for unavailable signals.
    """
    # Acceleration magnitude (raw gravity-inclusive)
    if "accel_magnitude" in window_df.columns:
        accel = window_df["accel_magnitude"].to_numpy(dtype=float)
    elif all(c in window_df.columns for c in ("accel_x", "accel_y", "accel_z")):
        accel = np.sqrt(
            window_df["accel_x"].to_numpy(dtype=float) ** 2
            + window_df["accel_y"].to_numpy(dtype=float) ** 2
            + window_df["accel_z"].to_numpy(dtype=float) ** 2
        )
    else:
        accel = np.array([], dtype=float)

    accel_valid = accel[np.isfinite(accel)]
    accel_mean = _safe_stat(accel_valid, np.mean, 0.0)
    accel_std = _safe_stat(accel_valid, np.std, 0.0)
    accel_rms = float(np.sqrt(np.mean(accel_valid ** 2))) if len(accel_valid) else 0.0
    accel_max = _safe_stat(accel_valid, np.max, 0.0)
    accel_p2p = float(np.max(accel_valid) - np.min(accel_valid)) if len(accel_valid) else 0.0
    accel_energy = float(np.mean(accel_valid ** 2)) if len(accel_valid) else 0.0

    # Gravity-removed linear acceleration (Phase 2)
    if "linear_accel_magnitude" in window_df.columns:
        lin = window_df["linear_accel_magnitude"].to_numpy(dtype=float)
        lin_valid = lin[np.isfinite(lin)]
    else:
        lin_valid = np.array([], dtype=float)
    linear_accel_mean = _safe_stat(lin_valid, np.mean, 0.0)
    linear_accel_std = _safe_stat(lin_valid, np.std, 0.0)
    linear_accel_max = _safe_stat(lin_valid, np.max, 0.0)

    # Jerk statistics
    if "linear_accel_jerk" in window_df.columns and window_df["linear_accel_jerk"].notna().any():
        jerk = np.abs(window_df["linear_accel_jerk"].to_numpy(dtype=float))
    elif "accel_jerk" in window_df.columns and window_df["accel_jerk"].notna().any():
        jerk = np.abs(window_df["accel_jerk"].to_numpy(dtype=float))
    elif len(accel_valid) >= 2:
        jerk = np.abs(np.diff(accel_valid) * sampling_hz)
    else:
        jerk = np.array([], dtype=float)
    jerk_abs_mean = _safe_stat(jerk, np.mean, 0.0)
    jerk_abs_max = _safe_stat(jerk, np.max, 0.0)

    # Gyroscope magnitude
    if "gyro_magnitude" in window_df.columns:
        gyro = window_df["gyro_magnitude"].to_numpy(dtype=float)
    elif all(c in window_df.columns for c in ("gyro_x", "gyro_y", "gyro_z")):
        gyro = np.sqrt(
            window_df["gyro_x"].to_numpy(dtype=float) ** 2
            + window_df["gyro_y"].to_numpy(dtype=float) ** 2
            + window_df["gyro_z"].to_numpy(dtype=float) ** 2
        )
    else:
        gyro = np.array([], dtype=float)
    gyro_valid = gyro[np.isfinite(gyro)]
    gyro_mean = _safe_stat(gyro_valid, np.mean, 0.0)
    gyro_std = _safe_stat(gyro_valid, np.std, 0.0)
    gyro_var = _safe_stat(gyro_valid, np.var, 0.0)
    gyro_max = _safe_stat(gyro_valid, np.max, 0.0)

    # Accel-Gyro Pearson correlation
    accel_gyro_corr = 0.0
    if len(accel) > 3 and len(gyro) == len(accel):
        both = np.isfinite(accel) & np.isfinite(gyro)
        if both.sum() > 3:
            a_sub, g_sub = accel[both], gyro[both]
            if np.std(a_sub) > 1e-6 and np.std(g_sub) > 1e-6:
                c = float(np.corrcoef(a_sub, g_sub)[0, 1])
                accel_gyro_corr = c if np.isfinite(c) else 0.0

    # Speed features
    if "speed" in window_df.columns:
        speed = window_df["speed"].to_numpy(dtype=float)
        spd_valid = speed[np.isfinite(speed)]
    else:
        spd_valid = np.array([], dtype=float)

    speed_mean = _safe_stat(spd_valid, np.mean, 0.0)
    if "speed_change_rate" in window_df.columns and window_df["speed_change_rate"].notna().any():
        scr = window_df["speed_change_rate"].to_numpy(dtype=float)
    elif len(spd_valid) >= 2:
        scr = np.diff(spd_valid) * sampling_hz
    else:
        scr = np.array([], dtype=float)
    speed_change_rate_mean = _safe_stat(scr, np.mean, 0.0)
    speed_change_rate_min = _safe_stat(scr, np.min, 0.0)

    if len(spd_valid) >= 2:
        initial_spd = float(np.max(spd_valid[: max(1, len(spd_valid) // 2)]))
        end_spd = float(np.mean(spd_valid[-max(1, len(spd_valid) // 3) :]))
        speed_post_drop_ratio = float(end_spd / initial_spd) if initial_spd > 2.0 else 1.0
    else:
        speed_post_drop_ratio = 1.0

    # Frequency-domain features (FFT on linear accel if available, else raw centered)
    fft_sig = lin_valid if len(lin_valid) >= 4 else (accel_valid - accel_mean if len(accel_valid) >= 4 else np.array([]))
    fft_dom_freq_hz = 0.0
    fft_spectral_energy = 0.0
    fft_high_freq_ratio = 0.0
    if len(fft_sig) >= 4:
        centered = fft_sig - np.mean(fft_sig)
        spectrum = np.abs(np.fft.rfft(centered))
        freqs = np.fft.rfftfreq(len(centered), d=1.0 / max(0.5, sampling_hz))
        power = spectrum ** 2
        total_power = float(np.sum(power[1:])) if len(power) > 1 else 0.0
        fft_spectral_energy = float(total_power / len(centered))
        if total_power > 1e-9 and len(power) > 1:
            dom_idx = int(np.argmax(power[1:])) + 1
            fft_dom_freq_hz = float(freqs[dom_idx])
            nyq = max(0.5, sampling_hz / 2.0)
            high_mask = freqs >= (nyq * 0.4)
            fft_high_freq_ratio = float(np.sum(power[high_mask]) / total_power)

    return {
        "accel_mean": accel_mean,
        "accel_std": accel_std,
        "accel_rms": accel_rms,
        "accel_max": accel_max,
        "accel_p2p": accel_p2p,
        "accel_energy": accel_energy,
        "linear_accel_mean": linear_accel_mean,
        "linear_accel_std": linear_accel_std,
        "linear_accel_max": linear_accel_max,
        "jerk_abs_mean": jerk_abs_mean,
        "jerk_abs_max": jerk_abs_max,
        "gyro_mean": gyro_mean,
        "gyro_std": gyro_std,
        "gyro_var": gyro_var,
        "gyro_max": gyro_max,
        "accel_gyro_corr": accel_gyro_corr,
        "speed_mean": speed_mean,
        "speed_change_rate_mean": speed_change_rate_mean,
        "speed_change_rate_min": speed_change_rate_min,
        "speed_post_drop_ratio": speed_post_drop_ratio,
        "fft_dom_freq_hz": fft_dom_freq_hz,
        "fft_spectral_energy": fft_spectral_energy,
        "fft_high_freq_ratio": fft_high_freq_ratio,
    }


def extract_sliding_windows(
    enriched_df: pd.DataFrame,
    window_seconds: float = 2.0,
    stride_seconds: float = 1.0,
    sampling_hz: float = 0.0,
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """
    Slice an enriched trip DataFrame into sliding windows and extract ML features.
    Returns (features_df, window_metadata_list).
    """
    if enriched_df is None or len(enriched_df) == 0:
        return pd.DataFrame(columns=ML_FEATURE_NAMES), []

    hz = sampling_hz if sampling_hz > 0 else estimate_sampling_hz(enriched_df)
    win_size = max(4, min(len(enriched_df), int(round(window_seconds * hz))))
    stride = max(1, int(round(stride_seconds * hz)))

    feature_rows: List[Dict[str, float]] = []
    meta_rows: List[Dict[str, Any]] = []

    n = len(enriched_df)
    starts = list(range(0, max(1, n - win_size + 1), stride))
    if not starts:
        starts = [0]

    for start in starts:
        end = min(n, start + win_size)
        wdf = enriched_df.iloc[start:end]
        feats = extract_window_features(wdf, sampling_hz=hz)
        feature_rows.append(feats)

        first_row = wdf.iloc[0]
        last_row = wdf.iloc[-1]
        start_row_idx = int(first_row["row_index"]) if "row_index" in wdf.columns and pd.notna(first_row["row_index"]) else start
        end_row_idx = int(last_row["row_index"]) if "row_index" in wdf.columns and pd.notna(last_row["row_index"]) else end - 1

        ts = str(first_row["timestamp"]) if "timestamp" in wdf.columns and pd.notna(first_row["timestamp"]) else None
        mid_row = wdf.iloc[len(wdf) // 2]
        gps_lat = None
        gps_lon = None
        if "gps_lat" in wdf.columns and "gps_lon" in wdf.columns:
            la, lo = mid_row.get("gps_lat"), mid_row.get("gps_lon")
            if pd.notna(la) and pd.notna(lo) and -90 <= float(la) <= 90 and -180 <= float(lo) <= 180:
                gps_lat, gps_lon = round(float(la), 6), round(float(lo), 6)

        meta_rows.append({
            "window_index": len(meta_rows),
            "start_row": start_row_idx,
            "end_row": end_row_idx,
            "row_index": (start_row_idx + end_row_idx) // 2,
            "timestamp": ts,
            "gps_lat": gps_lat,
            "gps_lon": gps_lon,
            "sampling_hz": round(hz, 2),
        })

    features_df = pd.DataFrame(feature_rows, columns=ML_FEATURE_NAMES)
    features_df = features_df.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return features_df, meta_rows


def validate_feature_matrix(features_df: pd.DataFrame) -> Dict[str, Any]:
    """Validate extracted ML feature matrix before training or inference."""
    missing_cols = [c for c in ML_FEATURE_NAMES if c not in features_df.columns]
    n_nan = int(features_df.isna().sum().sum()) if len(features_df) else 0
    n_inf = int(np.isinf(features_df.to_numpy(dtype=float)).sum()) if len(features_df) and not missing_cols else 0
    valid = len(missing_cols) == 0 and n_nan == 0 and n_inf == 0 and len(features_df) > 0
    return {
        "valid": valid,
        "row_count": int(len(features_df)),
        "feature_count": int(len(features_df.columns)),
        "missing_columns": missing_cols,
        "nan_count": n_nan,
        "inf_count": n_inf,
        "schema_version": FEATURE_SCHEMA_VERSION,
    }
