"""
RIDERGUARD Event Detection
Detects riding events from enriched sensor data using configurable rule-based methods.

Detection Method: Rule-Based Threshold Analysis (v0.1)

This is a prototype rule-based detector. It is NOT a validated classifier.
Thresholds are initial estimates that should be calibrated with real-world data.

Phase 1 Upgrade: Vectorized NumPy/Pandas filtering replaces full-DataFrame
iterrows() scans while preserving identical event semantics and clustering.
Valid GPS coordinates (when present) are attached to event supporting_data.
"""
import pandas as pd
import numpy as np
import uuid
from typing import Dict, List, Any, Optional
from app.core.config import settings
from app.schemas.models import DetectedEvent, EventCategory, EventSeverity


def detect_events(
    enriched_df: pd.DataFrame,
    features: Dict[str, Any],
    config: Optional[Dict[str, Any]] = None,
) -> List[DetectedEvent]:
    """
    Run all event detectors on the enriched DataFrame.
    Returns a list of DetectedEvent objects sorted by row index.
    """
    if config is None:
        config = _get_default_config()

    events: List[DetectedEvent] = []

    if features.get("has_accel"):
        events.extend(_detect_high_acceleration(enriched_df, config))
        if features.get("has_timestamps"):
            events.extend(_detect_sudden_braking_accel(enriched_df, config))

    if features.get("has_gyro"):
        events.extend(_detect_abrupt_rotation(enriched_df, config))

    if features.get("has_accel") and features.get("has_gyro"):
        events.extend(_detect_suspected_impact(enriched_df, config))

    if features.get("has_speed") and features.get("has_timestamps"):
        events.extend(_detect_speed_anomaly(enriched_df, config))

    if features.get("has_accel"):
        events.extend(_detect_instability(enriched_df, features, config))

    # Cluster adjacent sample-level events of the same category into a single episode
    events = _cluster_events(events)

    # Sort by row index
    events.sort(key=lambda e: e.row_index)

    return events


def _cluster_events(events: List[DetectedEvent], max_gap_samples: int = 5) -> List[DetectedEvent]:
    """
    Cluster adjacent sample-level events of the same category into a single episode.
    Avoids reporting dozens of separate events for a single multi-sample maneuver.
    Keeps the highest severity and maximum magnitude within the episode.
    """
    if not events:
        return []

    events_by_category: Dict[EventCategory, List[DetectedEvent]] = {}
    for e in events:
        events_by_category.setdefault(e.category, []).append(e)

    clustered: List[DetectedEvent] = []
    severity_rank = {
        EventSeverity.LOW: 1,
        EventSeverity.MEDIUM: 2,
        EventSeverity.HIGH: 3,
        EventSeverity.CRITICAL: 4,
    }

    for category, cat_events in events_by_category.items():
        cat_events.sort(key=lambda e: e.row_index)
        current_cluster = [cat_events[0]]

        for e in cat_events[1:]:
            last_event = current_cluster[-1]
            if e.row_index - last_event.row_index <= max_gap_samples:
                current_cluster.append(e)
            else:
                best_event = max(
                    current_cluster,
                    key=lambda x: (severity_rank.get(x.severity, 0), x.magnitude or 0),
                )
                duration_samples = current_cluster[-1].row_index - current_cluster[0].row_index + 1
                if duration_samples > 1 and best_event.supporting_data is not None:
                    best_event.supporting_data["episode_duration_samples"] = duration_samples
                clustered.append(best_event)
                current_cluster = [e]

        if current_cluster:
            best_event = max(
                current_cluster,
                key=lambda x: (severity_rank.get(x.severity, 0), x.magnitude or 0),
            )
            duration_samples = current_cluster[-1].row_index - current_cluster[0].row_index + 1
            if duration_samples > 1 and best_event.supporting_data is not None:
                best_event.supporting_data["episode_duration_samples"] = duration_samples
            clustered.append(best_event)

    clustered.sort(key=lambda e: e.row_index)
    return clustered


def _get_default_config() -> Dict[str, Any]:
    """Get default detection thresholds from settings."""
    return {
        "harsh_braking_g": settings.HARSH_BRAKING_THRESHOLD_G,
        "high_accel_g": settings.HIGH_ACCEL_MAGNITUDE_G,
        "abrupt_rotation_dps": settings.ABRUPT_ROTATION_THRESHOLD_DPS,
        "suspected_impact_g": settings.SUSPECTED_IMPACT_G,
        "crash_threshold_g": settings.CRASH_THRESHOLD_G,
        "sudden_speed_drop_kmh": settings.SUDDEN_SPEED_DROP_KMH,
    }


def _get_timestamp_str(row: pd.Series) -> Optional[str]:
    """Safely extract timestamp string from a row."""
    if "timestamp" in row.index and pd.notna(row["timestamp"]):
        return str(row["timestamp"])
    return None


def _get_gps_fields(row: pd.Series) -> Dict[str, float]:
    """Extract valid GPS coordinates from a row when present."""
    if "gps_lat" not in row.index or "gps_lon" not in row.index:
        return {}
    lat = row["gps_lat"]
    lon = row["gps_lon"]
    if pd.isna(lat) or pd.isna(lon):
        return {}
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (ValueError, TypeError):
        return {}
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        return {}
    return {"gps_lat": round(lat_f, 6), "gps_lon": round(lon_f, 6)}


def _detect_high_acceleration(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect samples where acceleration magnitude exceeds thresholds.

    Note: Raw acceleration magnitude from MEMS sensors includes gravitational
    acceleration (~1g at rest).

    Severity mapping:
    - >= crash_threshold: CRITICAL
    - >= suspected_impact: HIGH
    - >= high_accel: MEDIUM
    """
    events: List[DetectedEvent] = []
    if "accel_magnitude" not in df.columns:
        return events

    crash_thresh = config["crash_threshold_g"]
    impact_thresh = config["suspected_impact_g"]
    high_thresh = config["high_accel_g"]

    mag_series = df["accel_magnitude"]
    mask = mag_series.notna() & (mag_series >= high_thresh)
    if not mask.any():
        return events

    matched = df.loc[mask]
    for idx, row in matched.iterrows():
        mag = float(row["accel_magnitude"])
        gps_fields = _get_gps_fields(row)
        row_idx = int(row["row_index"]) if "row_index" in row.index and pd.notna(row["row_index"]) else int(idx)

        if mag >= crash_thresh:
            supporting = {
                "accel_magnitude_g": round(mag, 3),
                "threshold_g": crash_thresh,
                "accel_x": round(float(row["accel_x"]), 3) if "accel_x" in row.index and pd.notna(row["accel_x"]) else None,
                "accel_y": round(float(row["accel_y"]), 3) if "accel_y" in row.index and pd.notna(row["accel_y"]) else None,
                "accel_z": round(float(row["accel_z"]), 3) if "accel_z" in row.index and pd.notna(row["accel_z"]) else None,
                **gps_fields,
            }
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=row_idx,
                category=EventCategory.POSSIBLE_CRASH,
                severity=EventSeverity.CRITICAL,
                magnitude=round(mag, 3),
                description=(
                    f"Extremely high acceleration magnitude of {mag:.2f}g detected. "
                    f"This exceeds the crash threshold of {crash_thresh}g. "
                    f"Note: includes gravitational component (~1g at rest)."
                ),
                detection_method="rule_based_threshold",
                supporting_data=supporting,
            ))
        elif mag >= impact_thresh:
            supporting = {
                "accel_magnitude_g": round(mag, 3),
                "threshold_g": impact_thresh,
                **gps_fields,
            }
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=row_idx,
                category=EventCategory.SUSPECTED_IMPACT,
                severity=EventSeverity.HIGH,
                magnitude=round(mag, 3),
                description=(
                    f"High acceleration magnitude of {mag:.2f}g detected, "
                    f"exceeding the suspected impact threshold of {impact_thresh}g."
                ),
                detection_method="rule_based_threshold",
                supporting_data=supporting,
            ))
        else:
            supporting = {
                "accel_magnitude_g": round(mag, 3),
                "threshold_g": high_thresh,
                **gps_fields,
            }
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=row_idx,
                category=EventCategory.HIGH_ACCELERATION,
                severity=EventSeverity.MEDIUM,
                magnitude=round(mag, 3),
                description=(
                    f"Elevated acceleration magnitude of {mag:.2f}g detected, "
                    f"exceeding the threshold of {high_thresh}g."
                ),
                detection_method="rule_based_threshold",
                supporting_data=supporting,
            ))

    return events


def _detect_sudden_braking_accel(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect sudden braking from acceleration jerk (rate of change).
    Detection: |accel_jerk| > harsh_braking_threshold
    """
    events: List[DetectedEvent] = []
    if "accel_jerk" not in df.columns:
        return events

    thresh = config["harsh_braking_g"]
    jerk_series = df["accel_jerk"]
    mask = jerk_series.notna() & (jerk_series.abs() > thresh)
    if not mask.any():
        return events

    matched = df.loc[mask]
    for idx, row in matched.iterrows():
        jerk = float(row["accel_jerk"])
        abs_jerk = abs(jerk)
        severity = EventSeverity.HIGH if abs_jerk > thresh * 3 else EventSeverity.MEDIUM
        row_idx = int(row["row_index"]) if "row_index" in row.index and pd.notna(row["row_index"]) else int(idx)
        supporting = {
            "jerk_g_per_s": round(jerk, 3),
            "threshold_g_per_s": thresh,
            "time_delta_s": round(float(row["time_delta_s"]), 3) if "time_delta_s" in row.index and pd.notna(row["time_delta_s"]) else None,
            **_get_gps_fields(row),
        }
        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(row),
            row_index=row_idx,
            category=EventCategory.SUDDEN_BRAKING,
            severity=severity,
            magnitude=round(abs_jerk, 3),
            description=(
                f"Sudden acceleration change of {abs_jerk:.2f} g/s detected, "
                f"exceeding the braking threshold of {thresh} g/s."
            ),
            detection_method="rule_based_jerk_threshold",
            supporting_data=supporting,
        ))

    return events


def _detect_abrupt_rotation(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect abrupt rotational movement from gyroscope magnitude.
    Detection: gyro_magnitude > abrupt_rotation_threshold
    """
    events: List[DetectedEvent] = []
    if "gyro_magnitude" not in df.columns:
        return events

    thresh = config["abrupt_rotation_dps"]
    gyro_series = df["gyro_magnitude"]
    mask = gyro_series.notna() & (gyro_series > thresh)
    if not mask.any():
        return events

    matched = df.loc[mask]
    for idx, row in matched.iterrows():
        mag = float(row["gyro_magnitude"])
        severity = EventSeverity.HIGH if mag > thresh * 2 else EventSeverity.MEDIUM
        row_idx = int(row["row_index"]) if "row_index" in row.index and pd.notna(row["row_index"]) else int(idx)
        supporting = {
            "gyro_magnitude_dps": round(mag, 3),
            "threshold_dps": thresh,
            "gyro_x": round(float(row["gyro_x"]), 3) if "gyro_x" in row.index and pd.notna(row["gyro_x"]) else None,
            "gyro_y": round(float(row["gyro_y"]), 3) if "gyro_y" in row.index and pd.notna(row["gyro_y"]) else None,
            "gyro_z": round(float(row["gyro_z"]), 3) if "gyro_z" in row.index and pd.notna(row["gyro_z"]) else None,
            **_get_gps_fields(row),
        }
        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(row),
            row_index=row_idx,
            category=EventCategory.ABRUPT_ROTATION,
            severity=severity,
            magnitude=round(mag, 3),
            description=(
                f"Abrupt rotational movement of {mag:.1f} deg/s detected, "
                f"exceeding the threshold of {thresh} deg/s."
            ),
            detection_method="rule_based_threshold",
            supporting_data=supporting,
        ))

    return events


def _detect_suspected_impact(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect suspected impact events where BOTH acceleration AND rotation
    are elevated simultaneously.
    Detection: accel_magnitude > 0.7 * impact_threshold AND gyro_magnitude > 0.7 * rotation_threshold
    """
    events: List[DetectedEvent] = []
    if "accel_magnitude" not in df.columns or "gyro_magnitude" not in df.columns:
        return events

    accel_thresh = config["suspected_impact_g"] * 0.7
    gyro_thresh = config["abrupt_rotation_dps"] * 0.7
    crash_thresh = config["crash_threshold_g"]

    accel_series = df["accel_magnitude"]
    gyro_series = df["gyro_magnitude"]
    mask = (
        accel_series.notna()
        & gyro_series.notna()
        & (accel_series > accel_thresh)
        & (gyro_series > gyro_thresh)
        & (accel_series < crash_thresh)
    )
    if not mask.any():
        return events

    matched = df.loc[mask]
    for idx, row in matched.iterrows():
        accel_mag = float(row["accel_magnitude"])
        gyro_mag = float(row["gyro_magnitude"])
        row_idx = int(row["row_index"]) if "row_index" in row.index and pd.notna(row["row_index"]) else int(idx)
        supporting = {
            "accel_magnitude_g": round(accel_mag, 3),
            "gyro_magnitude_dps": round(gyro_mag, 3),
            "accel_threshold_g": round(accel_thresh, 3),
            "gyro_threshold_dps": round(gyro_thresh, 3),
            **_get_gps_fields(row),
        }
        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(row),
            row_index=row_idx,
            category=EventCategory.SUSPECTED_IMPACT,
            severity=EventSeverity.HIGH,
            magnitude=round(accel_mag, 3),
            description=(
                f"Combined high acceleration ({accel_mag:.2f}g) and rotation "
                f"({gyro_mag:.1f} deg/s) detected simultaneously, suggesting "
                f"a potential impact event."
            ),
            detection_method="rule_based_combined_threshold",
            supporting_data=supporting,
        ))

    return events


def _detect_speed_anomaly(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect sudden speed drops that may indicate emergency braking or a crash.
    Detection: speed drops by more than threshold km/h within a single sampling interval.
    """
    events: List[DetectedEvent] = []
    if "speed_change_rate" not in df.columns or "speed" not in df.columns:
        return events

    thresh = config["sudden_speed_drop_kmh"]
    rate_series = df["speed_change_rate"]
    mask = rate_series.notna() & (rate_series < -thresh)
    if not mask.any():
        return events

    matched = df.loc[mask]
    for idx, row in matched.iterrows():
        rate = float(row["speed_change_rate"])
        severity = EventSeverity.HIGH if abs(rate) > thresh * 2 else EventSeverity.MEDIUM
        row_idx = int(row["row_index"]) if "row_index" in row.index and pd.notna(row["row_index"]) else int(idx)
        supporting = {
            "speed_change_rate_kmh_s": round(rate, 3),
            "current_speed_kmh": round(float(row["speed"]), 1) if pd.notna(row["speed"]) else None,
            "threshold_kmh_s": thresh,
            **_get_gps_fields(row),
        }
        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(row),
            row_index=row_idx,
            category=EventCategory.SPEED_ANOMALY,
            severity=severity,
            magnitude=round(abs(rate), 3),
            description=(
                f"Sudden speed change of {rate:.1f} km/h/s detected, "
                f"exceeding the threshold of {thresh} km/h/s."
            ),
            detection_method="rule_based_speed_change",
            supporting_data=supporting,
        ))

    return events


def _detect_instability(
    df: pd.DataFrame,
    features: Dict[str, Any],
    config: Dict[str, Any],
) -> List[DetectedEvent]:
    """
    Detect sustained instability in riding pattern using rolling standard
    deviation of acceleration. Uses vectorized NumPy run-length detection
    instead of iterating row-by-row.
    """
    events: List[DetectedEvent] = []
    if "accel_mag_rolling_std" not in df.columns:
        return events

    overall_std = features.get("accel_std", 0)
    if overall_std == 0 or np.isnan(overall_std):
        return events

    instability_threshold = overall_std * 2.5
    values = df["accel_mag_rolling_std"].to_numpy(dtype=float)
    above = (~np.isnan(values)) & (values > instability_threshold)
    if not above.any():
        return events

    # Vectorized run-length boundaries on the boolean array
    padded = np.concatenate(([False], above, [False]))
    diffs = np.diff(padded.astype(np.int8))
    starts = np.where(diffs == 1)[0]
    ends = np.where(diffs == -1)[0]  # exclusive

    for start_pos, end_pos in zip(starts, ends):
        run_len = int(end_pos - start_pos)
        if run_len < 5:
            continue

        start_row = df.iloc[int(start_pos)]
        row_idx = (
            int(start_row["row_index"])
            if "row_index" in start_row.index and pd.notna(start_row["row_index"])
            else int(start_pos)
        )
        gps_fields = _get_gps_fields(start_row)
        extends_to_end = end_pos == len(values)

        if extends_to_end:
            last_std = values[-1]
            mag = round(float(last_std), 3) if not np.isnan(last_std) else None
            description = (
                f"Sustained elevated variability in acceleration detected "
                f"over {run_len} consecutive samples extending to end of data."
            )
            supporting = {
                "consecutive_samples": run_len,
                **gps_fields,
            }
        else:
            trigger_std = float(values[int(end_pos)]) if not np.isnan(values[int(end_pos)]) else float(values[int(start_pos)])
            mag = round(trigger_std, 3)
            description = (
                f"Sustained elevated variability in acceleration detected "
                f"over {run_len} consecutive samples. "
                f"Rolling std ({trigger_std:.3f}g) exceeded 2.5× the "
                f"overall std ({overall_std:.3f}g)."
            )
            supporting = {
                "consecutive_samples": run_len,
                "rolling_std_g": round(trigger_std, 3),
                "overall_std_g": round(float(overall_std), 3),
                "threshold_g": round(float(instability_threshold), 3),
                **gps_fields,
            }

        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(start_row),
            row_index=row_idx,
            category=EventCategory.INSTABILITY,
            severity=EventSeverity.LOW,
            magnitude=mag,
            description=description,
            detection_method="rule_based_rolling_std",
            supporting_data=supporting,
        ))

    return events
