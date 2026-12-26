"""
RIDERGUARD Preliminary Vehicle Health Indicators (Phase 6)
Scans available telemetry & ML outputs for vibration, impact, gyro, and drift
patterns that may suggest physical inspection.

IMPORTANT:
These are preliminary sensor-based maintenance indicators, NOT certified
mechanical diagnostics or confirmed failures.
"""
from typing import Dict, List, Any, Optional
import numpy as np


def analyze_vehicle_health(
    analyses: List[Dict[str, Any]],
    events_by_analysis: Dict[str, List[Dict[str, Any]]],
    time_series_by_analysis: Dict[str, List[Dict[str, Any]]],
    ml_by_analysis: Dict[str, Optional[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Derive preliminary vehicle-health inspection indicators from stored trips."""
    if not analyses:
        return []

    latest_id = analyses[0]["id"]
    pothole_cnt = 0
    impact_cnt = 0
    instability_cnt = 0
    gyro_stds: List[float] = []
    accel_stds: List[float] = []
    high_freq_ratios: List[float] = []

    for a in analyses:
        aid = a["id"]
        for ev in events_by_analysis.get(aid, []):
            cat = ev.get("category", "")
            if cat == "suspected_impact":
                impact_cnt += 1
            elif cat == "instability":
                instability_cnt += 1

        ml = ml_by_analysis.get(aid)
        if ml:
            dist = (ml.get("behavior_report") or {}).get("behavior_distribution") or {}
            pothole_cnt += int(dist.get("pothole_impact") or 0)

        ts = time_series_by_analysis.get(aid, [])
        if ts:
            g_vals = [float(p["values"]["gyro_magnitude"]) for p in ts if isinstance(p.get("values"), dict) and p["values"].get("gyro_magnitude") is not None]
            a_vals = [float(p["values"]["accel_magnitude"]) for p in ts if isinstance(p.get("values"), dict) and p["values"].get("accel_magnitude") is not None]
            if len(g_vals) >= 10:
                gyro_stds.append(float(np.std(g_vals)))
            if len(a_vals) >= 10:
                accel_stds.append(float(np.std(a_vals)))
                centered = np.array(a_vals) - np.mean(a_vals)
                power = np.abs(np.fft.rfft(centered)) ** 2
                tot = float(np.sum(power[1:])) if len(power) > 1 else 0.0
                if tot > 1e-9:
                    hf = float(np.sum(power[len(power) // 2 :]) / tot)
                    high_freq_ratios.append(hf)

    indicators: List[Dict[str, Any]] = []

    if pothole_cnt >= 2 or impact_cnt >= 2:
        sev = "high" if (pothole_cnt + impact_cnt) >= 6 else "medium"
        indicators.append({
            "indicator_key": "suspension_inspection",
            "analysis_id": latest_id,
            "title": "Suspension Inspection Recommended",
            "severity": sev,
            "evidence": (
                f"Detected {pothole_cnt} pothole-like segment(s) and {impact_cnt} suspected impact(s) "
                f"across {len(analyses)} trip(s). Physical inspection advised (not a confirmed failure)."
            ),
        })

    if accel_stds and float(np.mean(accel_stds)) > 0.45:
        indicators.append({
            "indicator_key": "vibration_pattern_inspection",
            "analysis_id": latest_id,
            "title": "Vibration Pattern Requires Inspection",
            "severity": "medium" if float(np.mean(accel_stds)) < 0.75 else "high",
            "evidence": (
                f"Mean acceleration variability across trips is {float(np.mean(accel_stds)):.2f}g "
                f"(elevated above typical smooth-ride baseline)."
            ),
        })

    if high_freq_ratios and float(np.mean(high_freq_ratios)) > 0.45:
        indicators.append({
            "indicator_key": "tyre_inspection",
            "analysis_id": latest_id,
            "title": "Tyre Inspection Recommended",
            "severity": "low" if float(np.mean(high_freq_ratios)) < 0.6 else "medium",
            "evidence": (
                f"High-frequency acceleration energy ratio averaged {float(np.mean(high_freq_ratios)) * 100:.1f}%, "
                f"which may correlate with tyre wear, pressure, or rough road surfaces."
            ),
        })

    if (gyro_stds and float(np.mean(gyro_stds)) > 45.0) or instability_cnt >= 3:
        indicators.append({
            "indicator_key": "sensor_calibration",
            "analysis_id": latest_id,
            "title": "Sensor Calibration / Mount Check May Be Required",
            "severity": "low",
            "evidence": (
                f"Mean gyro variability={float(np.mean(gyro_stds)):.1f} deg/s; "
                f"instability events={instability_cnt}. Verify IMU mount rigidity."
            ),
        })

    return indicators
