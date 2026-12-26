"""
RIDERGUARD Accident Detection Timeline Builder (Phase 6)
Reconstructs chronological evidence for a trip:
  1. Pre-impact behaviour
  2. Sudden acceleration / deceleration
  3. Impact-like sensor event
  4. Post-impact movement
  5. Vehicle speed changes
  6. GPS location (if available — explicitly marked unavailable otherwise)
  7. AI classification (Phase 3 ML)
  8. Rule-based detection evidence
  9. Hybrid assessment result

Never claims an accident is confirmed based solely on ML predictions.
"""
from typing import Dict, List, Any, Optional


def build_accident_timeline(
    analysis_row: Dict[str, Any],
    events: List[Dict[str, Any]],
    accident_detection: Dict[str, Any],
    ml_analysis: Optional[Dict[str, Any]],
    time_series: List[Dict[str, Any]],
    gps_points: List[Dict[str, Any]],
    event_type_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble a chronological, evidence-graded accident timeline."""
    steps: List[Dict[str, Any]] = []
    unavailable: List[str] = []

    if not time_series:
        unavailable.append("Time-series telemetry unavailable (legacy record or not stored).")
    if not gps_points:
        unavailable.append("GPS coordinates unavailable for this trip.")
    if not ml_analysis:
        unavailable.append("ML classification results unavailable for this trip.")

    # Identify focal severe event if any
    focal_events = [
        e for e in events
        if e.get("category") in ("possible_crash", "suspected_impact")
        or e.get("severity") in ("critical", "high")
    ]
    focal = focal_events[0] if focal_events else None

    if focal and time_series:
        focal_row = int(focal.get("row_index") or 0)
        pre_pts = [p for p in time_series if int(p.get("row_index", 0)) < focal_row]
        post_pts = [p for p in time_series if int(p.get("row_index", 0)) > focal_row]

        if pre_pts:
            pre_sample = pre_pts[-min(5, len(pre_pts))]
            pre_spd = (pre_sample.get("values") or {}).get("speed")
            steps.append({
                "stage": "pre_impact_behavior",
                "title": "Pre-Impact Behaviour",
                "timestamp": pre_sample.get("timestamp"),
                "row_index": pre_sample.get("row_index"),
                "evidence_type": "sensor_observation",
                "confirmed_observation": True,
                "details": (
                    f"Prior to the focal event (row #{focal_row}), riding speed was "
                    f"{f'{pre_spd:.1f} km/h' if pre_spd is not None else 'unavailable'}."
                ),
                "values": {
                    "speed_kmh": pre_spd,
                    "accel_magnitude_g": (pre_sample.get("values") or {}).get("accel_magnitude"),
                },
            })

    # Add chronological event evidence steps
    import json as _json
    for ev in sorted(events, key=lambda e: int(e.get("row_index") or 0)):
        cat = ev.get("category", "unknown")
        raw_sd = ev.get("supporting_data")
        if isinstance(raw_sd, str):
            try:
                sd = _json.loads(raw_sd) if raw_sd else {}
            except (ValueError, TypeError):
                sd = {}
        elif isinstance(raw_sd, dict):
            sd = raw_sd
        else:
            sd = {}
        if cat in ("sudden_braking", "high_acceleration", "speed_anomaly"):
            stage = "sudden_accel_decel"
        elif cat in ("possible_crash", "suspected_impact"):
            stage = "impact_event"
        else:
            stage = "rule_event"

        gps_txt = (
            f"{sd['gps_lat']:.5f}, {sd['gps_lon']:.5f}"
            if sd.get("gps_lat") is not None and sd.get("gps_lon") is not None
            else "unavailable"
        )
        steps.append({
            "stage": stage,
            "title": cat.replace("_", " ").title(),
            "timestamp": ev.get("timestamp"),
            "row_index": ev.get("row_index"),
            "severity": ev.get("severity"),
            "evidence_type": "rule_based_detection",
            "confirmed_observation": False,
            "details": ev.get("description") or "",
            "values": {
                "magnitude": ev.get("magnitude"),
                "gps": gps_txt,
                "ml_label": (sd.get("ml_explain") or {}).get("predicted_label"),
                "ml_confidence": (sd.get("ml_explain") or {}).get("ml_confidence"),
            },
        })

    # Post-impact movement & hybrid check
    if ml_analysis:
        hy = ml_analysis.get("hybrid_assessment") or {}
        for pic in hy.get("post_impact_checks") or []:
            steps.append({
                "stage": "post_impact_movement",
                "title": "Post-Impact Movement Verification",
                "timestamp": None,
                "row_index": pic.get("row_index"),
                "evidence_type": "sensor_observation",
                "confirmed_observation": True,
                "details": pic.get("reason") or "",
                "values": {
                    "inactivity_detected": pic.get("inactivity_detected"),
                    "post_mean_speed_kmh": pic.get("post_mean_speed_kmh"),
                    "post_mean_gyro_dps": pic.get("post_mean_gyro_dps"),
                },
            })

        steps.append({
            "stage": "hybrid_assessment",
            "title": f"Hybrid Assessment: {hy.get('assessment_label', 'N/A')}",
            "timestamp": analysis_row.get("completed_at") or analysis_row.get("created_at"),
            "row_index": None,
            "evidence_type": "hybrid_model_inference",
            "confirmed_observation": False,
            "details": " ".join(hy.get("reasons") or ["No crash criteria met."]),
            "values": {
                "assessment": hy.get("assessment"),
                "emergency_recommended": hy.get("emergency_recommended"),
                "model_version": (ml_analysis.get("model_status") or {}).get("model_version"),
                "disclaimer": hy.get("disclaimer"),
            },
        })

    # GPS summary step
    if gps_points:
        first_g, last_g = gps_points[0], gps_points[-1]
        steps.append({
            "stage": "gps_location",
            "title": "GPS Track Summary",
            "timestamp": first_g.get("timestamp"),
            "row_index": first_g.get("row_index"),
            "evidence_type": "gps_observation",
            "confirmed_observation": True,
            "details": (
                f"{len(gps_points)} valid GPS fix(es) recorded "
                f"(start {first_g['lat']:.5f}, {first_g['lon']:.5f} → end {last_g['lat']:.5f}, {last_g['lon']:.5f})."
            ),
            "values": {
                "fix_count": len(gps_points),
                "is_synthetic": bool(analysis_row.get("is_synthetic", 0)),
            },
        })

    if event_type_filter and event_type_filter != "ALL":
        steps = [s for s in steps if s.get("stage") == event_type_filter]

    return {
        "analysis_id": analysis_row["id"],
        "filename": analysis_row["filename"],
        "is_synthetic": bool(analysis_row.get("is_synthetic", 0)),
        "accident_detected_rule_based": bool(accident_detection.get("detected")),
        "emergency_criteria_met": bool(accident_detection.get("emergency_criteria_met")),
        "evidence_status": (
            "suspected_crash_requires_verification"
            if accident_detection.get("detected")
            else "no_crash_evidence"
        ),
        "timeline": steps,
        "unavailable_evidence": unavailable,
        "disclaimer": (
            "Suspected crash classifications are analytical estimates combining sensor thresholds and "
            "experimental ML features. They are NOT confirmed accidents without human/physical verification."
        ),
    }
