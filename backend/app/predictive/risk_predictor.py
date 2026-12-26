"""
RIDERGUARD Predictive Risk Analyzer (Phase 8)
Computes an explainable 0-100 riding risk estimate (LOW / MODERATE / HIGH / CRITICAL)
from real observed events, ML anomaly counts, and historical safety scores.

Clearly separates observed indicators from predictive risk estimates and reports
honest uncertainty based on signal/history availability (never fabricated percentages).
"""
from typing import Dict, List, Any, Optional
import numpy as np


def _classify_risk_level(risk_score: float) -> str:
    if risk_score >= 75.0:
        return "CRITICAL"
    if risk_score >= 50.0:
        return "HIGH"
    if risk_score >= 25.0:
        return "MODERATE"
    return "LOW"


def predict_rider_risk(
    analysis: Dict[str, Any],
    events: List[Dict[str, Any]],
    ml_analysis: Optional[Dict[str, Any]] = None,
    historical_analyses: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Generate a transparent, evidence-grounded risk prediction for a trip."""
    safety_score = analysis.get("safety_score")
    row_count = int(analysis.get("row_count") or 0)
    if safety_score is None and not events:
        return {
            "insufficient_data": True,
            "risk_score": None,
            "risk_level": "LOW",
            "trend": "insufficient_data",
            "uncertainty": "high",
            "contributing_factors": [],
            "explanation": "Insufficient telemetry evidence to estimate riding risk.",
        }

    # Count observed risk signals
    cat_counts: Dict[str, int] = {}
    sev_counts: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
    for ev in events:
        c = ev.get("category", "unknown")
        s = ev.get("severity", "low")
        cat_counts[c] = cat_counts.get(c, 0) + 1
        if s in sev_counts:
            sev_counts[s] += 1

    braking = cat_counts.get("sudden_braking", 0)
    accel = cat_counts.get("high_acceleration", 0)
    rotation = cat_counts.get("abrupt_rotation", 0)
    impacts = cat_counts.get("suspected_impact", 0)
    crashes = cat_counts.get("possible_crash", 0)
    speed_drops = cat_counts.get("speed_anomaly", 0)
    instability = cat_counts.get("instability", 0)
    anomalies = int((ml_analysis or {}).get("anomaly_count") or 0)

    # Transparent additive risk index (0-100)
    base_from_safety = max(0.0, 100.0 - float(safety_score)) * 0.45 if safety_score is not None else 0.0
    event_risk = min(40.0, braking * 4.0 + accel * 3.0 + rotation * 4.0 + speed_drops * 4.0 + instability * 2.0 + impacts * 10.0 + crashes * 28.0)
    anomaly_risk = min(15.0, anomalies * 1.5)

    # Historical context factor
    hist_risk = 0.0
    trend = "stable"
    hist_scores = [
        float(a["safety_score"])
        for a in (historical_analyses or [])
        if a.get("id") != analysis.get("id") and a.get("safety_score") is not None
    ]
    if hist_scores:
        hist_avg = float(np.mean(hist_scores))
        if safety_score is not None:
            delta = float(safety_score) - hist_avg
            if delta > 5.0:
                trend = "improving"
            elif delta < -5.0:
                trend = "deteriorating"
                hist_risk = min(10.0, abs(delta) * 0.35)

    total_risk = round(min(100.0, max(0.0, base_from_safety + event_risk + anomaly_risk + hist_risk)), 1)
    risk_level = _classify_risk_level(total_risk)

    # Honest qualitative uncertainty based on available evidence
    has_ml = ml_analysis is not None
    if row_count >= 200 and has_ml and len(hist_scores) >= 2:
        uncertainty = "low"
    elif row_count >= 50 and (events or has_ml):
        uncertainty = "moderate"
    else:
        uncertainty = "high"

    factors = [
        {"factor": "Observed Safety Score Deficit", "contribution": round(base_from_safety, 1), "evidence": f"Safety score: {safety_score}/100" if safety_score is not None else "Unavailable"},
        {"factor": "Severe & Harsh Maneuver Events", "contribution": round(event_risk, 1), "evidence": f"Braking={braking}, Accel={accel}, Rotation={rotation}, Impacts={impacts}, Crashes={crashes}"},
        {"factor": "Sensor Anomaly Frequency (IF)", "contribution": round(anomaly_risk, 1), "evidence": f"{anomalies} anomalous window(s)" if has_ml else "ML unavailable"},
    ]
    if hist_risk > 0:
        factors.append({"factor": "Historical Deterioration", "contribution": round(hist_risk, 1), "evidence": f"Current score below historical avg ({float(np.mean(hist_scores)):.1f})"})
    factors.sort(key=lambda f: f["contribution"], reverse=True)

    explanation = (
        f"Estimated risk is {risk_level} ({total_risk}/100, uncertainty: {uncertainty}, trend: {trend}). "
        f"Driven primarily by {factors[0]['factor'].lower()} ({factors[0]['evidence']}). "
        "This is a predictive risk estimate derived from observed indicators — it does not guarantee an accident outcome."
    )

    return {
        "insufficient_data": False,
        "analysis_id": analysis.get("id"),
        "rider_id": analysis.get("rider_id"),
        "risk_score": total_risk,
        "risk_level": risk_level,
        "trend": trend,
        "uncertainty": uncertainty,
        "contributing_factors": factors,
        "explanation": explanation,
        "disclaimer": "Analytical risk estimate only; not a guaranteed accident prediction.",
    }
