"""
RIDERGUARD Analysis API
Runs the analysis pipeline and returns results.
"""
import asyncio
import logging
import os
import uuid
import json
from datetime import datetime, timezone
from typing import Optional, Tuple
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.schemas.models import (
    AnalysisRequest,
    AnalysisResult,
    AccidentDetectionResult,
    EmergencySimulationRequest,
    EmergencySimulationResponse,
    GPSPoint,
    TimeSeriesPoint,
)
from app.services.file_ingestion import parse_file
from app.analytics.pipeline import run_analysis
from app.api.upload import resolve_upload_info
from app.core.database import get_db
from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter()


def _find_nearest_gps(
    gps_points: list,
    target_row_index: Optional[int] = None,
    target_timestamp: Optional[str] = None,
) -> Tuple[Optional[float], Optional[float]]:
    """Find the closest valid GPS fix matching an event timestamp or row index."""
    if not gps_points:
        return None, None

    if target_timestamp:
        for pt in gps_points:
            if pt.get("timestamp") == target_timestamp:
                return pt.get("lat"), pt.get("lon")

    if target_row_index is not None:
        closest = min(
            (pt for pt in gps_points if pt.get("row_index") is not None),
            key=lambda pt: abs(pt["row_index"] - target_row_index),
            default=None,
        )
        if closest is not None:
            return closest.get("lat"), closest.get("lon")

    return None, None


@router.post("/run", response_model=AnalysisResult)
async def run_analysis_endpoint(request: AnalysisRequest):
    """
    Run the complete analysis pipeline on an uploaded dataset.
    CPU-intensive parsing and analytics run in a worker thread to keep the event loop responsive.
    Stores the result in SQLite for full historical restoration and report generation.
    """
    upload_info = await resolve_upload_info(request.upload_id)
    if not upload_info:
        raise HTTPException(
            status_code=404,
            detail="Upload not found. Please re-upload the file.",
        )

    # Parse the file off the event loop
    try:
        df, _, _ = await asyncio.to_thread(
            parse_file,
            upload_info["filepath"],
            request.selected_worksheet or upload_info.get("selected_worksheet"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Failed to read uploaded file '%s'.", upload_info.get("filename"))
        raise HTTPException(status_code=500, detail=f"Failed to read file: {str(e)}")

    # Validate mapping has at least some sensor columns
    if not request.column_mapping:
        raise HTTPException(
            status_code=400,
            detail="Column mapping is required. Map at least accelerometer or speed columns.",
        )

    # Check if this is synthetic demo data
    is_synthetic = (
        "synthetic" in upload_info.get("filename", "").lower()
        or "demo" in upload_info.get("filename", "").lower()
    )

    try:
        file_size = os.path.getsize(upload_info["filepath"])
    except OSError:
        file_size = None

    # Validate optional rider/vehicle profile IDs if provided
    if request.rider_id or request.vehicle_id:
        db = await get_db()
        try:
            if request.rider_id:
                cur = await db.execute("SELECT id FROM rider_profiles WHERE id = ?", (request.rider_id,))
                if not await cur.fetchone():
                    raise HTTPException(status_code=400, detail=f"Invalid rider_id: '{request.rider_id}' does not exist.")
            if request.vehicle_id:
                cur = await db.execute("SELECT id FROM vehicle_profiles WHERE id = ?", (request.vehicle_id,))
                if not await cur.fetchone():
                    raise HTTPException(status_code=400, detail=f"Invalid vehicle_id: '{request.vehicle_id}' does not exist.")
        finally:
            await db.close()

    # Run the analysis off the event loop
    analysis_id = str(uuid.uuid4())
    try:
        result = await asyncio.to_thread(
            run_analysis,
            df=df,
            column_mapping=request.column_mapping,
            units=request.units,
            filename=upload_info["filename"],
            analysis_id=analysis_id,
            is_synthetic=is_synthetic,
        )
        result.rider_id = request.rider_id
        result.vehicle_id = request.vehicle_id
    except Exception as e:
        logger.exception("Analysis pipeline failed for upload '%s'.", request.upload_id)
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {str(e)}. The uploaded file configuration has been preserved.",
        )

    # Store in database and log explicitly if persistence fails
    try:
        await _store_result(result, file_size=file_size)
    except Exception as e:
        logger.exception("Failed to persist analysis result '%s' to SQLite.", result.id)
        raise HTTPException(
            status_code=500,
            detail=f"Analysis completed but failed to save to database: {str(e)}",
        )

    return result


@router.get("/{analysis_id}", response_model=AnalysisResult)
async def get_analysis(analysis_id: str):
    """Retrieve a stored analysis result including persisted telemetry and explanations."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM analyses WHERE id = ?", (analysis_id,)
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        result = await _reconstruct_result(db, dict(row))
        return result
    finally:
        await db.close()


@router.post("/emergency-simulate", response_model=EmergencySimulationResponse)
async def simulate_emergency(request: EmergencySimulationRequest):
    """
    Simulate an emergency alert for a detected accident event.
    Resolves GPS coordinates from event supporting_data first, falling back to
    the nearest valid GPS point from the stored trip (never hardcoded coordinates).
    This is a SIMULATED action — no real emergency service is contacted.
    """
    if not settings.EMERGENCY_SIMULATION_ENABLED:
        raise HTTPException(
            status_code=400,
            detail="Emergency simulation is disabled in settings.",
        )

    db = await get_db()
    try:
        # Verify the analysis exists
        cursor = await db.execute(
            "SELECT * FROM analyses WHERE id = ?", (request.analysis_id,)
        )
        analysis_row = await cursor.fetchone()
        if not analysis_row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        analysis_dict = dict(analysis_row)
        gps_lat = None
        gps_lon = None
        severity = None
        event_row_index = None
        event_timestamp = None

        if request.event_id:
            cursor = await db.execute(
                "SELECT * FROM events WHERE id = ? AND analysis_id = ?",
                (request.event_id, request.analysis_id),
            )
            event_row = await cursor.fetchone()
            if event_row:
                ev_dict = dict(event_row)
                severity = ev_dict.get("severity")
                event_row_index = ev_dict.get("row_index")
                event_timestamp = ev_dict.get("timestamp")
                supporting = ev_dict.get("supporting_data")
                if supporting:
                    try:
                        data = json.loads(supporting)
                        gps_lat = data.get("gps_lat")
                        gps_lon = data.get("gps_lon")
                    except json.JSONDecodeError:
                        logger.warning("Malformed supporting_data JSON on event '%s'.", request.event_id)

        # Fallback: match against stored GPS points from the same trip
        if (gps_lat is None or gps_lon is None) and analysis_dict.get("gps_points_json"):
            try:
                stored_gps = json.loads(analysis_dict["gps_points_json"])
                if stored_gps:
                    gps_lat, gps_lon = _find_nearest_gps(
                        stored_gps,
                        target_row_index=event_row_index,
                        target_timestamp=event_timestamp,
                    )
            except json.JSONDecodeError:
                logger.warning("Malformed gps_points_json on analysis '%s'.", request.analysis_id)

        sim_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()

        contact_name = request.contact_name or settings.EMERGENCY_CONTACT_NAME or "Not configured"
        contact_phone = request.contact_phone or settings.EMERGENCY_CONTACT_PHONE or "Not configured"

        await db.execute(
            """INSERT INTO emergency_simulations
               (id, analysis_id, created_at, event_id, severity, gps_lat, gps_lon,
                contact_name, contact_phone, status, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'simulated', ?)""",
            (
                sim_id, request.analysis_id, created_at, request.event_id,
                severity, gps_lat, gps_lon, contact_name, contact_phone, request.notes,
            ),
        )
        await db.commit()

        return EmergencySimulationResponse(
            id=sim_id,
            analysis_id=request.analysis_id,
            created_at=created_at,
            severity=severity,
            gps_lat=gps_lat,
            gps_lon=gps_lon,
            contact_name=contact_name,
            contact_phone=contact_phone,
            status="simulated",
            notes=request.notes,
        )
    finally:
        await db.close()


async def store_result(result: AnalysisResult, file_size: Optional[int] = None):
    """Store full analysis result in SQLite including telemetry snapshots and explanations."""
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO analyses
               (id, filename, file_size, row_count, column_count, created_at,
                completed_at, status, safety_score, risk_classification,
                event_count, crash_event_count, verdict, data_quality_summary,
                column_mapping, config_snapshot, analysis_method, model_version,
                is_synthetic, verdict_explanation, available_signals,
                missing_signals, limitations, accident_detection_json,
                time_series_json, gps_points_json, ml_results_json,
                rider_id, vehicle_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.id,
                result.filename,
                file_size,
                result.data_quality.total_rows,
                result.data_quality.total_columns,
                result.created_at,
                result.completed_at,
                result.status,
                result.safety_score,
                result.risk_classification.value if hasattr(result.risk_classification, "value") else result.risk_classification,
                len(result.events),
                len(result.crash_events),
                result.verdict,
                json.dumps(result.data_quality.model_dump()),
                json.dumps(result.column_mapping),
                json.dumps(result.config_snapshot),
                result.analysis_method,
                result.model_version,
                1 if result.is_synthetic else 0,
                result.verdict_explanation,
                json.dumps(result.available_signals),
                json.dumps(result.missing_signals),
                json.dumps(result.limitations),
                json.dumps(result.accident_detection.model_dump()),
                json.dumps([pt.model_dump() for pt in result.time_series]),
                json.dumps([pt.model_dump() for pt in result.gps_points]),
                json.dumps(result.ml_analysis) if result.ml_analysis is not None else None,
                result.rider_id,
                result.vehicle_id,
            ),
        )

        # Store events
        for event in result.events:
            await db.execute(
                """INSERT INTO events
                   (id, analysis_id, timestamp, row_index, category, severity,
                    magnitude, description, detection_method, supporting_data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.id, result.id, event.timestamp, event.row_index,
                    event.category.value, event.severity.value,
                    event.magnitude, event.description, event.detection_method,
                    json.dumps(event.supporting_data),
                ),
            )

        # Store score breakdown
        for item in result.score_breakdown:
            await db.execute(
                """INSERT INTO score_breakdown
                   (id, analysis_id, category, score, weight, weighted_score,
                    available, description)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()), result.id, item.category,
                    item.score, item.weight, item.weighted_score,
                    1 if item.available else 0, item.description,
                ),
            )

        await db.commit()
    finally:
        await db.close()


_store_result = store_result


def _safe_json_loads(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


async def _reconstruct_result(db, row: dict) -> AnalysisResult:
    """Reconstruct a complete AnalysisResult from database rows."""
    analysis_id = row["id"]

    # Get events
    cursor = await db.execute(
        "SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index",
        (analysis_id,),
    )
    event_rows = await cursor.fetchall()
    events = []
    crash_events = []
    for er in event_rows:
        erd = dict(er)
        event = {
            "id": erd["id"],
            "timestamp": erd.get("timestamp"),
            "row_index": erd["row_index"],
            "category": erd["category"],
            "severity": erd["severity"],
            "magnitude": erd.get("magnitude"),
            "description": erd.get("description", ""),
            "detection_method": erd.get("detection_method", "rule_based"),
            "supporting_data": _safe_json_loads(erd.get("supporting_data"), {}),
        }
        events.append(event)
        if erd["category"] == "possible_crash":
            crash_events.append(event)

    # Get score breakdown
    cursor = await db.execute(
        "SELECT * FROM score_breakdown WHERE analysis_id = ?",
        (analysis_id,),
    )
    breakdown_rows = await cursor.fetchall()
    score_breakdown = []
    for br in breakdown_rows:
        brd = dict(br)
        score_breakdown.append({
            "category": brd["category"],
            "score": brd["score"],
            "weight": brd["weight"],
            "weighted_score": brd["weighted_score"],
            "available": bool(brd["available"]),
            "description": brd.get("description", ""),
        })

    # Parse stored JSON fields
    data_quality = _safe_json_loads(row.get("data_quality_summary"), {})
    column_mapping = _safe_json_loads(row.get("column_mapping"), {})
    config_snapshot = _safe_json_loads(row.get("config_snapshot"), {})
    available_signals = _safe_json_loads(row.get("available_signals"), [])
    missing_signals = _safe_json_loads(row.get("missing_signals"), [])
    limitations = _safe_json_loads(row.get("limitations"), [])
    stored_accident = _safe_json_loads(row.get("accident_detection_json"), None)
    raw_time_series = _safe_json_loads(row.get("time_series_json"), [])
    raw_gps_points = _safe_json_loads(row.get("gps_points_json"), [])
    ml_analysis = _safe_json_loads(row.get("ml_results_json"), None)

    # Restore exact accident detection result when persisted; otherwise derive consistently
    if stored_accident and isinstance(stored_accident, dict):
        accident_detection = AccidentDetectionResult(**stored_accident)
    else:
        impact_events = [
            e for e in events
            if e["category"] == "suspected_impact" and e["severity"] in ("high", "critical")
        ]
        fallback_crash_events = crash_events + impact_events
        has_critical = len(crash_events) > 0
        detected = len(fallback_crash_events) > 0
        evidence_parts = []
        if crash_events:
            evidence_parts.append(f"{len(crash_events)} crash-like event(s) exceeding crash threshold.")
        if impact_events:
            evidence_parts.append(f"{len(impact_events)} high-severity suspected impact event(s).")
        accident_detection = AccidentDetectionResult(
            detected=detected,
            events=fallback_crash_events,
            severity="critical" if has_critical else ("high" if detected else None),
            evidence_summary=" ".join(evidence_parts) if evidence_parts else "No crash-like events detected.",
            detection_method="rule_based_multi_signal_v0.1",
            emergency_criteria_met=has_critical,
        )

    time_series = [TimeSeriesPoint(**pt) for pt in raw_time_series] if raw_time_series else []
    gps_points = [GPSPoint(**pt) for pt in raw_gps_points] if raw_gps_points else []

    verdict_explanation = row.get("verdict_explanation") or ""
    if not verdict_explanation:
        verdict_explanation = (
            f"Safety score: {float(row.get('safety_score') or 0):.1f}/100 "
            f"({str(row.get('risk_classification') or 'insufficient_data').replace('_', ' ')}). "
            f"{len(events)} event(s) recorded."
        )

    return AnalysisResult(
        id=row["id"],
        filename=row["filename"],
        created_at=row["created_at"],
        completed_at=row.get("completed_at") or row["created_at"],
        status=row["status"],
        safety_score=row.get("safety_score", 0),
        risk_classification=row.get("risk_classification", "insufficient_data"),
        score_breakdown=score_breakdown,
        events=events,
        crash_events=crash_events,
        accident_detection=accident_detection,
        verdict=row.get("verdict", ""),
        verdict_explanation=verdict_explanation,
        data_quality=data_quality if data_quality else {"total_rows": 0, "total_columns": 0},
        column_mapping=column_mapping,
        units=config_snapshot.get("units", {}),
        available_signals=available_signals,
        missing_signals=missing_signals,
        time_series=time_series,
        gps_points=gps_points,
        analysis_method=row.get("analysis_method", "rule_based"),
        model_version=row.get("model_version"),
        config_snapshot=config_snapshot,
        is_synthetic=bool(row.get("is_synthetic", 0)),
        limitations=limitations,
        ml_analysis=ml_analysis,
        rider_id=row.get("rider_id"),
        vehicle_id=row.get("vehicle_id"),
    )


class ProfileAssociationRequest(BaseModel):
    rider_id: Optional[str] = None
    vehicle_id: Optional[str] = None


@router.put("/{analysis_id}/profiles")
async def associate_profiles_with_analysis(analysis_id: str, payload: ProfileAssociationRequest):
    """
    Safely associate a rider and/or vehicle profile with a historical trip.
    Never overwrites an existing profile association (returns 409 Conflict if already set).
    Rejects invalid profile IDs with HTTP 400.
    """
    if not payload.rider_id and not payload.vehicle_id:
        raise HTTPException(status_code=400, detail="Provide rider_id and/or vehicle_id to associate.")

    db = await get_db()
    try:
        cur = await db.execute("SELECT id, rider_id, vehicle_id FROM analyses WHERE id = ?", (analysis_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        rd = dict(row)

        if payload.rider_id:
            if rd.get("rider_id"):
                raise HTTPException(status_code=409, detail="This trip already has an associated rider profile. Existing association preserved.")
            rcur = await db.execute("SELECT id FROM rider_profiles WHERE id = ?", (payload.rider_id,))
            if not await rcur.fetchone():
                raise HTTPException(status_code=400, detail=f"Invalid rider_id: '{payload.rider_id}'.")

        if payload.vehicle_id:
            if rd.get("vehicle_id"):
                raise HTTPException(status_code=409, detail="This trip already has an associated vehicle profile. Existing association preserved.")
            vcur = await db.execute("SELECT id FROM vehicle_profiles WHERE id = ?", (payload.vehicle_id,))
            if not await vcur.fetchone():
                raise HTTPException(status_code=400, detail=f"Invalid vehicle_id: '{payload.vehicle_id}'.")

        new_rider = payload.rider_id or rd.get("rider_id")
        new_vehicle = payload.vehicle_id or rd.get("vehicle_id")
        await db.execute(
            "UPDATE analyses SET rider_id = ?, vehicle_id = ? WHERE id = ?",
            (new_rider, new_vehicle, analysis_id),
        )
        await db.commit()
        return {"id": analysis_id, "rider_id": new_rider, "vehicle_id": new_vehicle}
    finally:
        await db.close()
