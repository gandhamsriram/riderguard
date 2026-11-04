"""
RIDERGUARD Analysis API
Runs the analysis pipeline and returns results.
"""
import uuid
import json
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException

from app.schemas.models import (
    AnalysisRequest,
    AnalysisResult,
    EmergencySimulationRequest,
    EmergencySimulationResponse,
)
from app.services.file_ingestion import parse_file
from app.analytics.pipeline import run_analysis
from app.api.upload import get_upload_store
from app.core.database import get_db
from app.core.config import settings

router = APIRouter()


@router.post("/run", response_model=AnalysisResult)
async def run_analysis_endpoint(request: AnalysisRequest):
    """
    Run the complete analysis pipeline on an uploaded dataset.
    Stores the result in the database for history and report generation.
    """
    upload_store = get_upload_store()
    upload_info = upload_store.get(request.upload_id)
    if not upload_info:
        raise HTTPException(
            status_code=404,
            detail="Upload not found. Please re-upload the file.",
        )

    # Parse the file
    try:
        df, _, _ = parse_file(
            upload_info["filepath"],
            request.selected_worksheet or upload_info.get("selected_worksheet"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read file: {str(e)}")

    # Validate mapping has at least some sensor columns
    if not request.column_mapping:
        raise HTTPException(
            status_code=400,
            detail="Column mapping is required. Map at least accelerometer or speed columns.",
        )

    # Check if this is synthetic demo data
    is_synthetic = "synthetic" in upload_info.get("filename", "").lower() or \
                   "demo" in upload_info.get("filename", "").lower()

    # Run the analysis
    analysis_id = str(uuid.uuid4())
    try:
        result = run_analysis(
            df=df,
            column_mapping=request.column_mapping,
            units=request.units,
            filename=upload_info["filename"],
            analysis_id=analysis_id,
            is_synthetic=is_synthetic,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Analysis failed: {str(e)}. The uploaded file configuration has been preserved.",
        )

    # Store in database
    try:
        await _store_result(result)
    except Exception as e:
        # Analysis succeeded but storage failed — return result anyway
        pass

    return result


@router.get("/{analysis_id}", response_model=AnalysisResult)
async def get_analysis(analysis_id: str):
    """Retrieve a stored analysis result."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM analyses WHERE id = ?", (analysis_id,)
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        # Reconstruct result from stored data
        result = await _reconstruct_result(db, dict(row))
        return result
    finally:
        await db.close()


@router.post("/emergency-simulate", response_model=EmergencySimulationResponse)
async def simulate_emergency(request: EmergencySimulationRequest):
    """
    Simulate an emergency alert for a detected accident event.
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

        # Get GPS from events if available
        gps_lat = None
        gps_lon = None
        severity = None

        if request.event_id:
            cursor = await db.execute(
                "SELECT * FROM events WHERE id = ? AND analysis_id = ?",
                (request.event_id, request.analysis_id)
            )
            event_row = await cursor.fetchone()
            if event_row:
                severity = dict(event_row).get("severity")
                # Try to get GPS from supporting data
                supporting = dict(event_row).get("supporting_data")
                if supporting:
                    try:
                        data = json.loads(supporting)
                        gps_lat = data.get("gps_lat")
                        gps_lon = data.get("gps_lon")
                    except json.JSONDecodeError:
                        pass

        sim_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()

        contact_name = request.contact_name or settings.EMERGENCY_CONTACT_NAME or "Not configured"
        contact_phone = request.contact_phone or settings.EMERGENCY_CONTACT_PHONE or "Not configured"

        await db.execute(
            """INSERT INTO emergency_simulations
               (id, analysis_id, created_at, event_id, severity, gps_lat, gps_lon,
                contact_name, contact_phone, status, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'simulated', ?)""",
            (sim_id, request.analysis_id, created_at, request.event_id,
             severity, gps_lat, gps_lon, contact_name, contact_phone, request.notes),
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


async def store_result(result: AnalysisResult):
    """Store analysis result in the database."""
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO analyses
               (id, filename, file_size, row_count, column_count, created_at,
                completed_at, status, safety_score, risk_classification,
                event_count, crash_event_count, verdict, data_quality_summary,
                column_mapping, config_snapshot, analysis_method, model_version,
                is_synthetic)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.id, result.filename, None,
                result.data_quality.total_rows,
                result.data_quality.total_columns,
                result.created_at, result.completed_at, result.status,
                result.safety_score, result.risk_classification,
                len(result.events), len(result.crash_events),
                result.verdict,
                json.dumps(result.data_quality.model_dump()),
                json.dumps(result.column_mapping),
                json.dumps(result.config_snapshot),
                result.analysis_method, result.model_version,
                1 if result.is_synthetic else 0,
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


async def _reconstruct_result(db, row: dict) -> AnalysisResult:
    """Reconstruct an AnalysisResult from database rows."""
    analysis_id = row["id"]

    # Get events
    cursor = await db.execute(
        "SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index",
        (analysis_id,)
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
            "supporting_data": json.loads(erd.get("supporting_data", "{}") or "{}"),
        }
        events.append(event)
        if erd["category"] == "possible_crash":
            crash_events.append(event)

    # Get score breakdown
    cursor = await db.execute(
        "SELECT * FROM score_breakdown WHERE analysis_id = ?",
        (analysis_id,)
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
    data_quality = json.loads(row.get("data_quality_summary") or "{}")
    column_mapping = json.loads(row.get("column_mapping") or "{}")
    config_snapshot = json.loads(row.get("config_snapshot") or "{}")

    # Determine accident detection from events
    has_crash = len(crash_events) > 0
    accident_detection = {
        "detected": has_crash,
        "events": crash_events,
        "severity": "critical" if has_crash else None,
        "evidence_summary": f"{len(crash_events)} crash-like event(s) detected." if has_crash else "No crash-like events.",
        "detection_method": "rule_based_multi_signal_v0.1",
        "emergency_criteria_met": has_crash,
    }

    return AnalysisResult(
        id=row["id"],
        filename=row["filename"],
        created_at=row["created_at"],
        completed_at=row.get("completed_at", row["created_at"]),
        status=row["status"],
        safety_score=row.get("safety_score", 0),
        risk_classification=row.get("risk_classification", "insufficient_data"),
        score_breakdown=score_breakdown,
        events=events,
        crash_events=crash_events,
        accident_detection=accident_detection,
        verdict=row.get("verdict", ""),
        verdict_explanation="",
        data_quality=data_quality if data_quality else {"total_rows": 0, "total_columns": 0},
        column_mapping=column_mapping,
        units=config_snapshot.get("units", {}),
        available_signals=[],
        missing_signals=[],
        time_series=[],
        gps_points=[],
        analysis_method=row.get("analysis_method", "rule_based"),
        model_version=row.get("model_version"),
        config_snapshot=config_snapshot,
        is_synthetic=bool(row.get("is_synthetic", 0)),
        limitations=[],
    )
