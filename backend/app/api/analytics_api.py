"""
RIDERGUARD Advanced Analytics API (Phase 2)
Provides:
  - GET  /api/analytics/risk-zones : Cross-trip DBSCAN GPS risk-zone clustering
  - POST /api/analytics/compare    : Multi-trip comparative safety & telemetry metrics
"""
import json
import logging
import numpy as np
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.analytics.risk_zones import (
    cluster_risk_zones,
    compute_route_distance_km,
    compute_trip_duration_seconds,
    is_valid_coord,
)

logger = logging.getLogger(__name__)
router = APIRouter()


class CompareTripsRequest(BaseModel):
    analysis_ids: List[str] = Field(..., min_length=2, description="Two or more analysis IDs to compare")


def _safe_json(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


async def collect_gps_tagged_events(
    db,
    analysis_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Collect all real GPS-tagged events from SQLite.
    Uses event.supporting_data first, falling back to matching stored GPS points
    from the same trip by timestamp or row_index. Never fabricates coordinates.
    """
    if analysis_id:
        cursor = await db.execute(
            """SELECT e.id, e.analysis_id, e.timestamp, e.row_index, e.category,
                      e.severity, e.magnitude, e.supporting_data,
                      a.filename, a.gps_points_json
               FROM events e
               JOIN analyses a ON a.id = e.analysis_id
               WHERE e.analysis_id = ?""",
            (analysis_id,),
        )
    else:
        cursor = await db.execute(
            """SELECT e.id, e.analysis_id, e.timestamp, e.row_index, e.category,
                      e.severity, e.magnitude, e.supporting_data,
                      a.filename, a.gps_points_json
               FROM events e
               JOIN analyses a ON a.id = e.analysis_id"""
        )

    rows = await cursor.fetchall()
    gps_cache: Dict[str, List[Dict[str, Any]]] = {}
    tagged: List[Dict[str, Any]] = []

    for r in rows:
        rd = dict(r)
        sd = _safe_json(rd.get("supporting_data"), {})
        lat = sd.get("gps_lat")
        lon = sd.get("gps_lon")

        if not is_valid_coord(lat, lon):
            aid = rd["analysis_id"]
            if aid not in gps_cache:
                gps_cache[aid] = _safe_json(rd.get("gps_points_json"), [])
            pts = gps_cache[aid]
            match = None
            if rd.get("timestamp"):
                match = next((p for p in pts if p.get("timestamp") == rd["timestamp"]), None)
            if not match and rd.get("row_index") is not None and pts:
                match = min(
                    (p for p in pts if p.get("row_index") is not None),
                    key=lambda p: abs(p["row_index"] - rd["row_index"]),
                    default=None,
                )
            if match:
                lat, lon = match.get("lat"), match.get("lon")

        if is_valid_coord(lat, lon):
            tagged.append({
                "event_id": rd["id"],
                "analysis_id": rd["analysis_id"],
                "filename": rd.get("filename"),
                "lat": float(lat),
                "lon": float(lon),
                "category": rd.get("category"),
                "severity": rd.get("severity"),
                "magnitude": rd.get("magnitude"),
                "timestamp": rd.get("timestamp"),
            })

    return tagged


@router.get("/risk-zones")
async def get_risk_zones(
    eps_meters: float = Query(150.0, ge=25.0, le=2000.0, description="DBSCAN neighborhood radius in meters"),
    min_samples: int = Query(2, ge=2, le=20, description="Minimum events required to form a risk zone"),
    analysis_id: Optional[str] = Query(None, description="Optional trip ID to scope clustering"),
):
    """Identify GPS risk zones across historical trips using Haversine DBSCAN."""
    db = await get_db()
    try:
        tagged = await collect_gps_tagged_events(db, analysis_id=analysis_id)
        result = cluster_risk_zones(tagged, eps_meters=eps_meters, min_samples=min_samples)
        return result
    finally:
        await db.close()


async def build_comparison_data(db, analysis_ids: List[str]) -> Dict[str, Any]:
    """Compute side-by-side comparison metrics for 2+ historical analyses."""
    trips: List[Dict[str, Any]] = []
    missing_ids: List[str] = []

    for aid in analysis_ids:
        cursor = await db.execute("SELECT * FROM analyses WHERE id = ?", (aid,))
        row = await cursor.fetchone()
        if not row:
            missing_ids.append(aid)
            continue
        rd = dict(row)

        # Fetch events
        ev_cur = await db.execute(
            "SELECT category, severity, magnitude FROM events WHERE analysis_id = ?",
            (aid,),
        )
        ev_rows = [dict(r) for r in await ev_cur.fetchall()]

        cat_counts: Dict[str, int] = {
            "sudden_braking": 0,
            "high_acceleration": 0,
            "abrupt_rotation": 0,
            "suspected_impact": 0,
            "possible_crash": 0,
            "speed_anomaly": 0,
            "instability": 0,
        }
        sev_counts: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
        for ev in ev_rows:
            cat = ev.get("category", "")
            sev = ev.get("severity", "")
            if cat in cat_counts:
                cat_counts[cat] += 1
            if sev in sev_counts:
                sev_counts[sev] += 1

        # Fetch score breakdown
        bd_cur = await db.execute(
            "SELECT category, score, available FROM score_breakdown WHERE analysis_id = ?",
            (aid,),
        )
        bd_rows = [dict(r) for r in await bd_cur.fetchall()]
        category_scores = {
            br["category"]: round(float(br["score"]), 1)
            for br in bd_rows
            if br.get("available")
        }

        gps_points = _safe_json(rd.get("gps_points_json"), [])
        time_series = _safe_json(rd.get("time_series_json"), [])
        ml_data = _safe_json(rd.get("ml_results_json"), None)
        ml_behavior = (ml_data or {}).get("behavior_report") or {}
        ml_hybrid = (ml_data or {}).get("hybrid_assessment") or {}
        ml_status = (ml_data or {}).get("model_status") or {}

        distance_km = compute_route_distance_km(gps_points)
        duration_s = compute_trip_duration_seconds(time_series, gps_points)

        speeds = [
            float(pt["values"]["speed"])
            for pt in time_series
            if isinstance(pt.get("values"), dict) and pt["values"].get("speed") is not None
        ]
        accels = [
            float(pt["values"]["accel_magnitude"])
            for pt in time_series
            if isinstance(pt.get("values"), dict) and pt["values"].get("accel_magnitude") is not None
        ]
        linear_accels = [
            float(pt["values"]["linear_accel_magnitude"])
            for pt in time_series
            if isinstance(pt.get("values"), dict) and pt["values"].get("linear_accel_magnitude") is not None
        ]

        total_events = len(ev_rows)
        events_per_km = round(total_events / distance_km, 2) if distance_km > 0.05 else None

        trips.append({
            "id": rd["id"],
            "filename": rd["filename"],
            "created_at": rd["created_at"],
            "is_synthetic": bool(rd.get("is_synthetic", 0)),
            "safety_score": round(float(rd.get("safety_score") or 0), 1),
            "risk_classification": rd.get("risk_classification", "insufficient_data"),
            "verdict": rd.get("verdict", ""),
            "total_events": total_events,
            "crash_event_count": int(rd.get("crash_event_count") or 0),
            "category_counts": cat_counts,
            "severity_counts": sev_counts,
            "category_scores": category_scores,
            "distance_km": distance_km,
            "duration_seconds": round(duration_s, 1),
            "events_per_km": events_per_km,
            "speed_avg_kmh": round(float(np.mean(speeds)), 1) if speeds else None,
            "speed_max_kmh": round(float(np.max(speeds)), 1) if speeds else None,
            "accel_mean_g": round(float(np.mean(accels)), 3) if accels else None,
            "accel_max_g": round(float(np.max(accels)), 3) if accels else None,
            "accel_p95_g": round(float(np.percentile(accels, 95)), 3) if accels else None,
            "linear_accel_max_g": round(float(np.max(linear_accels)), 3) if linear_accels else None,
            "has_gps": len(gps_points) > 0,
            "has_telemetry": len(time_series) > 0,
            "analysis_method": rd.get("analysis_method", "rule_based"),
            "model_version": rd.get("model_version"),
            "ml_available": ml_data is not None,
            "ml_overall_behavior": ml_behavior.get("overall_behavior"),
            "ml_behavior_distribution": ml_behavior.get("behavior_distribution", {}),
            "ml_anomaly_count": (ml_data or {}).get("anomaly_count"),
            "ml_avg_confidence": (ml_data or {}).get("avg_ml_confidence"),
            "ml_hybrid_assessment": ml_hybrid.get("assessment"),
            "ml_hybrid_label": ml_hybrid.get("assessment_label"),
            "ml_dataset_type": ml_status.get("dataset_type"),
        })

    if missing_ids:
        raise HTTPException(
            status_code=404,
            detail=f"Analysis record(s) not found: {', '.join(missing_ids)}",
        )

    # Sort chronologically for trend charts while computing deltas from first -> latest
    trips_chronological = sorted(trips, key=lambda t: t["created_at"])
    baseline = trips_chronological[0]
    latest = trips_chronological[-1]

    score_delta = round(latest["safety_score"] - baseline["safety_score"], 1)
    events_delta = latest["total_events"] - baseline["total_events"]
    epk_delta = None
    if baseline["events_per_km"] is not None and latest["events_per_km"] is not None:
        epk_delta = round(latest["events_per_km"] - baseline["events_per_km"], 2)

    if score_delta > 2:
        overall_trend = "improved"
    elif score_delta < -2:
        overall_trend = "deteriorated"
    else:
        overall_trend = "stable"

    best_trip = max(trips_chronological, key=lambda t: t["safety_score"])
    worst_trip = min(trips_chronological, key=lambda t: t["safety_score"])

    # Deterministic, template-based comparison explanation (no external generative AI APIs)
    explanation_parts = [
        f"Compared {len(trips_chronological)} trips from {baseline['created_at'][:10]} to {latest['created_at'][:10]}.",
        f"Safety score moved from {baseline['safety_score']:.1f} to {latest['safety_score']:.1f} "
        f"({'+' if score_delta >= 0 else ''}{score_delta:.1f} pts, {overall_trend}).",
        f"Total detected events changed by {'+' if events_delta >= 0 else ''}{events_delta} "
        f"({baseline['total_events']} → {latest['total_events']}).",
    ]
    if epk_delta is not None:
        explanation_parts.append(
            f"Event density shifted from {baseline['events_per_km']:.2f} to {latest['events_per_km']:.2f} events/km."
        )
    if baseline.get("ml_anomaly_count") is not None and latest.get("ml_anomaly_count") is not None:
        ad = latest["ml_anomaly_count"] - baseline["ml_anomaly_count"]
        explanation_parts.append(
            f"Isolation Forest anomalies changed by {'+' if ad >= 0 else ''}{ad} "
            f"({baseline['ml_anomaly_count']} → {latest['ml_anomaly_count']})."
        )
    if latest.get("ml_overall_behavior"):
        explanation_parts.append(f"Latest trip ML behavior profile: {latest['ml_overall_behavior']}.")

    return {
        "trips": trips_chronological,
        "summary": {
            "compared_count": len(trips_chronological),
            "baseline_trip_id": baseline["id"],
            "latest_trip_id": latest["id"],
            "score_delta": score_delta,
            "events_delta": events_delta,
            "events_per_km_delta": epk_delta,
            "overall_trend": overall_trend,
            "best_trip_id": best_trip["id"],
            "best_trip_score": best_trip["safety_score"],
            "worst_trip_id": worst_trip["id"],
            "worst_trip_score": worst_trip["safety_score"],
            "avg_safety_score": round(float(np.mean([t["safety_score"] for t in trips_chronological])), 1),
            "comparison_explanation": " ".join(explanation_parts),
        },
    }


@router.post("/compare")
async def compare_trips(request: CompareTripsRequest):
    """Compare two or more historical trips across safety and telemetry metrics."""
    unique_ids = list(dict.fromkeys(request.analysis_ids))
    if len(unique_ids) < 2:
        raise HTTPException(
            status_code=400,
            detail="Select at least 2 distinct trips to compare.",
        )

    db = await get_db()
    try:
        return await build_comparison_data(db, unique_ids)
    finally:
        await db.close()
