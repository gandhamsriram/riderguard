"""
RIDERGUARD Personalized Rider Behavior Baseline (Phase 8)
Learns a rider's typical profile from ACTUAL stored trips (never fabricates history).
Returns explicit insufficient-data state when fewer than 3 trips exist.
"""
from typing import Dict, List, Any, Optional
import numpy as np


def compute_rider_baseline(
    analyses: List[Dict[str, Any]],
    events_by_analysis: Dict[str, List[Dict[str, Any]]],
    rider_id: Optional[str] = None,
    min_trips: int = 3,
) -> Dict[str, Any]:
    """Compute a rider's historical baseline and compare the latest trip against it."""
    scoped = [a for a in analyses if (rider_id is None or a.get("rider_id") == rider_id)]
    if len(scoped) < min_trips:
        return {
            "sufficient_data": False,
            "rider_id": rider_id,
            "trip_count": len(scoped),
            "min_trips_required": min_trips,
            "message": "Insufficient rider history to establish a personalized baseline.",
            "baseline": None,
            "latest_comparison": None,
        }

    scores = [float(a["safety_score"]) for a in scoped if a.get("safety_score") is not None]
    braking_counts, accel_counts, rot_counts, total_ev = [], [], [], []
    for a in scoped:
        evs = events_by_analysis.get(a["id"], [])
        total_ev.append(len(evs))
        braking_counts.append(sum(1 for e in evs if e.get("category") == "sudden_braking"))
        accel_counts.append(sum(1 for e in evs if e.get("category") == "high_acceleration"))
        rot_counts.append(sum(1 for e in evs if e.get("category") == "abrupt_rotation"))

    baseline = {
        "avg_safety_score": round(float(np.mean(scores)), 1) if scores else None,
        "std_safety_score": round(float(np.std(scores)), 1) if scores else None,
        "avg_events_per_trip": round(float(np.mean(total_ev)), 2),
        "avg_braking_per_trip": round(float(np.mean(braking_counts)), 2),
        "avg_accel_per_trip": round(float(np.mean(accel_counts)), 2),
        "avg_rotation_per_trip": round(float(np.mean(rot_counts)), 2),
    }

    latest = sorted(scoped, key=lambda x: x.get("created_at", ""))[-1]
    latest_score = float(latest["safety_score"]) if latest.get("safety_score") is not None else None
    latest_evs = events_by_analysis.get(latest["id"], [])

    # Compare latest trip against prior historical baseline (excluding latest itself)
    prior_scores = [float(a["safety_score"]) for a in scoped if a["id"] != latest["id"] and a.get("safety_score") is not None]
    prior_avg = float(np.mean(prior_scores)) if prior_scores else baseline["avg_safety_score"]

    status = "normal_variation"
    if latest_score is not None and prior_avg is not None:
        diff = latest_score - prior_avg
        if diff >= 8.0:
            status = "improving"
        elif diff <= -8.0:
            status = "deteriorating"
        elif abs(len(latest_evs) - baseline["avg_events_per_trip"]) >= 4:
            status = "unusual_behavior"

    return {
        "sufficient_data": True,
        "rider_id": rider_id,
        "trip_count": len(scoped),
        "min_trips_required": min_trips,
        "baseline": baseline,
        "latest_comparison": {
            "analysis_id": latest["id"],
            "latest_score": latest_score,
            "latest_event_count": len(latest_evs),
            "status": status,
        },
        "message": f"Baseline established from {len(scoped)} real trip record(s). Latest status: {status.replace('_', ' ')}.",
    }
