"""
RIDERGUARD Crash Pattern Evidence Analyzer (Phase 8)
Evaluates combinations of accel spikes, impact vibration, gyro anomalies,
speed drops, and consecutive events. Explicitly lists missing sensors and
never declares an accident confirmed from sensor data alone.
"""
from typing import Dict, List, Any, Optional


def analyze_crash_patterns(
    analysis: Dict[str, Any],
    events: List[Dict[str, Any]],
    missing_signals: List[str],
    ml_analysis: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build structured multi-signal crash pattern evidence report."""
    crash_ev = [e for e in events if e.get("category") == "possible_crash"]
    impact_ev = [e for e in events if e.get("category") == "suspected_impact"]
    gyro_ev = [e for e in events if e.get("category") == "abrupt_rotation"]
    speed_ev = [e for e in events if e.get("category") == "speed_anomaly"]

    hy = (ml_analysis or {}).get("hybrid_assessment") or {}
    post_still = bool(hy.get("post_impact_inactivity"))

    signals_present = sum([
        bool(crash_ev or impact_ev),
        bool(gyro_ev),
        bool(speed_ev),
        post_still,
    ])

    suspected = bool(crash_ev) or (bool(impact_ev) and (bool(gyro_ev) or bool(speed_ev)))
    if not suspected:
        pattern_status = "no_crash_pattern"
    elif crash_ev and (post_still or signals_present >= 2):
        pattern_status = "high_concern_suspected_crash"
    else:
        pattern_status = "suspected_impact_needs_verification"

    evidence = []
    if crash_ev:
        evidence.append(f"{len(crash_ev)} extreme acceleration event(s) (peak {max((e.get('magnitude') or 0) for e in crash_ev):.2f}g).")
    if impact_ev:
        evidence.append(f"{len(impact_ev)} high-G impact signature(s).")
    if gyro_ev:
        evidence.append(f"{len(gyro_ev)} abrupt gyroscope rotation anomaly/anomalies.")
    if speed_ev:
        evidence.append(f"{len(speed_ev)} sudden speed-drop anomaly/anomalies.")
    if post_still:
        evidence.append("Post-impact near-stationary stillness detected.")
    if not evidence:
        evidence.append("No multi-signal crash pattern evidence observed.")

    return {
        "analysis_id": analysis.get("id"),
        "filename": analysis.get("filename"),
        "pattern_status": pattern_status,
        "confirmed_accident": False,  # Sensor data alone never confirms an accident
        "signals_corroborated": signals_present,
        "evidence": evidence,
        "missing_sensors": missing_signals,
        "disclaimer": (
            "Suspected crash patterns require human/physical verification. "
            "Sensor telemetry alone cannot confirm an actual accident."
        ),
    }
