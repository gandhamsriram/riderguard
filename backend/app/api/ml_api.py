"""
RIDERGUARD ML API (Phase 3)
Exposes model status, metadata, evaluation metrics, historical ML results,
and on-demand ML prediction for stored trips.
"""
import asyncio
import json
import logging
from typing import Optional
from fastapi import APIRouter, HTTPException
import pandas as pd

from app.core.database import get_db
from app.ml.model_manager import model_manager
from app.ml.inference import run_ml_analysis
from app.schemas.models import DetectedEvent, AccidentDetectionResult, EventCategory, EventSeverity

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/status")
async def get_ml_status():
    """Return current ML model status, versions, and active inference mode."""
    return model_manager.get_status()


@router.get("/metadata")
async def get_ml_metadata():
    """Return full model metadata including dataset type and feature schema."""
    return model_manager.get_metadata()


@router.get("/metrics")
async def get_ml_metrics():
    """Return held-out evaluation metrics, confusion matrix, and feature importances."""
    return model_manager.get_metrics()


@router.get("/analysis/{analysis_id}")
async def get_analysis_ml(analysis_id: str):
    """Retrieve stored ML predictions, anomaly results, hybrid assessment, and behavior report."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, filename, analysis_method, model_version, ml_results_json FROM analyses WHERE id = ?",
            (analysis_id,),
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")

        rd = dict(row)
        ml_raw = rd.get("ml_results_json")
        if not ml_raw:
            return {
                "analysis_id": rd["id"],
                "filename": rd["filename"],
                "available": False,
                "analysis_method": rd.get("analysis_method", "rule_based"),
                "model_version": rd.get("model_version"),
                "message": "No ML analysis stored for this historical record.",
            }

        return {
            "analysis_id": rd["id"],
            "filename": rd["filename"],
            "available": True,
            "analysis_method": rd.get("analysis_method", "rule_based"),
            "model_version": rd.get("model_version"),
            "ml_analysis": json.loads(ml_raw),
        }
    finally:
        await db.close()


@router.post("/predict/{analysis_id}")
async def run_ml_for_existing_trip(analysis_id: str):
    """Re-run Phase 3 ML analysis on a stored trip that has persisted time-series telemetry."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,))
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        rd = dict(row)

        ts_raw = rd.get("time_series_json")
        if not ts_raw:
            raise HTTPException(
                status_code=400,
                detail="This legacy record has no stored time-series telemetry for ML prediction.",
            )
        ts_points = json.loads(ts_raw)
        if not ts_points:
            raise HTTPException(status_code=400, detail="Stored time-series is empty.")

        # Rebuild enriched DataFrame from persisted time series
        records = []
        for pt in ts_points:
            rec = {"row_index": pt.get("row_index", 0), "timestamp": pt.get("timestamp")}
            rec.update(pt.get("values") or {})
            records.append(rec)
        df = pd.DataFrame(records)
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", format="mixed")

        # Reconstruct events
        ev_cur = await db.execute("SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index", (analysis_id,))
        events = []
        for er in await ev_cur.fetchall():
            ed = dict(er)
            events.append(DetectedEvent(
                id=ed["id"],
                timestamp=ed.get("timestamp"),
                row_index=ed["row_index"],
                category=EventCategory(ed["category"]),
                severity=EventSeverity(ed["severity"]),
                magnitude=ed.get("magnitude"),
                description=ed.get("description") or "",
                detection_method=ed.get("detection_method") or "rule_based",
                supporting_data=json.loads(ed.get("supporting_data") or "{}"),
            ))

        acc_raw = rd.get("accident_detection_json")
        acc_result = (
            AccidentDetectionResult(**json.loads(acc_raw))
            if acc_raw
            else AccidentDetectionResult(detected=any(e.category == EventCategory.POSSIBLE_CRASH for e in events))
        )

        # Lightweight ScoreBreakdown-compatible objects
        bd_cur = await db.execute("SELECT category, score, weight, available FROM score_breakdown WHERE analysis_id = ?", (analysis_id,))
        class _BD:
            def __init__(self, d):
                self.category = d["category"]
                self.score = d["score"]
                self.weight = d["weight"]
                self.available = bool(d["available"])
        breakdown = [_BD(dict(r)) for r in await bd_cur.fetchall()]

        ml_result = await asyncio.to_thread(
            run_ml_analysis,
            df,
            events,
            acc_result,
            float(rd.get("safety_score") or 0),
            str(rd.get("risk_classification") or "insufficient_data"),
            breakdown,
        )

        ms = ml_result.get("model_status", {})
        await db.execute(
            "UPDATE analyses SET ml_results_json = ?, analysis_method = ?, model_version = ? WHERE id = ?",
            (
                json.dumps(ml_result),
                ms.get("active_method", "rule_based"),
                ms.get("model_version"),
                analysis_id,
            ),
        )
        await db.commit()
        return {
            "analysis_id": analysis_id,
            "available": True,
            "analysis_method": ms.get("active_method", "rule_based"),
            "model_version": ms.get("model_version"),
            "ml_analysis": ml_result,
        }
    finally:
        await db.close()
