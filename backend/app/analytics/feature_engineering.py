"""
RIDERGUARD Feature Engineering
Extracts behavioral features from sensor readings for riding analysis.

All feature calculations are documented here with their mathematical definitions,
assumptions, and unit dependencies.
"""
import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple, Any


def normalize_to_canonical(
    df: pd.DataFrame,
    mapping: Dict[str, str],
    units: Dict[str, str],
) -> pd.DataFrame:
    """
    Create a canonical DataFrame with normalized columns and units.
    Sensor values are converted to standard internal units:
    - Acceleration: g (1g ≈ 9.81 m/s²)
    - Gyroscope: deg/s
    - Speed: km/h
    - GPS: decimal degrees

    Returns a new DataFrame with canonical column names and numeric types.
    """
    canonical = pd.DataFrame()

    # Timestamp
    if "timestamp" in mapping and mapping["timestamp"] in df.columns:
        ts_col = df[mapping["timestamp"]]
        # Try to parse timestamps
        try:
            canonical["timestamp"] = pd.to_datetime(ts_col, errors="coerce", format="mixed")
        except Exception:
            canonical["timestamp"] = pd.to_datetime(ts_col, errors="coerce")
    else:
        # Create synthetic row indices as timestamp proxy
        canonical["timestamp"] = pd.NaT

    # Numeric sensor columns
    accel_cols = ["accel_x", "accel_y", "accel_z"]
    gyro_cols = ["gyro_x", "gyro_y", "gyro_z"]
    gps_cols = ["gps_lat", "gps_lon", "gps_alt"]
    other_numeric = ["speed"]

    for field in accel_cols + gyro_cols + gps_cols + other_numeric + ["label", "braking", "rider_id", "trip_id"]:
        if field in mapping and mapping[field] in df.columns:
            raw = df[mapping[field]]
            if field in ["label", "braking", "rider_id", "trip_id"]:
                canonical[field] = raw
            else:
                canonical[field] = pd.to_numeric(raw, errors="coerce")

    # Unit conversions
    accel_unit = units.get("accel", "g")
    gyro_unit = units.get("gyro", "deg/s")
    speed_unit = units.get("speed", "km/h")

    # Convert acceleration to g if given in m/s²
    if accel_unit == "m/s2":
        for col in accel_cols:
            if col in canonical.columns:
                canonical[col] = canonical[col] / 9.80665

    # Convert gyroscope to deg/s if given in rad/s
    if gyro_unit == "rad/s":
        for col in gyro_cols:
            if col in canonical.columns:
                canonical[col] = canonical[col] * (180.0 / np.pi)

    # Convert speed to km/h if given in m/s
    if speed_unit == "m/s":
        if "speed" in canonical.columns:
            canonical["speed"] = canonical["speed"] * 3.6

    # Row index for reference
    canonical["row_index"] = range(len(canonical))

    return canonical


def compute_accel_magnitude(df: pd.DataFrame) -> pd.Series:
    """
    Compute acceleration magnitude from three axes.

    Formula: accel_mag = sqrt(ax² + ay² + az²)

    Note: If readings include gravitational acceleration (typical for MEMS
    accelerometers), the resting magnitude is approximately 1g. The magnitude
    alone does not distinguish linear acceleration from gravitational acceleration
    without additional processing (e.g., a high-pass filter or complementary filter).

    This function documents the raw magnitude. Downstream analysis should account
    for the expected gravitational component when interpreting thresholds.

    Units: same as input (g after normalization)
    """
    has_all = all(c in df.columns for c in ["accel_x", "accel_y", "accel_z"])
    if not has_all:
        return pd.Series(np.nan, index=df.index)

    return np.sqrt(df["accel_x"] ** 2 + df["accel_y"] ** 2 + df["accel_z"] ** 2)


def compute_gyro_magnitude(df: pd.DataFrame) -> pd.Series:
    """
    Compute gyroscope magnitude from three axes.

    Formula: gyro_mag = sqrt(gx² + gy² + gz²)

    Units: deg/s after normalization
    """
    has_all = all(c in df.columns for c in ["gyro_x", "gyro_y", "gyro_z"])
    if not has_all:
        return pd.Series(np.nan, index=df.index)

    return np.sqrt(df["gyro_x"] ** 2 + df["gyro_y"] ** 2 + df["gyro_z"] ** 2)


def compute_time_deltas(df: pd.DataFrame) -> pd.Series:
    """
    Compute time deltas between consecutive samples in seconds.
    Returns NaN for the first sample.
    """
    if "timestamp" not in df.columns or df["timestamp"].isna().all():
        return pd.Series(np.nan, index=df.index)

    deltas = df["timestamp"].diff().dt.total_seconds()
    return deltas


def compute_jerk(values: pd.Series, time_deltas: pd.Series) -> pd.Series:
    """
    Compute jerk (rate of change of acceleration) from a series.
    Jerk = d(acceleration)/dt

    Units: g/s (when acceleration is in g and time in seconds)
    """
    accel_change = values.diff()
    # Avoid division by zero or negative time
    safe_dt = time_deltas.replace(0, np.nan)
    safe_dt = safe_dt.where(safe_dt > 0, np.nan)
    return accel_change / safe_dt


def compute_speed_change(df: pd.DataFrame, time_deltas: pd.Series) -> pd.Series:
    """
    Compute speed change rate (deceleration/acceleration) from timestamped speed.
    Returns change in km/h per second.
    """
    if "speed" not in df.columns:
        return pd.Series(np.nan, index=df.index)

    speed_change = df["speed"].diff()
    safe_dt = time_deltas.replace(0, np.nan)
    safe_dt = safe_dt.where(safe_dt > 0, np.nan)
    return speed_change / safe_dt


def extract_features(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Extract behavioral features from the canonical DataFrame.
    Returns a dictionary of computed features and enriched DataFrame.

    Features computed:
    - accel_magnitude: sqrt(ax² + ay² + az²)
    - gyro_magnitude: sqrt(gx² + gy² + gz²)
    - time_delta_s: seconds between consecutive samples
    - accel_jerk: rate of change of acceleration magnitude (g/s)
    - speed_change_rate: speed change per second (km/h/s)
    - rolling statistics (mean, std, max) over windows
    """
    features = {}
    enriched = df.copy()

    # Acceleration magnitude
    enriched["accel_magnitude"] = compute_accel_magnitude(df)
    features["has_accel"] = not enriched["accel_magnitude"].isna().all()

    # Gyroscope magnitude
    enriched["gyro_magnitude"] = compute_gyro_magnitude(df)
    features["has_gyro"] = not enriched["gyro_magnitude"].isna().all()

    # Time deltas
    enriched["time_delta_s"] = compute_time_deltas(df)
    features["has_timestamps"] = not enriched["time_delta_s"].isna().all()

    # Speed availability
    features["has_speed"] = "speed" in df.columns and not df["speed"].isna().all()

    # GPS availability
    features["has_gps"] = (
        "gps_lat" in df.columns
        and "gps_lon" in df.columns
        and not df["gps_lat"].isna().all()
        and not df["gps_lon"].isna().all()
    )

    # Labels availability
    features["has_labels"] = "label" in df.columns and not df["label"].isna().all()

    # Jerk (rate of change of acceleration)
    if features["has_accel"] and features["has_timestamps"]:
        # Apply 3-sample centered smoothing to filter single-sample sensor quantization noise
        smoothed_accel = enriched["accel_magnitude"].rolling(3, min_periods=1, center=True).mean()
        enriched["accel_jerk"] = compute_jerk(
            smoothed_accel, enriched["time_delta_s"]
        )
    else:
        enriched["accel_jerk"] = np.nan

    # Speed change rate
    if features["has_speed"] and features["has_timestamps"]:
        smoothed_speed = df["speed"].rolling(3, min_periods=1, center=True).mean()
        speed_df = pd.DataFrame({"speed": smoothed_speed}, index=df.index)
        enriched["speed_change_rate"] = compute_speed_change(speed_df, enriched["time_delta_s"])
    else:
        enriched["speed_change_rate"] = np.nan

    # Rolling statistics (window of 10 samples or 10% of data, whichever is smaller)
    window_size = min(10, max(3, len(df) // 10))

    if features["has_accel"]:
        enriched["accel_mag_rolling_mean"] = (
            enriched["accel_magnitude"].rolling(window=window_size, min_periods=1).mean()
        )
        enriched["accel_mag_rolling_std"] = (
            enriched["accel_magnitude"].rolling(window=window_size, min_periods=1).std()
        )
        enriched["accel_mag_rolling_max"] = (
            enriched["accel_magnitude"].rolling(window=window_size, min_periods=1).max()
        )

        # Summary statistics
        accel_valid = enriched["accel_magnitude"].dropna()
        if len(accel_valid) > 0:
            features["accel_mean"] = float(accel_valid.mean())
            features["accel_std"] = float(accel_valid.std())
            features["accel_max"] = float(accel_valid.max())
            features["accel_min"] = float(accel_valid.min())
            features["accel_p95"] = float(accel_valid.quantile(0.95))
            features["accel_p99"] = float(accel_valid.quantile(0.99))

    if features["has_gyro"]:
        enriched["gyro_mag_rolling_mean"] = (
            enriched["gyro_magnitude"].rolling(window=window_size, min_periods=1).mean()
        )
        enriched["gyro_mag_rolling_std"] = (
            enriched["gyro_magnitude"].rolling(window=window_size, min_periods=1).std()
        )

        gyro_valid = enriched["gyro_magnitude"].dropna()
        if len(gyro_valid) > 0:
            features["gyro_mean"] = float(gyro_valid.mean())
            features["gyro_std"] = float(gyro_valid.std())
            features["gyro_max"] = float(gyro_valid.max())
            features["gyro_p95"] = float(gyro_valid.quantile(0.95))
            features["gyro_p99"] = float(gyro_valid.quantile(0.99))

    if features["has_speed"]:
        speed_valid = df["speed"].dropna()
        if len(speed_valid) > 0:
            features["speed_mean"] = float(speed_valid.mean())
            features["speed_max"] = float(speed_valid.max())
            features["speed_std"] = float(speed_valid.std())

    # Sampling statistics
    if features["has_timestamps"]:
        td_valid = enriched["time_delta_s"].dropna()
        if len(td_valid) > 0:
            td_positive = td_valid[td_valid > 0]
            if len(td_positive) > 0:
                features["sampling_mean_s"] = float(td_positive.mean())
                features["sampling_std_s"] = float(td_positive.std())
                features["sampling_min_s"] = float(td_positive.min())
                features["sampling_max_s"] = float(td_positive.max())
                # Flag irregular sampling
                if td_positive.std() > td_positive.mean() * 0.5:
                    features["irregular_sampling"] = True
                else:
                    features["irregular_sampling"] = False

    features["total_samples"] = len(df)
    features["valid_accel_samples"] = int(enriched["accel_magnitude"].notna().sum()) if features["has_accel"] else 0
    features["valid_gyro_samples"] = int(enriched["gyro_magnitude"].notna().sum()) if features["has_gyro"] else 0

    # Phase 2: Advanced signal processing (gravity removal, optional orientation, resampled stats)
    # Raw columns (accel_x/y/z, accel_magnitude) remain completely untouched.
    if features["has_accel"]:
        from app.analytics.signal_processing import process_signals
        enriched, sp_meta = process_signals(enriched)
        features["signal_processing"] = sp_meta
        if sp_meta.get("gravity_removed"):
            features["linear_accel_mean"] = sp_meta.get("linear_accel_mean_g")
            features["linear_accel_max"] = sp_meta.get("linear_accel_max_g")
            features["linear_accel_std"] = sp_meta.get("linear_accel_std_g")
        if sp_meta.get("orientation_estimated"):
            features["has_orientation"] = True
        else:
            features["has_orientation"] = False
    else:
        features["has_orientation"] = False
        features["signal_processing"] = {
            "gravity_removed": False,
            "orientation_estimated": False,
            "orientation_note": "Orientation estimation unavailable: missing 3-axis accelerometer.",
            "resampling_applied": False,
        }

    return {"features": features, "enriched_df": enriched}
