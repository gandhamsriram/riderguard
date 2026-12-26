"""
RIDERGUARD Analysis Pipeline
Orchestrates the complete analysis workflow: validation → features → events → scoring → accident detection.
"""
import pandas as pd
import numpy as np
import uuid
import json
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional, Tuple

from app.analytics.feature_engineering import (
    normalize_to_canonical,
    extract_features,
)
from app.analytics.event_detection import detect_events
from app.analytics.accident_detection import detect_accidents
from app.analytics.scoring import calculate_safety_score
from app.schemas.models import (
    AnalysisResult,
    DetectedEvent,
    GPSPoint,
    TimeSeriesPoint,
    DataQualitySummary,
    AccidentDetectionResult,
)
from app.core.config import settings


def run_analysis(
    df: pd.DataFrame,
    column_mapping: Dict[str, str],
    units: Dict[str, str],
    filename: str,
    analysis_id: Optional[str] = None,
    is_synthetic: bool = False,
    config_override: Optional[Dict[str, Any]] = None,
) -> AnalysisResult:
    """
    Run the complete analysis pipeline on parsed data.

    Steps:
    1. Validate and normalize data to canonical format
    2. Extract behavioral features
    3. Detect riding events
    4. Calculate safety score
    5. Run accident detection (separate from scoring)
    6. Generate time series and GPS data for visualization
    7. Compile results

    Args:
        df: Parsed DataFrame (string types from file ingestion)
        column_mapping: {canonical_field: spreadsheet_column}
        units: {field_type: unit_string}
        filename: Original filename
        analysis_id: Optional pre-assigned ID
        is_synthetic: Whether the data is synthetic/demo
        config_override: Optional threshold/weight overrides

    Returns:
        Complete AnalysisResult
    """
    if analysis_id is None:
        analysis_id = str(uuid.uuid4())

    created_at = datetime.now(timezone.utc).isoformat()

    # Step 1: Normalize to canonical format
    canonical_df = normalize_to_canonical(df, column_mapping, units)

    # Step 2: Extract features
    feature_result = extract_features(canonical_df)
    features = feature_result["features"]
    enriched_df = feature_result["enriched_df"]

    # Step 3: Detect events
    detection_config = _build_detection_config(config_override)
    events = detect_events(enriched_df, features, detection_config)

    # Step 4: Calculate safety score
    scoring_config = _build_scoring_config(config_override)
    safety_score, score_breakdown, risk_classification, verdict = calculate_safety_score(
        features, events, features["total_samples"], scoring_config
    )

    # Step 5: Accident detection (separate from scoring)
    accident_result = detect_accidents(
        enriched_df, features, events,
        config={
            "crash_threshold_g": detection_config.get("crash_threshold_g", settings.CRASH_THRESHOLD_G),
            "suspected_impact_g": detection_config.get("suspected_impact_g", settings.SUSPECTED_IMPACT_G),
            "abrupt_rotation_dps": detection_config.get("abrupt_rotation_dps", settings.ABRUPT_ROTATION_THRESHOLD_DPS),
        }
    )

    # Step 5b (Phase 3): Hybrid AI/ML inference (RF + IsolationForest + post-impact check + Explainable AI)
    # Falls back gracefully to rule-based if models are unavailable or corrupted.
    from app.ml.inference import run_ml_analysis
    ml_analysis = run_ml_analysis(
        enriched_df=enriched_df,
        events=events,
        accident_result=accident_result,
        safety_score=safety_score,
        risk_classification=risk_classification,
        score_breakdown=score_breakdown,
    )
    ml_status = ml_analysis.get("model_status", {})
    analysis_method = ml_status.get("active_method", "rule_based")
    model_version = ml_status.get("model_version")

    # Step 6: Build time series for visualization
    time_series = _build_time_series(enriched_df, features)

    # Step 7: Build GPS points
    gps_points = _build_gps_points(enriched_df, features, events)

    # Determine available and missing signals
    available_signals = []
    missing_signals = []
    signal_checks = {
        "Accelerometer (3-axis)": features.get("has_accel", False),
        "Gyroscope (3-axis)": features.get("has_gyro", False),
        "Speed": features.get("has_speed", False),
        "GPS Location": features.get("has_gps", False),
        "Timestamps": features.get("has_timestamps", False),
        "Event Labels": features.get("has_labels", False),
    }
    for signal_name, available in signal_checks.items():
        if available:
            available_signals.append(signal_name)
        else:
            missing_signals.append(signal_name)

    # Build data quality summary
    data_quality = _build_data_quality_summary(canonical_df, enriched_df, features)

    # Verdict explanation
    verdict_explanation = _build_verdict_explanation(
        safety_score, risk_classification, events, accident_result,
        features, available_signals, missing_signals
    )

    # Limitations
    limitations = _determine_limitations(features, missing_signals, is_synthetic)

    # Config snapshot for reproducibility (also holds Phase 2 signal processing metadata)
    config_snapshot = {
        "detection_config": detection_config,
        "scoring_weights": scoring_config,
        "units": units,
        "analysis_method": analysis_method,
        "model_version": model_version,
        "version": "0.3.0",
        "signal_processing": features.get("signal_processing", {}),
    }

    completed_at = datetime.now(timezone.utc).isoformat()

    crash_events_list = [e for e in events if e.category.value == "possible_crash"]

    return AnalysisResult(
        id=analysis_id,
        filename=filename,
        created_at=created_at,
        completed_at=completed_at,
        status="completed",
        safety_score=safety_score,
        risk_classification=risk_classification,
        score_breakdown=score_breakdown,
        events=events,
        crash_events=crash_events_list,
        accident_detection=accident_result,
        verdict=verdict,
        verdict_explanation=verdict_explanation,
        data_quality=data_quality,
        column_mapping=column_mapping,
        units=units,
        available_signals=available_signals,
        missing_signals=missing_signals,
        time_series=time_series,
        gps_points=gps_points,
        analysis_method=analysis_method,
        model_version=model_version,
        config_snapshot=config_snapshot,
        is_synthetic=is_synthetic,
        limitations=limitations,
        ml_analysis=ml_analysis,
    )


def _build_detection_config(override: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Build detection thresholds from settings and overrides."""
    config = {
        "harsh_braking_g": settings.HARSH_BRAKING_THRESHOLD_G,
        "high_accel_g": settings.HIGH_ACCEL_MAGNITUDE_G,
        "abrupt_rotation_dps": settings.ABRUPT_ROTATION_THRESHOLD_DPS,
        "suspected_impact_g": settings.SUSPECTED_IMPACT_G,
        "crash_threshold_g": settings.CRASH_THRESHOLD_G,
        "sudden_speed_drop_kmh": settings.SUDDEN_SPEED_DROP_KMH,
    }
    if override:
        for key in config:
            if key in override:
                config[key] = override[key]
    return config


def _build_scoring_config(override: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Build scoring weights from settings and overrides."""
    config = {
        "weight_braking": settings.WEIGHT_BRAKING,
        "weight_accel_anomaly": settings.WEIGHT_ACCEL_ANOMALY,
        "weight_impact": settings.WEIGHT_IMPACT,
        "weight_rotation": settings.WEIGHT_ROTATION,
        "weight_stability": settings.WEIGHT_STABILITY,
        "weight_speed": settings.WEIGHT_SPEED,
        "weight_data_quality": settings.WEIGHT_DATA_QUALITY,
    }
    if override:
        for key in config:
            if key in override:
                config[key] = override[key]
    return config


def _build_time_series(
    enriched_df: pd.DataFrame, features: Dict[str, Any]
) -> List[TimeSeriesPoint]:
    """Build time series data for frontend visualization. Downsample if needed."""
    max_points = 2000
    df = enriched_df

    # Downsample for large datasets
    if len(df) > max_points:
        step = len(df) // max_points
        df = df.iloc[::step].copy()

    points = []
    for _, row in df.iterrows():
        values = {}

        if features.get("has_accel"):
            values["accel_magnitude"] = _safe_float(row.get("accel_magnitude"))
            values["accel_x"] = _safe_float(row.get("accel_x"))
            values["accel_y"] = _safe_float(row.get("accel_y"))
            values["accel_z"] = _safe_float(row.get("accel_z"))
            # Phase 2 processed signals (raw values above are preserved untouched)
            if "linear_accel_magnitude" in df.columns:
                values["linear_accel_magnitude"] = _safe_float(row.get("linear_accel_magnitude"))
                values["linear_accel_x"] = _safe_float(row.get("linear_accel_x"))
                values["linear_accel_y"] = _safe_float(row.get("linear_accel_y"))
                values["linear_accel_z"] = _safe_float(row.get("linear_accel_z"))
            if "linear_accel_jerk" in df.columns:
                values["linear_accel_jerk"] = _safe_float(row.get("linear_accel_jerk"))
            if "estimated_roll_deg" in df.columns:
                values["estimated_roll_deg"] = _safe_float(row.get("estimated_roll_deg"))
                values["estimated_pitch_deg"] = _safe_float(row.get("estimated_pitch_deg"))

        if features.get("has_gyro"):
            values["gyro_magnitude"] = _safe_float(row.get("gyro_magnitude"))
            values["gyro_x"] = _safe_float(row.get("gyro_x"))
            values["gyro_y"] = _safe_float(row.get("gyro_y"))
            values["gyro_z"] = _safe_float(row.get("gyro_z"))

        if features.get("has_speed"):
            values["speed"] = _safe_float(row.get("speed"))

        timestamp = None
        if pd.notna(row.get("timestamp")):
            timestamp = str(row["timestamp"])

        points.append(TimeSeriesPoint(
            timestamp=timestamp,
            row_index=int(row.get("row_index", 0)),
            values=values,
        ))

    return points


def _build_gps_points(
    enriched_df: pd.DataFrame,
    features: Dict[str, Any],
    events: List[DetectedEvent],
) -> List[GPSPoint]:
    """Build GPS point data for map visualization, always preserving event rows."""
    if not features.get("has_gps"):
        return []

    event_rows = {e.row_index: e.id for e in events}
    valid_mask = (
        enriched_df["gps_lat"].notna()
        & enriched_df["gps_lon"].notna()
        & (enriched_df["gps_lat"] >= -90)
        & (enriched_df["gps_lat"] <= 90)
        & (enriched_df["gps_lon"] >= -180)
        & (enriched_df["gps_lon"] <= 180)
    )
    valid_df = enriched_df.loc[valid_mask]
    if valid_df.empty:
        return []

    max_points = 1000
    if len(valid_df) > max_points:
        step = max(1, len(valid_df) // max_points)
        sampled_positions = set(range(0, len(valid_df), step))
        row_idx_col = valid_df["row_index"].to_numpy()
        for pos, r_idx in enumerate(row_idx_col):
            if int(r_idx) in event_rows:
                sampled_positions.add(pos)
        df = valid_df.iloc[sorted(sampled_positions)].copy()
    else:
        df = valid_df

    points = []
    for _, row in df.iterrows():
        lat = float(row["gps_lat"])
        lon = float(row["gps_lon"])
        row_idx = int(row["row_index"]) if pd.notna(row.get("row_index")) else 0
        timestamp = str(row["timestamp"]) if pd.notna(row.get("timestamp")) else None
        event_id = event_rows.get(row_idx)

        points.append(GPSPoint(
            lat=lat,
            lon=lon,
            timestamp=timestamp,
            row_index=row_idx,
            event_id=event_id,
        ))

    return points


def _build_data_quality_summary(
    canonical_df: pd.DataFrame,
    enriched_df: pd.DataFrame,
    features: Dict[str, Any],
) -> DataQualitySummary:
    """Build data quality summary for the result."""
    missing_counts = {}
    for col in canonical_df.columns:
        if col == "row_index":
            continue
        n_missing = int(canonical_df[col].isna().sum())
        if n_missing > 0:
            missing_counts[col] = n_missing

    warnings = []
    if features.get("total_samples", 0) < 10:
        warnings.append("Very few data samples — analysis may be unreliable.")
    if features.get("irregular_sampling", False):
        warnings.append("Irregular sampling intervals detected.")
    if not features.get("has_timestamps", False):
        warnings.append("No valid timestamps — temporal features could not be computed.")
    if not features.get("has_accel", False):
        warnings.append("No accelerometer data — core analysis capabilities are limited.")

    sampling_stats = None
    if features.get("has_timestamps"):
        sampling_stats = {
            "mean_interval_s": features.get("sampling_mean_s"),
            "std_interval_s": features.get("sampling_std_s"),
            "min_interval_s": features.get("sampling_min_s"),
            "max_interval_s": features.get("sampling_max_s"),
            "irregular": features.get("irregular_sampling", False),
        }

    return DataQualitySummary(
        total_rows=features["total_samples"],
        total_columns=len(canonical_df.columns) - 1,  # exclude row_index
        missing_value_counts=missing_counts,
        duplicate_rows=0,
        constant_columns=[],
        detected_types={},
        warnings=warnings,
        sampling_interval_stats=sampling_stats,
    )


def _build_verdict_explanation(
    score: float,
    risk_class: str,
    events: List[DetectedEvent],
    accident: AccidentDetectionResult,
    features: Dict[str, Any],
    available: List[str],
    missing: List[str],
) -> str:
    """Build a detailed explanation of the verdict."""
    parts = []

    parts.append(f"Safety score: {score:.1f}/100 ({risk_class.replace('_', ' ')}).")
    parts.append(f"Analysis based on {features['total_samples']} data samples.")
    parts.append(f"Available signals: {', '.join(available) if available else 'none'}.")

    if missing:
        parts.append(f"Missing signals: {', '.join(missing)}.")

    event_count = len(events)
    if event_count > 0:
        severity_counts = {}
        for e in events:
            sev = e.severity.value
            severity_counts[sev] = severity_counts.get(sev, 0) + 1
        sev_str = ", ".join(f"{count} {sev}" for sev, count in severity_counts.items())
        parts.append(f"{event_count} event(s) detected: {sev_str}.")
    else:
        parts.append("No significant events detected.")

    if accident.detected:
        parts.append(f"Accident detection: {accident.evidence_summary}")
    else:
        parts.append("No crash-like events identified.")

    if features["total_samples"] < 50:
        parts.append(
            "Note: Small dataset size limits the reliability of this assessment."
        )

    return " ".join(parts)


def _determine_limitations(
    features: Dict[str, Any],
    missing_signals: List[str],
    is_synthetic: bool,
) -> List[str]:
    """Document limitations of this specific analysis."""
    limitations = []

    if is_synthetic:
        limitations.append(
            "This analysis was performed on synthetic demonstration data. "
            "Results do not represent real-world riding behavior."
        )

    limitations.append(
        "This analysis uses a rule-based detection method (v0.1) with initial "
        "prototype thresholds. These thresholds have not been calibrated with "
        "real-world accident data."
    )

    if missing_signals:
        limitations.append(
            f"The following signals were not available: {', '.join(missing_signals)}. "
            f"The analysis could not evaluate categories that depend on these signals."
        )

    if features.get("total_samples", 0) < 100:
        limitations.append(
            "The dataset contains a small number of samples, which may affect "
            "the reliability of statistical measures and event detection."
        )

    if features.get("irregular_sampling", False):
        limitations.append(
            "Irregular sampling intervals were detected. Temporal calculations "
            "(jerk, speed change rate) may be less accurate."
        )

    limitations.append(
        "Raw accelerometer readings include gravitational acceleration (~1g at rest). "
        "The magnitude threshold accounts for this, but the system does not perform "
        "gravity compensation or orientation tracking."
    )

    limitations.append(
        "This software prototype is not connected to physical sensors, GPS hardware, "
        "or emergency services. All analysis is performed on uploaded data files."
    )

    return limitations


def _safe_float(value) -> Optional[float]:
    """Safely convert a value to float, returning None for NaN/None."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    try:
        v = float(value)
        if np.isnan(v) or np.isinf(v):
            return None
        return round(v, 4)
    except (ValueError, TypeError):
        return None
