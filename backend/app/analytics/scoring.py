"""
RIDERGUARD Safety Scoring
Calculates a rider safety score from extracted features and detected events.

Scoring Method: Weighted Category Deduction (v0.1)

Score = 100 - Σ(category_deduction_i × weight_i × 100)

Each category starts at 100 (no observed risk) and is reduced based on
the frequency and severity of detected events and feature statistics.

Categories and their default weights:
- Sudden braking (0.15): Frequency and severity of braking events
- Acceleration anomalies (0.20): Elevated acceleration patterns
- Harsh impacts (0.20): High-magnitude acceleration events
- Abrupt rotation (0.15): Gyroscope-based rotational events
- Movement stability (0.15): Overall variability of sensor readings
- Speed-related risk (0.10): Speed anomalies (only when speed data available)
- Data confidence (0.05): Penalty for poor data quality

IMPORTANT: These weights and the scoring formula are initial prototype values.
They are NOT validated safety thresholds. The categories and weights should be
calibrated with real-world riding data and expert input before any deployment.

When a signal is unavailable, its weight is redistributed proportionally among
available categories. The absence is documented in the result.
"""
import numpy as np
from typing import Dict, List, Any, Optional, Tuple
from app.schemas.models import (
    ScoreBreakdownItem,
    DetectedEvent,
    EventCategory,
    EventSeverity,
    RiskClassification,
)
from app.core.config import settings


# Severity multipliers for event counting
SEVERITY_MULTIPLIER = {
    EventSeverity.LOW: 0.5,
    EventSeverity.MEDIUM: 1.0,
    EventSeverity.HIGH: 2.0,
    EventSeverity.CRITICAL: 4.0,
}


def calculate_safety_score(
    features: Dict[str, Any],
    events: List[DetectedEvent],
    total_samples: int,
    config: Optional[Dict[str, Any]] = None,
) -> Tuple[float, List[ScoreBreakdownItem], str, str]:
    """
    Calculate the rider safety score.

    Returns: (score, breakdown, risk_classification, verdict)
    """
    if config is None:
        config = _get_default_weights()

    # Determine which categories are available
    categories = _build_categories(features, events, total_samples, config)

    # Calculate weighted score
    total_weight = sum(c["weight"] for c in categories if c["available"])
    if total_weight == 0:
        return (
            0.0,
            [],
            RiskClassification.INSUFFICIENT.value,
            "Insufficient data for a reliable assessment.",
        )

    # Redistribute weights proportionally among available categories
    weight_scale = 1.0 / total_weight if total_weight > 0 else 0

    breakdown = []
    weighted_sum = 0.0

    for cat in categories:
        if cat["available"]:
            adjusted_weight = cat["weight"] * weight_scale
            weighted_score = cat["score"] * adjusted_weight
            weighted_sum += weighted_score
        else:
            adjusted_weight = 0.0
            weighted_score = 0.0

        breakdown.append(ScoreBreakdownItem(
            category=cat["name"],
            score=round(cat["score"], 1),
            weight=round(cat["weight"] if cat["available"] else 0.0, 3),
            weighted_score=round(weighted_score, 2),
            available=cat["available"],
            description=cat["description"],
        ))

    final_score = max(0.0, min(100.0, round(weighted_sum, 1)))

    # If severe crash/collision was detected, cap composite score to high-risk tier
    has_crash = any(e.category == EventCategory.POSSIBLE_CRASH for e in events)
    if has_crash:
        final_score = min(final_score, 30.0)

    # Classification
    risk_class = _classify_risk(final_score, features, has_crash=has_crash)
    verdict = _generate_verdict(final_score, risk_class, events, features)

    return final_score, breakdown, risk_class, verdict


def _get_default_weights() -> Dict[str, float]:
    return {
        "weight_braking": settings.WEIGHT_BRAKING,
        "weight_accel_anomaly": settings.WEIGHT_ACCEL_ANOMALY,
        "weight_impact": settings.WEIGHT_IMPACT,
        "weight_rotation": settings.WEIGHT_ROTATION,
        "weight_stability": settings.WEIGHT_STABILITY,
        "weight_speed": settings.WEIGHT_SPEED,
        "weight_data_quality": settings.WEIGHT_DATA_QUALITY,
    }


def _build_categories(
    features: Dict[str, Any],
    events: List[DetectedEvent],
    total_samples: int,
    config: Dict[str, float],
) -> List[Dict[str, Any]]:
    """Build the scoring categories with computed scores."""
    categories = []

    # 1. Sudden braking
    braking_events = [e for e in events if e.category == EventCategory.SUDDEN_BRAKING]
    braking_score = _compute_event_category_score(braking_events, total_samples)
    has_braking_data = features.get("has_accel", False) and features.get("has_timestamps", False)
    categories.append({
        "name": "Sudden Braking",
        "score": braking_score if has_braking_data else 0,
        "weight": config["weight_braking"],
        "available": has_braking_data,
        "description": (
            f"{len(braking_events)} braking event(s) detected from acceleration jerk analysis."
            if has_braking_data
            else "Braking analysis requires acceleration data with timestamps."
        ),
    })

    # 2. Acceleration anomalies
    accel_events = [e for e in events if e.category == EventCategory.HIGH_ACCELERATION]
    accel_score = _compute_event_category_score(accel_events, total_samples)
    has_accel = features.get("has_accel", False)
    categories.append({
        "name": "Acceleration Anomalies",
        "score": accel_score if has_accel else 0,
        "weight": config["weight_accel_anomaly"],
        "available": has_accel,
        "description": (
            f"{len(accel_events)} acceleration anomaly event(s) detected."
            if has_accel
            else "Acceleration analysis requires accelerometer data."
        ),
    })

    # 3. Harsh impacts
    impact_events = [
        e for e in events
        if e.category in (EventCategory.SUSPECTED_IMPACT, EventCategory.POSSIBLE_CRASH)
    ]
    crash_in_events = any(e.category == EventCategory.POSSIBLE_CRASH or e.severity == EventSeverity.CRITICAL for e in impact_events)
    if crash_in_events:
        impact_score = 0.0
    else:
        impact_score = _compute_event_category_score(impact_events, total_samples)
    categories.append({
        "name": "Harsh Impacts",
        "score": impact_score if has_accel else 0,
        "weight": config["weight_impact"],
        "available": has_accel,
        "description": (
            f"{len(impact_events)} impact-like event(s) detected."
            if has_accel
            else "Impact analysis requires accelerometer data."
        ),
    })

    # 4. Abrupt rotation
    rotation_events = [e for e in events if e.category == EventCategory.ABRUPT_ROTATION]
    rotation_score = _compute_event_category_score(rotation_events, total_samples)
    has_gyro = features.get("has_gyro", False)
    categories.append({
        "name": "Abrupt Rotation",
        "score": rotation_score if has_gyro else 0,
        "weight": config["weight_rotation"],
        "available": has_gyro,
        "description": (
            f"{len(rotation_events)} abrupt rotation event(s) detected."
            if has_gyro
            else "Rotation analysis requires gyroscope data."
        ),
    })

    # 5. Movement stability
    stability_score = 100.0
    if has_accel:
        accel_std = features.get("accel_std", 0)
        accel_mean = features.get("accel_mean", 1)
        if accel_mean > 0:
            cv = accel_std / accel_mean  # coefficient of variation
            # Higher CV = less stable
            stability_score = max(0, 100 - cv * 100)
        instability_events = [e for e in events if e.category == EventCategory.INSTABILITY]
        if instability_events:
            stability_score = max(0, stability_score - len(instability_events) * 10)

    categories.append({
        "name": "Movement Stability",
        "score": stability_score if has_accel else 0,
        "weight": config["weight_stability"],
        "available": has_accel,
        "description": (
            f"Stability score based on acceleration variability (CV-based)."
            if has_accel
            else "Stability analysis requires accelerometer data."
        ),
    })

    # 6. Speed-related risk
    speed_events = [e for e in events if e.category == EventCategory.SPEED_ANOMALY]
    speed_score = _compute_event_category_score(speed_events, total_samples)
    has_speed = features.get("has_speed", False)
    if has_speed:
        max_speed = features.get("speed_max", 0)
        # Gradual penalty for very high speeds (above 80 km/h for motorcycle safety)
        if max_speed > 120:
            speed_score = max(0, speed_score - 30)
        elif max_speed > 100:
            speed_score = max(0, speed_score - 15)
        elif max_speed > 80:
            speed_score = max(0, speed_score - 5)

    categories.append({
        "name": "Speed Risk",
        "score": speed_score if has_speed else 0,
        "weight": config["weight_speed"],
        "available": has_speed,
        "description": (
            f"{len(speed_events)} speed anomaly event(s). Max speed: {features.get('speed_max', 0):.0f} km/h."
            if has_speed
            else "Speed analysis requires speed data with timestamps."
        ),
    })

    # 7. Data confidence
    data_score = _compute_data_quality_score(features, total_samples)
    categories.append({
        "name": "Data Confidence",
        "score": data_score,
        "weight": config["weight_data_quality"],
        "available": True,  # Always available
        "description": f"Data quality and completeness score.",
    })

    return categories


def _compute_event_category_score(
    events: List[DetectedEvent], total_samples: int
) -> float:
    """
    Compute a category score from 0-100 based on event count and severity.
    100 = no events, 0 = many severe events.

    Formula: score = max(0, 100 - weighted_event_count × deduction_per_event)
    where weighted_event_count = Σ(severity_multiplier_i)
    and deduction_per_event scales with sample count to avoid penalizing
    longer trips more than shorter ones.
    """
    if not events:
        return 100.0

    weighted_count = sum(
        SEVERITY_MULTIPLIER.get(e.severity, 1.0)
        for e in events
    )

    # Scale deduction: more samples = less deduction per event
    # Base: 15 points per weighted event, scaled down for large datasets
    base_deduction = 15.0
    if total_samples > 100:
        scale_factor = min(1.0, 100.0 / total_samples)
        base_deduction *= max(0.3, scale_factor)  # minimum 0.3× to still penalize

    deduction = weighted_count * base_deduction
    return max(0.0, 100.0 - deduction)


def _compute_data_quality_score(
    features: Dict[str, Any], total_samples: int
) -> float:
    """Score data quality from 0-100."""
    score = 100.0

    if total_samples < 10:
        score -= 40
    elif total_samples < 50:
        score -= 20
    elif total_samples < 100:
        score -= 10

    available_signals = sum([
        features.get("has_accel", False),
        features.get("has_gyro", False),
        features.get("has_speed", False),
        features.get("has_timestamps", False),
        features.get("has_gps", False),
    ])

    if available_signals < 2:
        score -= 30
    elif available_signals < 3:
        score -= 15

    if features.get("irregular_sampling", False):
        score -= 10

    valid_ratio = features.get("valid_accel_samples", 0) / max(1, total_samples)
    if valid_ratio < 0.8:
        score -= 15

    return max(0.0, score)


def _classify_risk(
    score: float, features: Dict[str, Any], has_crash: bool = False
) -> str:
    """
    Classify the risk level based on the safety score.

    Categories (initial prototype, not clinically validated):
    - 85-100: Lower observed risk
    - 65-84: Moderate observed risk
    - 40-64: Elevated observed risk
    - 0-39: High observed risk (or any verified crash)
    """
    total_samples = features.get("total_samples", 0)

    if total_samples < 10:
        return RiskClassification.INSUFFICIENT.value

    if has_crash:
        return RiskClassification.HIGH.value

    if score >= 85:
        return RiskClassification.LOWER.value
    elif score >= 65:
        return RiskClassification.MODERATE.value
    elif score >= 40:
        return RiskClassification.ELEVATED.value
    else:
        return RiskClassification.HIGH.value


def _generate_verdict(
    score: float,
    risk_class: str,
    events: List[DetectedEvent],
    features: Dict[str, Any],
) -> str:
    """Generate a human-readable verdict based on the analysis."""
    total_samples = features.get("total_samples", 0)

    if total_samples < 10:
        return "Insufficient data for a reliable assessment."

    crash_events = [
        e for e in events
        if e.category == EventCategory.POSSIBLE_CRASH
    ]
    high_severity = [
        e for e in events
        if e.severity in (EventSeverity.HIGH, EventSeverity.CRITICAL)
    ]

    if crash_events:
        return (
            f"Potential accident event requiring verification. "
            f"{len(crash_events)} crash-like reading(s) detected."
        )
    elif len(high_severity) >= 3:
        return (
            f"Multiple high-risk events observed ({len(high_severity)} events). "
            f"Riding pattern shows elevated risk indicators."
        )
    elif risk_class == RiskClassification.HIGH.value:
        return "High observed risk in the analyzed data."
    elif risk_class == RiskClassification.ELEVATED.value:
        return "Risky riding patterns detected in the analyzed segment."
    elif risk_class == RiskClassification.MODERATE.value:
        return "Moderate observed risk with some notable events."
    else:
        return "Lower observed risk in the analyzed segment."
