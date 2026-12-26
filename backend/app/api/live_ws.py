"""
RIDERGUARD Live WebSocket & Mobile Sensor Ingestion API (Phase 4)
Endpoints:
  - WS   /api/ws/live       : Bidirectional live telemetry stream & simulator control
  - GET  /api/live/scenarios: Available simulation scenarios
  - GET  /api/live/status   : Active WebSocket client count & ML readiness
  - GET  /api/live/sessions : Persisted live monitoring sessions
  - POST /api/live/ingest   : Validated REST ingestion endpoint for future mobile clients
"""
import asyncio
import json
import logging
from typing import Dict, Any, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Header, HTTPException
from pydantic import ValidationError

from app.core.database import get_db
from app.core.security import verify_optional_jwt
from app.ml.model_manager import model_manager
from app.realtime.simulator import LiveTelemetrySimulator, SCENARIOS, VALID_SCENARIO_IDS
from app.realtime.session_engine import LiveSessionEngine, TelemetryPacket

logger = logging.getLogger(__name__)

ws_router = APIRouter()
rest_router = APIRouter()

# Tracks active isolated client sessions (no cross-client data sharing)
_active_sessions: Dict[str, LiveSessionEngine] = {}


@rest_router.get("/scenarios")
async def list_scenarios():
    """List supported live simulation scenarios."""
    return {"scenarios": SCENARIOS}


@rest_router.get("/status")
async def get_live_status():
    """Return active live WebSocket sessions and ML inference readiness."""
    return {
        "active_connections": len(_active_sessions),
        "session_ids": list(_active_sessions.keys()),
        "ml_status": model_manager.get_status(),
    }


@rest_router.get("/sessions")
async def list_live_sessions():
    """List persisted live monitoring sessions."""
    db = await get_db()
    try:
        cursor = await db.execute(
            """SELECT session_id, analysis_id, started_at, ended_at, scenario,
                      source, is_simulated, packet_count, event_count,
                      anomaly_count, final_safety_score, hybrid_assessment, status
               FROM live_sessions
               ORDER BY started_at DESC
               LIMIT 50"""
        )
        rows = [dict(r) for r in await cursor.fetchall()]
        return {"sessions": rows, "total": len(rows)}
    finally:
        await db.close()


@rest_router.post("/ingest")
async def ingest_mobile_packet(
    packet: TelemetryPacket,
    authorization: Optional[str] = Header(None),
):
    """
    Documented REST ingestion endpoint for future Android/IoT hardware clients.
    NOTE: Smartphone hardware integration is not bundled; this endpoint validates
    and evaluates a single packet statelessly when called by an external device.
    """
    verify_optional_jwt(authorization)
    engine = LiveSessionEngine(
        session_id=packet.device_id or "mobile-ingest",
        scenario="device_stream",
        source="device",
        is_simulated=packet.is_simulated,
    )
    update = await engine.process_packet(packet.model_dump())
    return {
        "accepted": True,
        "device_id": packet.device_id,
        "packet_count": update["packet_count"],
        "alerts": update["alerts"],
        "safety_score": update["safety_score"],
        "ml": update["ml"],
    }


@ws_router.websocket("/live")
async def websocket_live(websocket: WebSocket):
    """
    Persistent per-client WebSocket endpoint.
    Supports:
      - Built-in simulator commands: {"action": "start"|"pause"|"resume"|"stop"|"scenario"|"speed", ...}
      - Direct sensor packet ingestion: {"action": "packet", "data": {...}} or raw packet dict
    Each connection owns its own isolated LiveSessionEngine & simulator instance.
    """
    await websocket.accept()
    engine = LiveSessionEngine(scenario="safe_commuting", source="simulator", is_simulated=True)
    simulator = LiveTelemetrySimulator(scenario="safe_commuting", seed=42, hz=10.0)
    _active_sessions[engine.session_id] = engine

    sim_running = False
    sim_paused = False
    sim_speed = 1.0
    sim_task: Optional[asyncio.Task] = None

    async def safe_send(payload: Dict[str, Any]):
        try:
            await websocket.send_json(payload)
        except Exception:
            pass

    async def simulator_loop():
        nonlocal sim_running, sim_paused
        try:
            while sim_running:
                if sim_paused:
                    await asyncio.sleep(0.1)
                    continue
                pkt = simulator.next_packet()
                update = await engine.process_packet(pkt)
                await safe_send(update)
                interval = max(0.025, 0.1 / max(0.5, sim_speed))
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Simulator loop error in session %s", engine.session_id)

    await safe_send({
        "type": "connected",
        "session_id": engine.session_id,
        "ml_status": model_manager.get_status(),
        "scenarios": SCENARIOS,
        "note": "Simulated telemetry is explicitly tagged is_simulated=true and gps_source='simulated'.",
    })

    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                msg = json.loads(raw_text)
                if not isinstance(msg, dict):
                    raise ValueError("Payload must be a JSON object.")
            except Exception as e:
                await safe_send({"type": "error", "detail": f"Malformed JSON packet: {e}"})
                continue

            action = msg.get("action")

            if action == "start":
                scenario = msg.get("scenario", simulator.scenario)
                if scenario not in VALID_SCENARIO_IDS:
                    await safe_send({"type": "error", "detail": f"Unknown scenario: {scenario}"})
                    continue
                sim_speed = float(max(0.5, min(5.0, msg.get("speed", sim_speed))))
                # Fresh engine for new simulation run
                engine = LiveSessionEngine(scenario=scenario, source="simulator", is_simulated=True)
                _active_sessions[engine.session_id] = engine
                simulator = LiveTelemetrySimulator(scenario=scenario, seed=42, hz=10.0)
                if sim_task and not sim_task.done():
                    sim_task.cancel()
                sim_running = True
                sim_paused = False
                sim_task = asyncio.create_task(simulator_loop())
                await safe_send({"type": "state", "state": "running", "scenario": scenario, "speed": sim_speed, "session_id": engine.session_id})

            elif action == "pause":
                sim_paused = True
                await safe_send({"type": "state", "state": "paused", "session_id": engine.session_id})

            elif action == "resume":
                sim_paused = False
                await safe_send({"type": "state", "state": "running", "session_id": engine.session_id})

            elif action == "scenario":
                scenario = msg.get("scenario")
                if scenario in VALID_SCENARIO_IDS:
                    simulator.set_scenario(scenario)
                    engine.scenario = scenario
                    await safe_send({"type": "state", "state": "paused" if sim_paused else ("running" if sim_running else "idle"), "scenario": scenario})
                else:
                    await safe_send({"type": "error", "detail": f"Invalid scenario: {scenario}"})

            elif action == "speed":
                try:
                    sim_speed = float(max(0.5, min(5.0, msg.get("speed", 1.0))))
                    await safe_send({"type": "state", "speed": sim_speed})
                except (ValueError, TypeError):
                    await safe_send({"type": "error", "detail": "Speed must be a number between 0.5 and 5.0."})

            elif action == "stop":
                sim_running = False
                sim_paused = False
                if sim_task and not sim_task.done():
                    sim_task.cancel()
                saved = None
                if msg.get("save", True):
                    try:
                        saved = await engine.persist_session()
                    except Exception:
                        logger.exception("Failed to persist live session %s", engine.session_id)
                await safe_send({"type": "stopped", "session_id": engine.session_id, "saved_session": saved})

            elif action == "packet" or ("accel_x" in msg and "accel_y" in msg and "accel_z" in msg):
                payload = msg.get("data", msg) if action == "packet" else msg
                try:
                    update = await engine.process_packet(payload)
                    await safe_send(update)
                except ValidationError as ve:
                    await safe_send({"type": "error", "detail": "Invalid telemetry packet", "errors": ve.errors()[:4]})

            elif action == "ping":
                await safe_send({"type": "pong", "session_id": engine.session_id})

            else:
                await safe_send({"type": "error", "detail": f"Unsupported action: {action}"})

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected: %s", engine.session_id)
    finally:
        sim_running = False
        if sim_task and not sim_task.done():
            sim_task.cancel()
        _active_sessions.pop(engine.session_id, None)
