"""
RIDERGUARD Predictive Safety API (Phase 8)
Endpoints:
  - GET  /api/predictive/overview
  - GET  /api/predictive/risk-predictions
  - POST /api/predictive/risk-predictions/run
  - GET  /api/predictive/early-warnings
  - POST /api/predictive/early-warnings/scan
  - GET  /api/predictive/baseline
  - GET  /api/predictive/trends
  - GET  /api/predictive/crash-patterns/{analysis_id}
  - GET  /api/predictive/model-evaluation
"""
import json
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional

from fastapi import APIRouter, HTTPException, Query
import numpy as np

from app.core.database import get_db
from app.predictive.risk_predictor import predict_rider_risk
from app.predictive.early_warning import generate_early_warnings
from app.predictive.rider_baseline import compute_rider_baseline
from app.predictive.risk_trends import compute_risk_trends
from app.predictive.crash_patterns import analyze_crash_patterns
from app.predictive.explainability import build_explainability_summary
from app.predictive.model_evaluation import get_model_evaluation_report

router = APIRouter()


def _safe_json(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


async def _load_context(db):
    cur = await db.execute("SELECT * FROM analyses ORDER BY created_at DESC")
    analyses = [dict(r) for r in await cur.fetchall()]
    ev_cur = await db.execute("SELECT * FROM events ORDER BY row_index")
    events_by_a: Dict[str, List[Dict[str, Any]]] = {}
    for er in await ev_cur.fetchall():
        ed = dict(er)
        ed["supporting_data"] = _safe_json(ed.get("supporting_data"), {})
        events_by_a.setdefault(ed["analysis_id"], []).append(ed)
    ml_by_a = {a["id"]: _safe_json(a.get("ml_results_json"), None) for a in analyses}
    return analyses, events_by_a, ml_by_a


async def _sync_predictions_and_warnings(db):
    analyses, events_by_a, ml_by_a = await _load_context(db)
    now = datetime.now(timezone.utc).isoformat()
    scores = [float(a["safety_score"]) for a in analyses if a.get("safety_score") is not None]
    hist_avg = float(np.mean(scores)) if scores else None

    # Clear & rebuild only derived prediction rows keyed by analysis_id to avoid duplicates
    preds_out = []
    for a in analyses:
        aid = a["id"]
        pred = predict_rider_risk(a, events_by_a.get(aid, []), ml_by_a.get(aid), historical_analyses=analyses)
        if not pred.get("insufficient_data"):
            existing = await db.execute("SELECT id FROM rider_risk_predictions WHERE analysis_id = ?", (aid,))
            erow = await existing.fetchone()
            if erow:
                await db.execute(
                    """UPDATE rider_risk_predictions
                       SET risk_score = ?, risk_level = ?, trend = ?, uncertainty = ?,
                           contributing_factors_json = ?, explanation = ?, created_at = ?
                       WHERE id = ?""",
                    (
                        pred["risk_score"], pred["risk_level"], pred["trend"], pred["uncertainty"],
                        json.dumps(pred["contributing_factors"]), pred["explanation"], a["created_at"], erow[0],
                    ),
                )
            else:
                await db.execute(
                    """INSERT INTO rider_risk_predictions
                       (id, analysis_id, rider_id, risk_score, risk_level, trend, uncertainty,
                        contributing_factors_json, explanation, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(uuid.uuid4()), aid, a.get("rider_id"),
                        pred["risk_score"], pred["risk_level"], pred["trend"], pred["uncertainty"],
                        json.dumps(pred["contributing_factors"]), pred["explanation"], a["created_at"],
                    ),
                )
            preds_out.append({**pred, "created_at": a["created_at"]})

        # Early warnings with fingerprint deduplication
        warns = generate_early_warnings(a, events_by_a.get(aid, []), ml_by_a.get(aid), historical_avg_score=hist_avg)
        for w in warns:
            await db.execute(
                """INSERT INTO early_warnings
                   (id, analysis_id, fingerprint, severity, category, title, message, evidence, timestamp, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(fingerprint) DO UPDATE SET
                     severity = excluded.severity,
                     message = excluded.message,
                     evidence = excluded.evidence""",
                (
                    str(uuid.uuid4()), w["analysis_id"], w["fingerprint"],
                    w["severity"], w["category"], w["title"], w["message"],
                    w["evidence"], w.get("timestamp"), now,
                ),
            )

    await db.commit()
    return analyses, events_by_a, ml_by_a, preds_out


@router.get("/overview")
async def get_predictive_overview():
    db = await get_db()
    try:
        analyses, events_by_a, ml_by_a, preds = await _sync_predictions_and_warnings(db)
        latest_pred = preds[0] if preds else None
        trends = compute_risk_trends(preds)
        baseline = compute_rider_baseline(analyses, events_by_a)
        wcur = await db.execute("SELECT * FROM early_warnings ORDER BY created_at DESC LIMIT 10")
        warnings = [dict(r) for r in await wcur.fetchall()]
        explain = build_explainability_summary(latest_pred, ml_by_a.get(latest_pred["analysis_id"])) if latest_pred else None
        return {
            "latest_prediction": latest_pred,
            "explainability": explain,
            "trends": trends,
            "baseline": baseline,
            "recent_warnings": warnings,
            "model_evaluation": get_model_evaluation_report(),
        }
    finally:
        await db.close()


@router.get("/risk-predictions")
async def list_risk_predictions():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM rider_risk_predictions ORDER BY created_at DESC LIMIT 50")
        rows = [dict(r) for r in await cur.fetchall()]
        for r in rows:
            r["contributing_factors"] = _safe_json(r.pop("contributing_factors_json", "[]"), [])
        return {"predictions": rows, "total": len(rows)}
    finally:
        await db.close()


@router.post("/risk-predictions/run")
async def run_risk_predictions():
    db = await get_db()
    try:
        _, _, _, preds = await _sync_predictions_and_warnings(db)
        return {"predictions": preds, "total": len(preds)}
    finally:
        await db.close()


@router.get("/early-warnings")
async def list_early_warnings():
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM early_warnings ORDER BY created_at DESC LIMIT 50")
        return {"warnings": [dict(r) for r in await cur.fetchall()]}
    finally:
        await db.close()


@router.post("/early-warnings/scan")
async def scan_early_warnings():
    db = await get_db()
    try:
        await _sync_predictions_and_warnings(db)
        cur = await db.execute("SELECT * FROM early_warnings ORDER BY created_at DESC LIMIT 50")
        return {"warnings": [dict(r) for r in await cur.fetchall()]}
    finally:
        await db.close()


@router.get("/baseline")
async def get_baseline(rider_id: Optional[str] = Query(None)):
    db = await get_db()
    try:
        analyses, events_by_a, _ = await _load_context(db)
        result = compute_rider_baseline(analyses, events_by_a, rider_id=rider_id)
        if result["sufficient_data"] and rider_id:
            now = datetime.now(timezone.utc).isoformat()
            await db.execute(
                """INSERT INTO rider_behavior_baselines (id, rider_id, trip_count, metrics_json, updated_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(rider_id) DO UPDATE SET
                     trip_count = excluded.trip_count,
                     metrics_json = excluded.metrics_json,
                     updated_at = excluded.updated_at""",
                (str(uuid.uuid4()), rider_id, result["trip_count"], json.dumps(result["baseline"]), now),
            )
            await db.commit()
        return result
    finally:
        await db.close()


@router.get("/trends")
async def get_trends():
    db = await get_db()
    try:
        cur = await db.execute("SELECT analysis_id, risk_score, risk_level, created_at FROM rider_risk_predictions ORDER BY created_at ASC")
        preds = [dict(r) for r in await cur.fetchall()]
        return compute_risk_trends(preds)
    finally:
        await db.close()


@router.get("/crash-patterns/{analysis_id}")
async def get_crash_patterns(analysis_id: str):
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,))
        row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        rd = dict(row)
        ev_cur = await db.execute("SELECT * FROM events WHERE analysis_id = ? ORDER BY row_index", (analysis_id,))
        events = [dict(r) for r in await ev_cur.fetchall()]
        missing = _safe_json(rd.get("missing_signals"), [])
        ml = _safe_json(rd.get("ml_results_json"), None)
        return analyze_crash_patterns(rd, events, missing, ml)
    finally:
        await db.close()


@router.get("/model-evaluation")
async def get_model_eval():
    report = get_model_evaluation_report()
    if report.get("available"):
        db = await get_db()
        try:
            await db.execute(
                """INSERT INTO predictive_model_evaluations (id, model_version, dataset_type, metrics_json, evaluated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), report["model_version"], report["dataset_type"], json.dumps(report), report["evaluated_at"]),
            )
            await db.commit()
        finally:
            await db.close()
    return report
