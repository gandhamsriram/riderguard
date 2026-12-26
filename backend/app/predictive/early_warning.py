"""
RIDERGUARD Early Warning Engine (Phase 8)
Identifies concerning riding patterns before they escalate, using actual
stored events and ML outputs. Supports deduplication via stable fingerprints
and configurable cooldown windows. Never emits warnings without evidence.
"""
from typing import Dict, List, Any, Optional


def generate_early_warnings(
    analysis: Dict[str, Any],
    events: List[Dict[str, Any]],
    ml_analysis: Optional[Dict[str, Any]] = None,
    historical_avg_score: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Evaluate a trip for escalating warning patterns backed by real evidence."""
    if not events and not ml_analysis:
        return []

    aid = analysis.get("id", "")
    ts = analysis.get("completed_at") or analysis.get("created_at")
    warnings: List[Dict[str, Any]] = []

    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for ev in events:
        by_cat.setdefault(ev.get("category", "unknown"), []).append(ev)

    # 1. Repeated harsh braking
    braking = by_cat.get("sudden_braking", [])
    if len(braking) >= 2:
        warnings.append({
            "fingerprint": f"{aid}:repeated_braking",
            "analysis_id": aid,
            "severity": "high" if len(braking) >= 4 else "warning",
            "category": "repeated_harsh_braking",
            "title": "Repeated Harsh Braking Pattern",
            "message": f"{len(braking)} sudden braking events detected in this trip.",
            "evidence": f"Peak braking magnitude: {max((e.get('magnitude') or 0) for e in braking):.2f} g/s.",
            "timestamp": braking[0].get("timestamp") or ts,
        })

    # 2. Repeated abrupt turning
    rot = by_cat.get("abrupt_rotation", [])
    if len(rot) >= 2:
        warnings.append({
            "fingerprint": f"{aid}:repeated_turning",
            "analysis_id": aid,
            "severity": "high" if len(rot) >= 4 else "warning",
            "category": "repeated_abrupt_turning",
            "title": "Repeated Abrupt Turning / Swerving",
            "message": f"{len(rot)} abrupt rotational maneuvers detected.",
            "evidence": f"Peak gyro rate: {max((e.get('magnitude') or 0) for e in rot):.1f} deg/s.",
            "timestamp": rot[0].get("timestamp") or ts,
        })

    # 3. Multiple high-severity events clustered closely
    severe = sorted(
        [e for e in events if e.get("severity") in ("high", "critical")],
        key=lambda e: int(e.get("row_index") or 0),
    )
    if len(severe) >= 3:
        warnings.append({
            "fingerprint": f"{aid}:multi_severe_cluster",
            "analysis_id": aid,
            "severity": "critical" if any(e.get("severity") == "critical" for e in severe) else "high",
            "category": "multiple_abnormal_events",
            "title": "Multiple High-Severity Events Detected",
            "message": f"{len(severe)} high/critical events observed in a single trip.",
            "evidence": f"Categories: {', '.join(sorted({e.get('category', '') for e in severe}))}.",
            "timestamp": severe[0].get("timestamp") or ts,
        })

    # 4. Elevated anomaly count (Isolation Forest)
    anom_cnt = int((ml_analysis or {}).get("anomaly_count") or 0)
    if anom_cnt >= 5:
        warnings.append({
            "fingerprint": f"{aid}:elevated_anomalies",
            "analysis_id": aid,
            "severity": "warning",
            "category": "vibration_anomaly_increase",
            "title": "Increasing Sensor Anomalies (Isolation Forest)",
            "message": f"{anom_cnt} unusual sensor windows flagged (anomalies are not automatically crashes).",
            "evidence": f"Max anomaly score: {(ml_analysis or {}).get('max_anomaly_score')}.",
            "timestamp": ts,
        })

    # 5. Sudden deterioration relative to rider historical average
    curr_score = analysis.get("safety_score")
    if historical_avg_score is not None and curr_score is not None and (historical_avg_score - float(curr_score)) >= 15.0:
        warnings.append({
            "fingerprint": f"{aid}:score_deterioration",
            "analysis_id": aid,
            "severity": "high",
            "category": "behavior_deterioration",
            "title": "Sudden Safety Score Deterioration",
            "message": f"Trip score ({float(curr_score):.1f}) dropped {historical_avg_score - float(curr_score):.1f} pts below historical average ({historical_avg_score:.1f}).",
            "evidence": "Comparison against prior stored trips.",
            "timestamp": ts,
        })

    return warnings
