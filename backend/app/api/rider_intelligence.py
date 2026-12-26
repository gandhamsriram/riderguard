"""
RIDERGUARD Phase 6 API Router
Endpoints:
  - /api/riders                 (GET, POST, PUT/{id}, DELETE/{id})
  - /api/vehicles               (GET, POST, PUT/{id}, DELETE/{id})
  - /api/intelligence/overview
  - /api/intelligence/recommendations (GET, POST /refresh, PUT /{id})
  - /api/intelligence/safety-history
  - /api/intelligence/accident-timeline/{analysis_id}
  - /api/geofences              (GET, POST, PUT/{id}, DELETE/{id}, GET /events, POST /evaluate/{analysis_id})
  - /api/vehicle-health         (GET, POST /scan, PUT /{id})
"""
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.intelligence.recommendations import generate_recommendations
from app.intelligence.safety_history import compute_safety_history
from app.intelligence.accident_timeline import build_accident_timeline
from app.intelligence.geofencing import evaluate_geofences_for_track
from app.intelligence.vehicle_health import analyze_vehicle_health

logger = logging.getLogger(__name__)

riders_router = APIRouter()
vehicles_router = APIRouter()
intelligence_router = APIRouter()
geofences_router = APIRouter()
vehicle_health_router = APIRouter()

_ALLOWED_REC_STATUS = {"new", "in_progress", "completed"}
_ALLOWED_HEALTH_STATUS = {"open", "inspected", "dismissed"}


def _safe_json(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


# ── Pydantic Models ──────────────────────────────────────────────────

class RiderCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=100)
    age_range: Optional[str] = Field(None, max_length=40)
    experience_category: Optional[str] = Field(None, max_length=50)


class VehicleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    manufacturer: Optional[str] = Field(None, max_length=80)
    model: Optional[str] = Field(None, max_length=80)
    vehicle_type: Optional[str] = Field("Two-Wheeler", max_length=60)
    registration_id: Optional[str] = Field(None, max_length=40)


class StatusUpdate(BaseModel):
    status: str


class GeofenceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    center_lat: float = Field(..., ge=-90.0, le=90.0)
    center_lon: float = Field(..., ge=-180.0, le=180.0)
    radius_meters: float = Field(..., ge=25.0, le=50000.0)
    zone_type: str = Field("safety_zone", max_length=40)
    enabled: bool = True


# ── Helper to load analyses + events + ML ────────────────────────────

async def _load_all_trip_context(db):
    cur = await db.execute("SELECT * FROM analyses ORDER BY created_at DESC")
    analyses = [dict(r) for r in await cur.fetchall()]

    ev_cur = await db.execute("SELECT * FROM events ORDER BY row_index")
    events_by_a: Dict[str, List[Dict[str, Any]]] = {}
    for er in await ev_cur.fetchall():
        ed = dict(er)
        ed["supporting_data"] = _safe_json(ed.get("supporting_data"), {})
        events_by_a.setdefault(ed["analysis_id"], []).append(ed)

    ml_by_a: Dict[str, Optional[Dict[str, Any]]] = {}
    ts_by_a: Dict[str, List[Dict[str, Any]]] = {}
    for a in analyses:
        aid = a["id"]
        ml_by_a[aid] = _safe_json(a.get("ml_results_json"), None)
        ts_by_a[aid] = _safe_json(a.get("time_series_json"), [])

    return analyses, events_by_a, ml_by_a, ts_by_a


# ── Rider Profiles ───────────────────────────────────────────────────

@riders_router.get("")
@riders_router.get("/")
async def list_riders():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM rider_profiles ORDER BY created_at DESC")
        return {"riders": [dict(r) for r in await cur.fetchall()]}
    finally:
        await db.close()


@riders_router.post("")
@riders_router.post("/")
async def create_rider(payload: RiderCreate):
    now = datetime.now(timezone.utc).isoformat()
    rid = str(uuid.uuid4())
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO rider_profiles (id, display_name, age_range, experience_category, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (rid, payload.display_name.strip(), payload.age_range, payload.experience_category, now, now),
        )
        await db.commit()
        return {"id": rid, **payload.model_dump(), "created_at": now, "updated_at": now}
    finally:
        await db.close()


@riders_router.put("/{rider_id}")
async def update_rider(rider_id: str, payload: RiderCreate):
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM rider_profiles WHERE id = ?", (rider_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Rider profile not found.")
        await db.execute(
            """UPDATE rider_profiles SET display_name = ?, age_range = ?, experience_category = ?, updated_at = ?
               WHERE id = ?""",
            (payload.display_name.strip(), payload.age_range, payload.experience_category, now, rider_id),
        )
        await db.commit()
        return {"id": rider_id, **payload.model_dump(), "updated_at": now}
    finally:
        await db.close()


@riders_router.delete("/{rider_id}")
async def delete_rider(rider_id: str):
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM rider_profiles WHERE id = ?", (rider_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Rider profile not found.")
        # Preserve old trip records by detaching reference
        await db.execute("UPDATE analyses SET rider_id = NULL WHERE rider_id = ?", (rider_id,))
        await db.execute("DELETE FROM rider_profiles WHERE id = ?", (rider_id,))
        await db.commit()
        return {"status": "deleted", "id": rider_id}
    finally:
        await db.close()


# ── Vehicle Profiles ─────────────────────────────────────────────────

@vehicles_router.get("")
@vehicles_router.get("/")
async def list_vehicles():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM vehicle_profiles ORDER BY created_at DESC")
        return {"vehicles": [dict(r) for r in await cur.fetchall()]}
    finally:
        await db.close()


@vehicles_router.post("")
@vehicles_router.post("/")
async def create_vehicle(payload: VehicleCreate):
    now = datetime.now(timezone.utc).isoformat()
    vid = str(uuid.uuid4())
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO vehicle_profiles
               (id, name, manufacturer, model, vehicle_type, registration_id, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (vid, payload.name.strip(), payload.manufacturer, payload.model, payload.vehicle_type, payload.registration_id, now, now),
        )
        await db.commit()
        return {"id": vid, **payload.model_dump(), "created_at": now, "updated_at": now}
    finally:
        await db.close()


@vehicles_router.put("/{vehicle_id}")
async def update_vehicle(vehicle_id: str, payload: VehicleCreate):
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM vehicle_profiles WHERE id = ?", (vehicle_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Vehicle profile not found.")
        await db.execute(
            """UPDATE vehicle_profiles
               SET name = ?, manufacturer = ?, model = ?, vehicle_type = ?, registration_id = ?, updated_at = ?
               WHERE id = ?""",
            (payload.name.strip(), payload.manufacturer, payload.model, payload.vehicle_type, payload.registration_id, now, vehicle_id),
        )
        await db.commit()
        return {"id": vehicle_id, **payload.model_dump(), "updated_at": now}
    finally:
        await db.close()


@vehicles_router.delete("/{vehicle_id}")
async def delete_vehicle(vehicle_id: str):
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM vehicle_profiles WHERE id = ?", (vehicle_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Vehicle profile not found.")
        await db.execute("UPDATE analyses SET vehicle_id = NULL WHERE vehicle_id = ?", (vehicle_id,))
        await db.execute("UPDATE vehicle_health_indicators SET vehicle_id = NULL WHERE vehicle_id = ?", (vehicle_id,))
        await db.execute("DELETE FROM vehicle_profiles WHERE id = ?", (vehicle_id,))
        await db.commit()
        return {"status": "deleted", "id": vehicle_id}
    finally:
        await db.close()


# ── Recommendations ──────────────────────────────────────────────────

async def _sync_recommendations(db) -> List[Dict[str, Any]]:
    analyses, events_by_a, ml_by_a, _ = await _load_all_trip_context(db)
    generated = generate_recommendations(analyses, events_by_a, ml_by_a)
    now = datetime.now(timezone.utc).isoformat()

    for rec in generated:
        await db.execute(
            """INSERT INTO recommendations
               (id, analysis_id, fingerprint, title, description, priority, source_type, evidence, event_count, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
               ON CONFLICT(fingerprint) DO UPDATE SET
                 analysis_id = excluded.analysis_id,
                 description = excluded.description,
                 priority = excluded.priority,
                 evidence = excluded.evidence,
                 event_count = excluded.event_count,
                 updated_at = excluded.updated_at""",
            (
                str(uuid.uuid4()), rec["analysis_id"], rec["fingerprint"],
                rec["title"], rec["description"], rec["priority"],
                rec["source_type"], rec["evidence"], rec["event_count"], now, now,
            ),
        )
    await db.commit()

    cur = await db.execute(
        "SELECT * FROM recommendations ORDER BY CASE priority WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC, event_count DESC"
    )
    return [dict(r) for r in await cur.fetchall()]


@intelligence_router.get("/recommendations")
async def get_recommendations():
    db = await get_db()
    try:
        cur = await db.execute(
            "SELECT * FROM recommendations ORDER BY CASE priority WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END DESC, event_count DESC"
        )
        rows = [dict(r) for r in await cur.fetchall()]
        if not rows:
            rows = await _sync_recommendations(db)
        return {"recommendations": rows, "total": len(rows)}
    finally:
        await db.close()


@intelligence_router.post("/recommendations/refresh")
async def refresh_recommendations():
    db = await get_db()
    try:
        rows = await _sync_recommendations(db)
        return {"recommendations": rows, "total": len(rows)}
    finally:
        await db.close()


@intelligence_router.put("/recommendations/{rec_id}")
async def update_recommendation_status(rec_id: str, payload: StatusUpdate):
    if payload.status not in _ALLOWED_REC_STATUS:
        raise HTTPException(status_code=400, detail=f"Invalid status. Allowed: {sorted(_ALLOWED_REC_STATUS)}")
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM recommendations WHERE id = ?", (rec_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Recommendation not found.")
        await db.execute("UPDATE recommendations SET status = ?, updated_at = ? WHERE id = ?", (payload.status, now, rec_id))
        await db.commit()
        return {"id": rec_id, "status": payload.status, "updated_at": now}
    finally:
        await db.close()


# ── Safety History ───────────────────────────────────────────────────

@intelligence_router.get("/safety-history")
async def get_safety_history(
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
):
    db = await get_db()
    try:
        cur = await db.execute("SELECT id, safety_score, risk_classification, event_count, created_at FROM analyses ORDER BY created_at ASC")
        analyses = [dict(r) for r in await cur.fetchall()]
        return compute_safety_history(analyses, period=period, start_date=start_date, end_date=end_date)
    finally:
        await db.close()


# ── Accident Timeline ────────────────────────────────────────────────

@intelligence_router.get("/accident-timeline/{analysis_id}")
async def get_accident_timeline(
    analysis_id: str,
    event_type: Optional[str] = Query(None),
):
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        rd = dict(row)

        ev_cur = await db.execute("SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index", (analysis_id,))
        events = []
        for er in await ev_cur.fetchall():
            ed = dict(er)
            ed["supporting_data"] = _safe_json(ed.get("supporting_data"), {})
            events.append(ed)

        acc = _safe_json(rd.get("accident_detection_json"), {"detected": any(e["category"] == "possible_crash" for e in events)})
        ml = _safe_json(rd.get("ml_results_json"), None)
        ts = _safe_json(rd.get("time_series_json"), [])
        gps = _safe_json(rd.get("gps_points_json"), [])

        return build_accident_timeline(rd, events, acc, ml, ts, gps, event_type_filter=event_type)
    finally:
        await db.close()


# ── Intelligence Overview ────────────────────────────────────────────

@intelligence_router.get("/overview")
async def get_intelligence_overview():
    db = await get_db()
    try:
        analyses, events_by_a, ml_by_a, ts_by_a = await _load_all_trip_context(db)
        history_summary = compute_safety_history(analyses, period="daily")

        behavior_totals = {
            "sudden_braking": 0,
            "high_acceleration": 0,
            "abrupt_rotation": 0,
            "suspected_impact": 0,
            "possible_crash": 0,
            "speed_anomaly": 0,
            "pothole_impact_ml": 0,
        }
        total_risky = 0
        recent_crashes = []

        for a in analyses:
            aid = a["id"]
            evs = events_by_a.get(aid, [])
            for ev in evs:
                cat = ev.get("category", "")
                if cat in behavior_totals:
                    behavior_totals[cat] += 1
                if ev.get("severity") in ("high", "critical"):
                    total_risky += 1
                if cat == "possible_crash":
                    recent_crashes.append({
                        "analysis_id": aid,
                        "filename": a["filename"],
                        "event_id": ev["id"],
                        "timestamp": ev.get("timestamp"),
                        "magnitude": ev.get("magnitude"),
                        "severity": ev.get("severity"),
                    })
            ml = ml_by_a.get(aid)
            if ml:
                dist = (ml.get("behavior_report") or {}).get("behavior_distribution") or {}
                behavior_totals["pothole_impact_ml"] += int(dist.get("pothole_impact") or 0)

        recs = await _sync_recommendations(db)
        health_rows = await _sync_vehicle_health(db, analyses, events_by_a, ts_by_a, ml_by_a)

        return {
            "total_trips": len(analyses),
            "current_safety_score": history_summary.get("average_score"),
            "total_risky_events": total_risky,
            "improvement_pct": history_summary.get("improvement_pct"),
            "trend": history_summary.get("trend"),
            "behavior_totals": behavior_totals,
            "top_recommendations": recs[:5],
            "vehicle_health_alerts": health_rows[:5],
            "recent_suspected_crashes": recent_crashes[:5],
            "disclaimer": (
                "Analytical estimates and preliminary sensor-based indicators only. "
                "Not confirmed accidents or certified mechanical diagnostics."
            ),
        }
    finally:
        await db.close()


# ── Geofences ────────────────────────────────────────────────────────

@geofences_router.get("")
@geofences_router.get("/")
async def list_geofences():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM geofences ORDER BY created_at DESC")
        rows = [dict(r) for r in await cur.fetchall()]
        for r in rows:
            r["enabled"] = bool(r["enabled"])
        return {"geofences": rows, "total": len(rows)}
    finally:
        await db.close()


@geofences_router.post("")
@geofences_router.post("/")
async def create_geofence(payload: GeofenceCreate):
    now = datetime.now(timezone.utc).isoformat()
    gid = str(uuid.uuid4())
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO geofences (id, name, center_lat, center_lon, radius_meters, zone_type, enabled, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (gid, payload.name.strip(), payload.center_lat, payload.center_lon, payload.radius_meters, payload.zone_type, 1 if payload.enabled else 0, now, now),
        )
        await db.commit()
        return {"id": gid, **payload.model_dump(), "created_at": now, "updated_at": now}
    finally:
        await db.close()


@geofences_router.put("/{geofence_id}")
async def update_geofence(geofence_id: str, payload: GeofenceCreate):
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM geofences WHERE id = ?", (geofence_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Geofence not found.")
        await db.execute(
            """UPDATE geofences SET name = ?, center_lat = ?, center_lon = ?, radius_meters = ?, zone_type = ?, enabled = ?, updated_at = ?
               WHERE id = ?""",
            (payload.name.strip(), payload.center_lat, payload.center_lon, payload.radius_meters, payload.zone_type, 1 if payload.enabled else 0, now, geofence_id),
        )
        await db.commit()
        return {"id": geofence_id, **payload.model_dump(), "updated_at": now}
    finally:
        await db.close()


@geofences_router.delete("/{geofence_id}")
async def delete_geofence(geofence_id: str):
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM geofences WHERE id = ?", (geofence_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Geofence not found.")
        await db.execute("DELETE FROM geofences WHERE id = ?", (geofence_id,))
        await db.commit()
        return {"status": "deleted", "id": geofence_id}
    finally:
        await db.close()


@geofences_router.get("/events")
async def list_geofence_events():
    db = await get_db()
    try:
        cur = await db.execute(
            """SELECT ge.*, g.name AS geofence_name
               FROM geofence_events ge
               JOIN geofences g ON g.id = ge.geofence_id
               ORDER BY ge.created_at DESC
               LIMIT 100"""
        )
        return {"events": [dict(r) for r in await cur.fetchall()]}
    finally:
        await db.close()


@geofences_router.post("/evaluate/{analysis_id}")
async def evaluate_trip_geofences(analysis_id: str):
    db = await get_db()
    try:
        cur = await db.execute("SELECT id, gps_points_json, is_synthetic FROM analyses WHERE id = ?", (analysis_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        rd = dict(row)
        gps_pts = _safe_json(rd.get("gps_points_json"), [])
        if not gps_pts:
            return {"events": [], "message": "No valid GPS points in this trip for geofence evaluation."}

        gcur = await db.execute("SELECT * FROM geofences WHERE enabled = 1")
        zones = [dict(r) for r in await gcur.fetchall()]
        for z in zones:
            z["enabled"] = bool(z["enabled"])

        gps_source = "simulated" if rd.get("is_synthetic") else "real"
        transitions = evaluate_geofences_for_track(zones, gps_pts, gps_source=gps_source, analysis_id=analysis_id)

        now = datetime.now(timezone.utc).isoformat()
        await db.execute("DELETE FROM geofence_events WHERE analysis_id = ?", (analysis_id,))
        for tr in transitions:
            await db.execute(
                """INSERT INTO geofence_events
                   (id, geofence_id, analysis_id, event_type, gps_lat, gps_lon, gps_source, distance_meters, timestamp, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()), tr["geofence_id"], analysis_id,
                    tr["event_type"], tr["gps_lat"], tr["gps_lon"],
                    tr["gps_source"], tr["distance_meters"], tr.get("timestamp"), now,
                ),
            )
        await db.commit()
        return {"events": transitions, "count": len(transitions), "gps_source": gps_source}
    finally:
        await db.close()


# ── Vehicle Health ───────────────────────────────────────────────────

async def _sync_vehicle_health(db, analyses, events_by_a, ts_by_a, ml_by_a) -> List[Dict[str, Any]]:
    indicators = analyze_vehicle_health(analyses, events_by_a, ts_by_a, ml_by_a)
    now = datetime.now(timezone.utc).isoformat()

    for ind in indicators:
        await db.execute(
            """INSERT INTO vehicle_health_indicators
               (id, analysis_id, vehicle_id, indicator_key, title, severity, evidence, status, created_at, updated_at)
               VALUES (?, ?, NULL, ?, ?, ?, ?, 'open', ?, ?)
               ON CONFLICT(indicator_key) DO UPDATE SET
                 analysis_id = excluded.analysis_id,
                 severity = excluded.severity,
                 evidence = excluded.evidence,
                 updated_at = excluded.updated_at""",
            (
                str(uuid.uuid4()), ind["analysis_id"], ind["indicator_key"],
                ind["title"], ind["severity"], ind["evidence"], now, now,
            ),
        )
    await db.commit()

    cur = await db.execute("SELECT * FROM vehicle_health_indicators ORDER BY updated_at DESC")
    return [dict(r) for r in await cur.fetchall()]


@vehicle_health_router.get("")
@vehicle_health_router.get("/")
async def get_vehicle_health():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM vehicle_health_indicators ORDER BY updated_at DESC")
        rows = [dict(r) for r in await cur.fetchall()]
        if not rows:
            analyses, events_by_a, ml_by_a, ts_by_a = await _load_all_trip_context(db)
            rows = await _sync_vehicle_health(db, analyses, events_by_a, ts_by_a, ml_by_a)
        return {
            "indicators": rows,
            "total": len(rows),
            "disclaimer": "Preliminary sensor-based maintenance indicators, NOT certified mechanical diagnostics.",
        }
    finally:
        await db.close()


@vehicle_health_router.post("/scan")
async def scan_vehicle_health():
    db = await get_db()
    try:
        analyses, events_by_a, ml_by_a, ts_by_a = await _load_all_trip_context(db)
        rows = await _sync_vehicle_health(db, analyses, events_by_a, ts_by_a, ml_by_a)
        return {"indicators": rows, "total": len(rows)}
    finally:
        await db.close()


@vehicle_health_router.put("/{indicator_id}")
async def update_vehicle_health_status(indicator_id: str, payload: StatusUpdate):
    if payload.status not in _ALLOWED_HEALTH_STATUS:
        raise HTTPException(status_code=400, detail=f"Invalid status. Allowed: {sorted(_ALLOWED_HEALTH_STATUS)}")
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        cur = await db.execute("SELECT id FROM vehicle_health_indicators WHERE id = ?", (indicator_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Vehicle health indicator not found.")
        await db.execute("UPDATE vehicle_health_indicators SET status = ?, updated_at = ? WHERE id = ?", (payload.status, now, indicator_id))
        await db.commit()
        return {"id": indicator_id, "status": payload.status, "updated_at": now}
    finally:
        await db.close()
