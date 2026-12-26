"""
RIDERGUARD History API
List, view, and manage analysis history.
"""
import json
from fastapi import APIRouter, HTTPException
from app.schemas.models import HistoryResponse, AnalysisSummary
from app.core.database import get_db

router = APIRouter()


@router.get("/", response_model=HistoryResponse)
async def list_analyses():
    """List all completed analyses, most recent first."""
    db = await get_db()
    try:
        cursor = await db.execute(
            """SELECT id, filename, created_at, safety_score, risk_classification,
                      event_count, crash_event_count, verdict, status, is_synthetic,
                      analysis_method, rider_id, vehicle_id
               FROM analyses
               ORDER BY created_at DESC"""
        )
        rows = await cursor.fetchall()

        analyses = []
        for row in rows:
            rd = dict(row)
            analyses.append(AnalysisSummary(
                id=rd["id"],
                filename=rd["filename"],
                created_at=rd["created_at"],
                safety_score=rd.get("safety_score"),
                risk_classification=rd.get("risk_classification"),
                event_count=rd.get("event_count", 0),
                crash_event_count=rd.get("crash_event_count", 0),
                verdict=rd.get("verdict"),
                status=rd["status"],
                is_synthetic=bool(rd.get("is_synthetic", 0)),
                analysis_method=rd.get("analysis_method", "rule_based"),
                rider_id=rd.get("rider_id"),
                vehicle_id=rd.get("vehicle_id"),
            ))

        return HistoryResponse(analyses=analyses, total=len(analyses))
    finally:
        await db.close()


@router.delete("/{analysis_id}")
async def delete_analysis(analysis_id: str):
    """Delete an analysis and its associated data."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id FROM analyses WHERE id = ?", (analysis_id,)
        )
        if not await cursor.fetchone():
            raise HTTPException(status_code=404, detail="Analysis not found.")

        await db.execute("DELETE FROM events WHERE analysis_id = ?", (analysis_id,))
        await db.execute("DELETE FROM score_breakdown WHERE analysis_id = ?", (analysis_id,))
        await db.execute("DELETE FROM emergency_simulations WHERE analysis_id = ?", (analysis_id,))
        await db.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
        await db.commit()

        return {"status": "deleted", "id": analysis_id}
    finally:
        await db.close()
