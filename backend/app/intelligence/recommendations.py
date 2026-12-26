"""
RIDERGUARD Intelligent Recommendation Engine (Phase 6)
Generates deterministic, evidence-backed riding recommendations from real
stored trips, event counts, and Phase 3 ML outputs. Clearly distinguishes
`rule_based` recommendations from `ml_insight` recommendations and avoids
duplicates via stable fingerprints.
"""
from typing import Dict, List, Any, Optional


PRIORITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


def generate_recommendations(
    analyses: List[Dict[str, Any]],
    events_by_analysis: Dict[str, List[Dict[str, Any]]],
    ml_by_analysis: Dict[str, Optional[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """
    Analyze actual stored trip/event/ML data and emit deduplicated recommendations.
    Returns an empty list when no trips exist (never fabricates evidence).
    """
    if not analyses:
        return []

    total_trips = len(analyses)
    scores = [float(a["safety_score"]) for a in analyses if a.get("safety_score") is not None]
    avg_score = sum(scores) / len(scores) if scores else None
    latest_id = analyses[0]["id"]

    braking_cnt = 0
    accel_cnt = 0
    rot_cnt = 0
    impact_cnt = 0
    crash_cnt = 0
    speed_cnt = 0
    pothole_ml_cnt = 0
    anomaly_total = 0

    for a in analyses:
        aid = a["id"]
        for ev in events_by_analysis.get(aid, []):
            cat = ev.get("category", "")
            if cat == "sudden_braking":
                braking_cnt += 1
            elif cat == "high_acceleration":
                accel_cnt += 1
            elif cat == "abrupt_rotation":
                rot_cnt += 1
            elif cat == "suspected_impact":
                impact_cnt += 1
            elif cat == "possible_crash":
                crash_cnt += 1
            elif cat == "speed_anomaly":
                speed_cnt += 1

        ml = ml_by_analysis.get(aid)
        if ml:
            anomaly_total += int(ml.get("anomaly_count") or 0)
            dist = (ml.get("behavior_report") or {}).get("behavior_distribution") or {}
            pothole_ml_cnt += int(dist.get("pothole_impact") or 0)

    recs: List[Dict[str, Any]] = []

    if crash_cnt > 0:
        recs.append({
            "fingerprint": "rule_crash_verification",
            "analysis_id": latest_id,
            "title": "Review Critical Impact & Crash Signatures",
            "description": (
                "One or more high-G readings exceeded the crash threshold. Inspect the "
                "Accident Detection Timeline and verify sensor mounting and rider safety."
            ),
            "priority": "critical",
            "source_type": "rule_based",
            "evidence": f"{crash_cnt} possible crash event(s) detected across {total_trips} analyzed trip(s).",
            "event_count": crash_cnt,
        })

    if braking_cnt >= 2:
        recs.append({
            "fingerprint": "rule_harsh_braking",
            "analysis_id": latest_id,
            "title": "Maintain Safe Following Distance & Smooth Braking",
            "description": (
                "Repeated sudden braking events were observed. Increasing following distance "
                "and applying progressive front–rear braking reduces wheel-lock risk."
            ),
            "priority": "high" if braking_cnt >= 5 else "medium",
            "source_type": "rule_based",
            "evidence": f"{braking_cnt} sudden braking event(s) across {total_trips} trip(s).",
            "event_count": braking_cnt,
        })

    if accel_cnt >= 2:
        recs.append({
            "fingerprint": "rule_aggressive_accel",
            "analysis_id": latest_id,
            "title": "Reduce Aggressive Acceleration",
            "description": (
                "Multiple elevated acceleration events detected. Smoother throttle modulation "
                "improves stability, traction, and braking readiness."
            ),
            "priority": "high" if accel_cnt >= 6 else "medium",
            "source_type": "rule_based",
            "evidence": f"{accel_cnt} high acceleration event(s) across {total_trips} trip(s).",
            "event_count": accel_cnt,
        })

    if rot_cnt >= 2:
        recs.append({
            "fingerprint": "rule_abrupt_turning",
            "analysis_id": latest_id,
            "title": "Maintain Smoother Cornering & Lane Changes",
            "description": (
                "Repeated abrupt rotational movements detected from gyroscope data. "
                "Reducing entry speed before corners helps prevent sudden swerving."
            ),
            "priority": "high" if rot_cnt >= 5 else "medium",
            "source_type": "rule_based",
            "evidence": f"{rot_cnt} abrupt rotation event(s) across {total_trips} trip(s).",
            "event_count": rot_cnt,
        })

    if speed_cnt >= 1:
        recs.append({
            "fingerprint": "rule_speed_drops",
            "analysis_id": latest_id,
            "title": "Monitor Sudden Speed Changes & Excessive Speed",
            "description": (
                "Sudden speed-drop anomalies were recorded. Anticipating traffic flow and "
                "keeping cruise speeds moderate lowers emergency-stop frequency."
            ),
            "priority": "medium",
            "source_type": "rule_based",
            "evidence": f"{speed_cnt} speed anomaly event(s) across {total_trips} trip(s).",
            "event_count": speed_cnt,
        })

    if pothole_ml_cnt >= 2 or impact_cnt >= 2:
        total_imp = max(pothole_ml_cnt, impact_cnt)
        recs.append({
            "fingerprint": "ml_pothole_suspension",
            "analysis_id": latest_id,
            "title": "Inspect Suspension After Repeated Road Impacts",
            "description": (
                "Repeated pothole-like vertical impacts or high-G jolts were detected. "
                "A physical inspection of suspension and tyre pressure is recommended."
            ),
            "priority": "medium",
            "source_type": "ml_insight" if pothole_ml_cnt >= impact_cnt else "rule_based",
            "evidence": (
                f"{pothole_ml_cnt} ML pothole segment(s) and {impact_cnt} rule-based suspected impact(s) "
                f"across {total_trips} trip(s)."
            ),
            "event_count": total_imp,
        })

    if anomaly_total >= 5:
        recs.append({
            "fingerprint": "ml_anomaly_review",
            "analysis_id": latest_id,
            "title": "Review Unusual Sensor Patterns (Isolation Forest)",
            "description": (
                "Multiple anomalous sensor windows were flagged by Isolation Forest. "
                "These are not automatically crashes, but checking device mount stability is advised."
            ),
            "priority": "low" if anomaly_total < 15 else "medium",
            "source_type": "ml_insight",
            "evidence": f"{anomaly_total} anomalous window(s) detected across {total_trips} trip(s).",
            "event_count": anomaly_total,
        })

    if avg_score is not None and avg_score < 60.0 and len(scores) >= 2:
        recs.append({
            "fingerprint": "rule_low_score_trend",
            "analysis_id": latest_id,
            "title": "Address Consistently Low Safety Scores",
            "description": (
                "Average composite safety score across saved trips is below 60/100. "
                "Focus on reducing high-severity braking and acceleration events."
            ),
            "priority": "high",
            "source_type": "rule_based",
            "evidence": f"Average safety score: {avg_score:.1f}/100 across {len(scores)} trip(s).",
            "event_count": len(scores),
        })

    recs.sort(key=lambda r: (PRIORITY_RANK.get(r["priority"], 0), r["event_count"]), reverse=True)
    return recs
