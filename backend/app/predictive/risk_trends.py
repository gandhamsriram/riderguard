"""
RIDERGUARD Temporal Risk Trend Analysis (Phase 8)
Evaluates actual historical risk scores across saved trips (never fabricates data).
"""
from typing import Dict, List, Any
import numpy as np


def compute_risk_trends(predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute trend series and recent-vs-previous comparison from real predictions."""
    valid = [p for p in predictions if p.get("risk_score") is not None]
    if not valid:
        return {
            "sufficient_data": False,
            "trend": "insufficient_data",
            "series": [],
            "avg_risk_score": None,
            "delta": None,
            "message": "No stored risk predictions available for trend analysis.",
        }

    ordered = sorted(valid, key=lambda p: p.get("created_at") or "")
    scores = [float(p["risk_score"]) for p in ordered]
    series = [
        {
            "analysis_id": p.get("analysis_id"),
            "timestamp": p.get("created_at"),
            "risk_score": float(p["risk_score"]),
            "risk_level": p.get("risk_level"),
        }
        for p in ordered
    ]

    trend = "stable"
    delta = None
    if len(scores) >= 2:
        mid = len(scores) // 2
        prev_avg = float(np.mean(scores[:mid]))
        curr_avg = float(np.mean(scores[mid:]))
        delta = round(curr_avg - prev_avg, 1)
        if delta > 5.0:
            trend = "deteriorating"
        elif delta < -5.0:
            trend = "improving"

    dist: Dict[str, int] = {"LOW": 0, "MODERATE": 0, "HIGH": 0, "CRITICAL": 0}
    for p in ordered:
        lvl = str(p.get("risk_level", "LOW")).upper()
        if lvl in dist:
            dist[lvl] += 1

    return {
        "sufficient_data": True,
        "trend": trend,
        "series": series,
        "risk_distribution": dist,
        "avg_risk_score": round(float(np.mean(scores)), 1),
        "delta": delta,
        "message": f"Trend computed from {len(ordered)} trip prediction(s): {trend}.",
    }
