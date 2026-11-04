"""
RIDERGUARD Event Detection
Detects riding events from enriched sensor data using configurable rule-based methods.

Detection Method: Rule-Based Threshold Analysis (v0.1)

This is a prototype rule-based detector. It is NOT a validated classifier.
Thresholds are initial estimates that should be calibrated with real-world data.

Event categories:
- sudden_braking: Rapid deceleration detected from acceleration jerk or speed change
- high_acceleration: Acceleration magnitude exceeding threshold (note: includes gravity)
- abrupt_rotation: Gyroscope magnitude exceeding threshold
- suspected_impact: Combined high acceleration + high rotation
- possible_crash: Extreme readings suggesting a crash-like event
- speed_anomaly: Unusual speed patterns
- instability: Sustained elevated variability in sensor readings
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
                    key=lambda x: (severity_rank.get(x.severity, 0), x.magnitude or 0)
                )
                duration_samples = current_cluster[-1].row_index - current_cluster[0].row_index + 1
                if duration_samples > 1 and best_event.supporting_data:
                    best_event.supporting_data["episode_duration_samples"] = duration_samples
                clustered.append(best_event)
                current_cluster = [e]

        if current_cluster:
            best_event = max(
                current_cluster,
                key=lambda x: (severity_rank.get(x.severity, 0), x.magnitude or 0)
            )
            duration_samples = current_cluster[-1].row_index - current_cluster[0].row_index + 1
            if duration_samples > 1 and best_event.supporting_data:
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


def _detect_high_acceleration(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect samples where acceleration magnitude exceeds thresholds.

    Note: Raw acceleration magnitude from MEMS sensors includes gravitational
    acceleration (~1g at rest). The threshold accounts for this — a threshold
    of 3g means the total measured magnitude, not 3g of linear acceleration.

    Severity mapping:
    - >= crash_threshold: CRITICAL
    - >= suspected_impact: HIGH
    - >= high_accel: MEDIUM
    """
    events = []
    if "accel_magnitude" not in df.columns:
        return events

    crash_thresh = config["crash_threshold_g"]
    impact_thresh = config["suspected_impact_g"]
    high_thresh = config["high_accel_g"]

    for idx, row in df.iterrows():
        mag = row.get("accel_magnitude")
        if pd.isna(mag):
            continue

        if mag >= crash_thresh:
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.POSSIBLE_CRASH,
                severity=EventSeverity.CRITICAL,
                magnitude=round(float(mag), 3),
                description=(
                    f"Extremely high acceleration magnitude of {mag:.2f}g detected. "
                    f"This exceeds the crash threshold of {crash_thresh}g. "
                    f"Note: includes gravitational component (~1g at rest)."
                ),
                detection_method="rule_based_threshold",
                supporting_data={
                    "accel_magnitude_g": round(float(mag), 3),
                    "threshold_g": crash_thresh,
                    "accel_x": round(float(row.get("accel_x", 0)), 3) if pd.notna(row.get("accel_x")) else None,
                    "accel_y": round(float(row.get("accel_y", 0)), 3) if pd.notna(row.get("accel_y")) else None,
                    "accel_z": round(float(row.get("accel_z", 0)), 3) if pd.notna(row.get("accel_z")) else None,
                },
            ))
        elif mag >= impact_thresh:
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.SUSPECTED_IMPACT,
                severity=EventSeverity.HIGH,
                magnitude=round(float(mag), 3),
                description=(
                    f"High acceleration magnitude of {mag:.2f}g detected, "
                    f"exceeding the suspected impact threshold of {impact_thresh}g."
                ),
                detection_method="rule_based_threshold",
                supporting_data={
                    "accel_magnitude_g": round(float(mag), 3),
                    "threshold_g": impact_thresh,
                },
            ))
        elif mag >= high_thresh:
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.HIGH_ACCELERATION,
                severity=EventSeverity.MEDIUM,
                magnitude=round(float(mag), 3),
                description=(
                    f"Elevated acceleration magnitude of {mag:.2f}g detected, "
                    f"exceeding the threshold of {high_thresh}g."
                ),
                detection_method="rule_based_threshold",
                supporting_data={
                    "accel_magnitude_g": round(float(mag), 3),
                    "threshold_g": high_thresh,
                },
            ))

    return events


def _detect_sudden_braking_accel(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect sudden braking from acceleration jerk (rate of change).
    A large negative jerk in the forward axis or a large magnitude change
    over a short time interval indicates sudden braking.

    Detection: |accel_jerk| > harsh_braking_threshold
    """
    events = []
    if "accel_jerk" not in df.columns:
        return events

    thresh = config["harsh_braking_g"]

    for idx, row in df.iterrows():
        jerk = row.get("accel_jerk")
        if pd.isna(jerk):
            continue

        abs_jerk = abs(jerk)
        if abs_jerk > thresh:
            severity = EventSeverity.HIGH if abs_jerk > thresh * 3 else EventSeverity.MEDIUM
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.SUDDEN_BRAKING,
                severity=severity,
                magnitude=round(float(abs_jerk), 3),
                description=(
                    f"Sudden acceleration change of {abs_jerk:.2f} g/s detected, "
                    f"exceeding the braking threshold of {thresh} g/s."
                ),
                detection_method="rule_based_jerk_threshold",
                supporting_data={
                    "jerk_g_per_s": round(float(jerk), 3),
                    "threshold_g_per_s": thresh,
                    "time_delta_s": round(float(row.get("time_delta_s", 0)), 3) if pd.notna(row.get("time_delta_s")) else None,
                },
            ))

    return events


def _detect_abrupt_rotation(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect abrupt rotational movement from gyroscope magnitude.
    Detection: gyro_magnitude > abrupt_rotation_threshold
    """
    events = []
    if "gyro_magnitude" not in df.columns:
        return events

    thresh = config["abrupt_rotation_dps"]

    for idx, row in df.iterrows():
        mag = row.get("gyro_magnitude")
        if pd.isna(mag):
            continue

        if mag > thresh:
            severity = EventSeverity.HIGH if mag > thresh * 2 else EventSeverity.MEDIUM
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.ABRUPT_ROTATION,
                severity=severity,
                magnitude=round(float(mag), 3),
                description=(
                    f"Abrupt rotational movement of {mag:.1f} deg/s detected, "
                    f"exceeding the threshold of {thresh} deg/s."
                ),
                detection_method="rule_based_threshold",
                supporting_data={
                    "gyro_magnitude_dps": round(float(mag), 3),
                    "threshold_dps": thresh,
                    "gyro_x": round(float(row.get("gyro_x", 0)), 3) if pd.notna(row.get("gyro_x")) else None,
                    "gyro_y": round(float(row.get("gyro_y", 0)), 3) if pd.notna(row.get("gyro_y")) else None,
                    "gyro_z": round(float(row.get("gyro_z", 0)), 3) if pd.notna(row.get("gyro_z")) else None,
                },
            ))

    return events


def _detect_suspected_impact(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect suspected impact events where BOTH acceleration AND rotation
    are elevated simultaneously. This combination is more indicative of
    a real impact than either signal alone.

    Detection: accel_magnitude > 0.7 * impact_threshold AND gyro_magnitude > 0.7 * rotation_threshold
    The reduced thresholds (0.7×) account for the combined-signal evidence.
    """
    events = []
    if "accel_magnitude" not in df.columns or "gyro_magnitude" not in df.columns:
        return events

    accel_thresh = config["suspected_impact_g"] * 0.7
    gyro_thresh = config["abrupt_rotation_dps"] * 0.7

    for idx, row in df.iterrows():
        accel_mag = row.get("accel_magnitude")
        gyro_mag = row.get("gyro_magnitude")
        if pd.isna(accel_mag) or pd.isna(gyro_mag):
            continue

        if accel_mag > accel_thresh and gyro_mag > gyro_thresh:
            # Avoid duplicate if already flagged as crash by accel alone
            if accel_mag >= config["crash_threshold_g"]:
                continue

            severity = EventSeverity.HIGH
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.SUSPECTED_IMPACT,
                severity=severity,
                magnitude=round(float(accel_mag), 3),
                description=(
                    f"Combined high acceleration ({accel_mag:.2f}g) and rotation "
                    f"({gyro_mag:.1f} deg/s) detected simultaneously, suggesting "
                    f"a potential impact event."
                ),
                detection_method="rule_based_combined_threshold",
                supporting_data={
                    "accel_magnitude_g": round(float(accel_mag), 3),
                    "gyro_magnitude_dps": round(float(gyro_mag), 3),
                    "accel_threshold_g": round(accel_thresh, 3),
                    "gyro_threshold_dps": round(gyro_thresh, 3),
                },
            ))

    return events


def _detect_speed_anomaly(
    df: pd.DataFrame, config: Dict[str, Any]
) -> List[DetectedEvent]:
    """
    Detect sudden speed drops that may indicate emergency braking or a crash.
    Detection: speed drops by more than threshold km/h within a single sampling interval.
    """
    events = []
    if "speed_change_rate" not in df.columns or "speed" not in df.columns:
        return events

    thresh = config["sudden_speed_drop_kmh"]

    for idx, row in df.iterrows():
        rate = row.get("speed_change_rate")
        if pd.isna(rate):
            continue

        # Large negative rate = sudden deceleration
        if rate < -thresh:
            severity = EventSeverity.HIGH if abs(rate) > thresh * 2 else EventSeverity.MEDIUM
            events.append(DetectedEvent(
                id=str(uuid.uuid4()),
                timestamp=_get_timestamp_str(row),
                row_index=int(row.get("row_index", idx)),
                category=EventCategory.SPEED_ANOMALY,
                severity=severity,
                magnitude=round(abs(float(rate)), 3),
                description=(
                    f"Sudden speed change of {rate:.1f} km/h/s detected, "
                    f"exceeding the threshold of {thresh} km/h/s."
                ),
                detection_method="rule_based_speed_change",
                supporting_data={
                    "speed_change_rate_kmh_s": round(float(rate), 3),
                    "current_speed_kmh": round(float(row.get("speed", 0)), 1) if pd.notna(row.get("speed")) else None,
                    "threshold_kmh_s": thresh,
                },
            ))

    return events


def _detect_instability(
    df: pd.DataFrame,
    features: Dict[str, Any],
    config: Dict[str, Any],
) -> List[DetectedEvent]:
    """
    Detect sustained instability in riding pattern using rolling standard
    deviation of acceleration. If the rolling std exceeds 2× the overall std
    for multiple consecutive samples, flag it as instability.
    """
    events = []
    if "accel_mag_rolling_std" not in df.columns:
        return events

    overall_std = features.get("accel_std", 0)
    if overall_std == 0 or np.isnan(overall_std):
        return events

    instability_threshold = overall_std * 2.5
    consecutive_count = 0
    start_idx = None

    for idx, row in df.iterrows():
        rolling_std = row.get("accel_mag_rolling_std")
        if pd.isna(rolling_std):
            consecutive_count = 0
            continue

        if rolling_std > instability_threshold:
            if consecutive_count == 0:
                start_idx = idx
            consecutive_count += 1
        else:
            if consecutive_count >= 5:
                # Flag the start of the instability window
                start_row = df.iloc[start_idx] if isinstance(start_idx, int) else df.loc[start_idx]
                events.append(DetectedEvent(
                    id=str(uuid.uuid4()),
                    timestamp=_get_timestamp_str(start_row),
                    row_index=int(start_row.get("row_index", start_idx)),
                    category=EventCategory.INSTABILITY,
                    severity=EventSeverity.LOW,
                    magnitude=round(float(rolling_std), 3),
                    description=(
                        f"Sustained elevated variability in acceleration detected "
                        f"over {consecutive_count} consecutive samples. "
                        f"Rolling std ({rolling_std:.3f}g) exceeded 2.5× the "
                        f"overall std ({overall_std:.3f}g)."
                    ),
                    detection_method="rule_based_rolling_std",
                    supporting_data={
                        "consecutive_samples": consecutive_count,
                        "rolling_std_g": round(float(rolling_std), 3),
                        "overall_std_g": round(float(overall_std), 3),
                        "threshold_g": round(float(instability_threshold), 3),
                    },
                ))
            consecutive_count = 0

    # Handle case where instability extends to end of data
    if consecutive_count >= 5 and start_idx is not None:
        start_row = df.iloc[start_idx] if isinstance(start_idx, int) else df.loc[start_idx]
        last_std = df["accel_mag_rolling_std"].iloc[-1]
        events.append(DetectedEvent(
            id=str(uuid.uuid4()),
            timestamp=_get_timestamp_str(start_row),
            row_index=int(start_row.get("row_index", start_idx)),
            category=EventCategory.INSTABILITY,
            severity=EventSeverity.LOW,
            magnitude=round(float(last_std), 3) if pd.notna(last_std) else None,
            description=(
                f"Sustained elevated variability in acceleration detected "
                f"over {consecutive_count} consecutive samples extending to end of data."
            ),
            detection_method="rule_based_rolling_std",
            supporting_data={
                "consecutive_samples": consecutive_count,
            },
        ))

    return events
