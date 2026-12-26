"""
RIDERGUARD Live Session Engine (Phase 4)
Per-client isolated telemetry buffer, real-time rule + ML inference,
alert cooldown deduplication, live safety score tracking, and SQLite persistence
so completed live sessions appear in Trip History, Compare, and PDF Export.
"""
import asyncio
import json
import logging
import math
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Deque

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, ValidationError

from app.core.config import settings
from app.core.database import get_db
from app.ml.feature_extractor import extract_window_features, ML_FEATURE_NAMES
from app.ml.model_manager import model_manager
from app.ml.inference import BEHAVIOR_DISPLAY, AGGRESSIVE_CLASSES
from app.analytics.pipeline import run_analysis
from app.api.analysis import store_result

logger = logging.getLogger(__name__)


class TelemetryPacket(BaseModel):
    """Validated incoming sensor packet (from simulator or future mobile client)."""
    packet_id: Optional[str] = Field(None, max_length=100)
    session_id: Optional[str] = Field(None, max_length=100)
    rider_id: Optional[str] = Field(None, max_length=100)
    vehicle_id: Optional[str] = Field(None, max_length=100)
    timestamp: Optional[str] = None
    accel_x: float = Field(..., ge=-50.0, le=50.0)
    accel_y: float = Field(..., ge=-50.0, le=50.0)
    accel_z: float = Field(..., ge=-50.0, le=50.0)
    gyro_x: Optional[float] = Field(0.0, ge=-2000.0, le=2000.0)
    gyro_y: Optional[float] = Field(0.0, ge=-2000.0, le=2000.0)
    gyro_z: Optional[float] = Field(0.0, ge=-2000.0, le=2000.0)
    speed: Optional[float] = Field(None, ge=0.0, le=350.0)
    gps_lat: Optional[float] = Field(None, ge=-90.0, le=90.0)
    gps_lon: Optional[float] = Field(None, ge=-180.0, le=180.0)
    gps_accuracy_m: Optional[float] = Field(None, ge=0.0, le=5000.0)
    gps_source: str = "device"
    is_simulated: bool = False
    device_id: Optional[str] = None
    sensor_availability: Optional[Dict[str, bool]] = None


class LiveSessionEngine:
    """Isolated per-connection real-time processing engine with bounded rolling buffer."""

    def __init__(
        self,
        session_id: Optional[str] = None,
        scenario: str = "safe_commuting",
        source: str = "simulator",
        is_simulated: bool = True,
        buffer_maxlen: int = settings.LIVE_BUFFER_MAX_SAMPLES,
        alert_cooldown_s: float = settings.LIVE_ALERT_COOLDOWN_SECONDS,
    ):
        self.session_id = session_id or str(uuid.uuid4())
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.scenario = scenario
        self.source = source
        self.is_simulated = is_simulated
        self.buffer: Deque[Dict[str, Any]] = deque(maxlen=buffer_maxlen)
        self.score_history: Deque[Dict[str, Any]] = deque(maxlen=200)
        self.events: List[Dict[str, Any]] = []
        self.alert_cooldown_s = alert_cooldown_s
        self._last_alert_time: Dict[str, float] = {}
        self.packet_count = 0
        self.anomaly_count = 0
        self.safety_score = 100.0
        self.behavior_counts: Dict[str, int] = {}
        self.last_inference: Dict[str, Any] = {
            "predicted_class": "normal_riding",
            "predicted_label": "Normal Riding",
            "ml_confidence": None,
            "is_anomaly": False,
            "anomaly_score": None,
            "hybrid_assessment": "normal_riding",
            "hybrid_label": "Normal Riding",
            "emergency_recommended": False,
            "explanation": "Collecting initial sensor window...",
        }
        self._inference_interval = 5  # Run ML every 5 packets (~2 Hz at 10 Hz stream)
        self._window_size = 20  # 2 s window at 10 Hz
        self._recent_deductions: Deque[Dict[str, Any]] = deque(maxlen=10)
        self._post_impact_low_speed_count = 0
        self._had_crash_spike = False
        # Phase 7: Duplicate packet prevention & device metadata
        self._seen_packet_ids: Deque[str] = deque(maxlen=1000)
        self._seen_packet_set: set = set()
        self.device_id: Optional[str] = None
        self.rider_id: Optional[str] = None
        self.vehicle_id: Optional[str] = None
        self.last_seen: Optional[str] = None
        self.sensor_availability: Dict[str, bool] = {}

    def _should_emit_alert(self, category: str) -> bool:
        now = time.monotonic()
        last = self._last_alert_time.get(category, 0.0)
        if now - last < self.alert_cooldown_s:
            return False
        self._last_alert_time[category] = now
        return True

    def _deduct_score(self, amount: float, reason: str) -> None:
        self.safety_score = max(0.0, round(self.safety_score - amount, 1))
        self._recent_deductions.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "amount": amount,
            "reason": reason,
        })

    def _run_window_inference_sync(self, window_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        """CPU-bound window feature extraction + RF + IF inference (called via to_thread)."""
        wdf = pd.DataFrame(window_rows)
        if "timestamp" in wdf.columns:
            wdf["timestamp"] = pd.to_datetime(wdf["timestamp"], errors="coerce", format="mixed")

        feats = extract_window_features(wdf, sampling_hz=10.0)
        feat_df = pd.DataFrame([feats], columns=ML_FEATURE_NAMES).replace([np.inf, -np.inf], np.nan).fillna(0.0)

        rf_model, if_model, meta = model_manager.get_models()
        pred_cls = "normal_riding"
        conf = None
        if rf_model is not None:
            try:
                pred_cls = str(rf_model.predict(feat_df)[0])
                proba = rf_model.predict_proba(feat_df)[0]
                conf = round(float(np.max(proba)), 4)
            except Exception:
                logger.exception("Live RF inference failed; falling back to rule-based.")

        is_anom = False
        anom_score = None
        if if_model is not None:
            try:
                pred_if = int(if_model.predict(feat_df)[0])
                raw_s = float(if_model.decision_function(feat_df)[0])
                is_anom = pred_if == -1
                anom_score = round(float(np.clip(0.5 - raw_s * 2.5, 0.0, 1.0)), 4)
            except Exception:
                logger.exception("Live IF inference failed.")

        return {
            "predicted_class": pred_cls,
            "predicted_label": BEHAVIOR_DISPLAY.get(pred_cls, pred_cls),
            "ml_confidence": conf,
            "is_anomaly": is_anom,
            "anomaly_score": anom_score,
            "model_version": (meta or {}).get("model_version"),
            "accel_max": round(feats["accel_max"], 3),
            "gyro_max": round(feats["gyro_max"], 2),
            "speed_mean": round(feats["speed_mean"], 1),
        }

    async def process_packet(self, raw_payload: Dict[str, Any]) -> Dict[str, Any]:
        """Validate, deduplicate, buffer, detect events/anomalies, and return real-time state update."""
        pkt = TelemetryPacket(**raw_payload)

        # Duplicate packet prevention for retried/offline-synced packets
        if pkt.packet_id:
            if pkt.packet_id in self._seen_packet_set:
                return {
                    "type": "duplicate_ignored",
                    "session_id": self.session_id,
                    "packet_id": pkt.packet_id,
                    "duplicate": True,
                    "packet_count": self.packet_count,
                    "safety_score": self.safety_score,
                    "ml": self.last_inference,
                    "alerts": [],
                }
            if len(self._seen_packet_ids) >= self._seen_packet_ids.maxlen:
                oldest = self._seen_packet_ids.popleft()
                self._seen_packet_set.discard(oldest)
            self._seen_packet_ids.append(pkt.packet_id)
            self._seen_packet_set.add(pkt.packet_id)

        if pkt.device_id:
            self.device_id = pkt.device_id
        if pkt.rider_id:
            self.rider_id = pkt.rider_id
        if pkt.vehicle_id:
            self.vehicle_id = pkt.vehicle_id
        if pkt.sensor_availability:
            self.sensor_availability = pkt.sensor_availability

        ts = pkt.timestamp or datetime.now(timezone.utc).isoformat()
        self.last_seen = ts
        accel_mag = math.sqrt(pkt.accel_x ** 2 + pkt.accel_y ** 2 + pkt.accel_z ** 2)
        gyro_mag = math.sqrt((pkt.gyro_x or 0.0) ** 2 + (pkt.gyro_y or 0.0) ** 2 + (pkt.gyro_z or 0.0) ** 2)

        row = {
            "row_index": self.packet_count,
            "timestamp": ts,
            "accel_x": pkt.accel_x,
            "accel_y": pkt.accel_y,
            "accel_z": pkt.accel_z,
            "accel_magnitude": round(accel_mag, 4),
            "gyro_x": pkt.gyro_x or 0.0,
            "gyro_y": pkt.gyro_y or 0.0,
            "gyro_z": pkt.gyro_z or 0.0,
            "gyro_magnitude": round(gyro_mag, 2),
            "speed": pkt.speed,
            "gps_lat": pkt.gps_lat,
            "gps_lon": pkt.gps_lon,
            "gps_source": pkt.gps_source,
            "is_simulated": pkt.is_simulated or self.is_simulated,
        }
        self.buffer.append(row)
        self.packet_count += 1

        new_alerts: List[Dict[str, Any]] = []

        # Rule-based instantaneous safety checks (never overridden by ML)
        if accel_mag >= settings.CRASH_THRESHOLD_G:
            self._had_crash_spike = True
            self._post_impact_low_speed_count = 0
            if self._should_emit_alert("possible_crash"):
                self._deduct_score(30.0, f"Crash-level impact ({accel_mag:.2f}g)")
                alert = {
                    "id": str(uuid.uuid4()),
                    "timestamp": ts,
                    "row_index": row["row_index"],
                    "level": "critical",
                    "category": "possible_crash",
                    "title": "CRITICAL: Suspected Crash Impact",
                    "message": f"Acceleration magnitude {accel_mag:.2f}g exceeded crash threshold ({settings.CRASH_THRESHOLD_G}g).",
                    "evidence_type": "rule_based_threshold",
                    "magnitude": round(accel_mag, 3),
                    "gps_lat": pkt.gps_lat,
                    "gps_lon": pkt.gps_lon,
                    "gps_source": pkt.gps_source,
                    "trigger_emergency": True,
                }
                new_alerts.append(alert)
                self.events.append(alert)

        elif accel_mag >= settings.SUSPECTED_IMPACT_G:
            if self._should_emit_alert("suspected_impact"):
                self._deduct_score(10.0, f"High impact ({accel_mag:.2f}g)")
                alert = {
                    "id": str(uuid.uuid4()),
                    "timestamp": ts,
                    "row_index": row["row_index"],
                    "level": "high_risk",
                    "category": "suspected_impact",
                    "title": "High-Risk Impact Detected",
                    "message": f"Peak acceleration {accel_mag:.2f}g exceeded impact threshold ({settings.SUSPECTED_IMPACT_G}g).",
                    "evidence_type": "rule_based_threshold",
                    "magnitude": round(accel_mag, 3),
                    "gps_lat": pkt.gps_lat,
                    "gps_lon": pkt.gps_lon,
                    "gps_source": pkt.gps_source,
                    "trigger_emergency": False,
                }
                new_alerts.append(alert)
                self.events.append(alert)

        if gyro_mag > settings.ABRUPT_ROTATION_THRESHOLD_DPS:
            if self._should_emit_alert("abrupt_rotation"):
                self._deduct_score(6.0, f"Abrupt rotation ({gyro_mag:.0f} deg/s)")
                alert = {
                    "id": str(uuid.uuid4()),
                    "timestamp": ts,
                    "row_index": row["row_index"],
                    "level": "warning",
                    "category": "abrupt_rotation",
                    "title": "Abrupt Rotation / Swerving",
                    "message": f"Angular velocity {gyro_mag:.1f} deg/s exceeded threshold ({settings.ABRUPT_ROTATION_THRESHOLD_DPS} deg/s).",
                    "evidence_type": "rule_based_threshold",
                    "magnitude": round(gyro_mag, 2),
                    "gps_lat": pkt.gps_lat,
                    "gps_lon": pkt.gps_lon,
                    "gps_source": pkt.gps_source,
                    "trigger_emergency": False,
                }
                new_alerts.append(alert)
                self.events.append(alert)

        # Post-impact stillness tracking
        if self._had_crash_spike and pkt.speed is not None and pkt.speed < 5.0 and gyro_mag < 10.0:
            self._post_impact_low_speed_count += 1

        # Sliding-window ML inference off the event loop
        if len(self.buffer) >= self._window_size and (self.packet_count % self._inference_interval == 0):
            window_rows = list(self.buffer)[-self._window_size:]
            ml_res = await asyncio.to_thread(self._run_window_inference_sync, window_rows)

            cls = ml_res["predicted_class"]
            self.behavior_counts[cls] = self.behavior_counts.get(cls, 0) + 1
            if ml_res["is_anomaly"]:
                self.anomaly_count += 1

            # Hybrid assessment
            if self._had_crash_spike and self._post_impact_low_speed_count >= 5:
                hybrid = "high_confidence_suspected_crash"
                em_rec = True
            elif self._had_crash_spike or cls == "suspected_crash":
                hybrid = "possible_crash"
                em_rec = self._had_crash_spike
            elif cls == "pothole_impact":
                hybrid = "road_impact_pothole"
                em_rec = False
            elif cls in AGGRESSIVE_CLASSES:
                hybrid = "harsh_maneuver"
                em_rec = False
            else:
                hybrid = "normal_riding"
                em_rec = False

            explanation = (
                f"RF classified window as '{ml_res['predicted_label']}'"
                + (f" (confidence {ml_res['ml_confidence'] * 100:.0f}%)" if ml_res["ml_confidence"] is not None else "")
                + (f" • IF flagged anomaly (score {ml_res['anomaly_score']:.2f})" if ml_res["is_anomaly"] else " • IF normal")
            )

            self.last_inference = {
                **ml_res,
                "hybrid_assessment": hybrid,
                "hybrid_label": hybrid.replace("_", " ").title(),
                "emergency_recommended": em_rec,
                "post_impact_stillness": self._post_impact_low_speed_count >= 5,
                "explanation": explanation,
            }

            if ml_res["predicted_class"] in ("harsh_braking", "aggressive_acceleration", "abrupt_turning", "pothole_impact"):
                if self._should_emit_alert(f"ml_{cls}"):
                    level = "warning" if cls != "pothole_impact" else "info"
                    if cls in ("harsh_braking", "aggressive_acceleration"):
                        self._deduct_score(3.0, ml_res["predicted_label"])
                    alert = {
                        "id": str(uuid.uuid4()),
                        "timestamp": ts,
                        "row_index": row["row_index"],
                        "level": level,
                        "category": cls,
                        "title": f"ML Detected: {ml_res['predicted_label']}",
                        "message": explanation,
                        "evidence_type": "ml_random_forest",
                        "magnitude": ml_res["accel_max"],
                        "gps_lat": pkt.gps_lat,
                        "gps_lon": pkt.gps_lon,
                        "gps_source": pkt.gps_source,
                        "trigger_emergency": False,
                    }
                    new_alerts.append(alert)
                    self.events.append(alert)

        self.score_history.append({"t": ts, "score": self.safety_score})

        return {
            "type": "telemetry_update",
            "session_id": self.session_id,
            "packet": row,
            "packet_count": self.packet_count,
            "safety_score": self.safety_score,
            "recent_deductions": list(self._recent_deductions)[-5:],
            "anomaly_count": self.anomaly_count,
            "event_count": len(self.events),
            "behavior_counts": self.behavior_counts,
            "ml": self.last_inference,
            "alerts": new_alerts,
        }

    async def persist_session(self) -> Optional[Dict[str, Any]]:
        """
        Convert buffered live telemetry into a full AnalysisResult stored in SQLite
        so the session appears in Trip History, Compare, and PDF Export!
        """
        if len(self.buffer) < 10:
            return None

        ended_at = datetime.now(timezone.utc).isoformat()
        rows = list(self.buffer)
        df = pd.DataFrame(rows)
        mapping = {
            "timestamp": "timestamp",
            "accel_x": "accel_x",
            "accel_y": "accel_y",
            "accel_z": "accel_z",
            "gyro_x": "gyro_x",
            "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
            "speed": "speed",
            "gps_lat": "gps_lat",
            "gps_lon": "gps_lon",
        }
        units = {"accel": "g", "gyro": "deg/s", "speed": "km/h"}
        filename = f"live_{self.scenario}_{self.session_id[:6]}.session"

        analysis_id = str(uuid.uuid4())
        result = await asyncio.to_thread(
            run_analysis,
            df=df,
            column_mapping=mapping,
            units=units,
            filename=filename,
            analysis_id=analysis_id,
            is_synthetic=self.is_simulated,
        )
        await store_result(result)

        db = await get_db()
        try:
            await db.execute(
                """INSERT INTO live_sessions
                   (session_id, analysis_id, started_at, ended_at, scenario, source,
                    is_simulated, packet_count, event_count, anomaly_count,
                    final_safety_score, hybrid_assessment, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed')""",
                (
                    self.session_id,
                    analysis_id,
                    self.started_at,
                    ended_at,
                    self.scenario,
                    self.source,
                    1 if self.is_simulated else 0,
                    self.packet_count,
                    len(result.events),
                    self.anomaly_count,
                    result.safety_score,
                    self.last_inference.get("hybrid_assessment", "normal_riding"),
                ),
            )
            await db.commit()
        finally:
            await db.close()

        return {
            "session_id": self.session_id,
            "analysis_id": analysis_id,
            "filename": filename,
            "safety_score": result.safety_score,
            "packet_count": self.packet_count,
            "event_count": len(result.events),
            "anomaly_count": self.anomaly_count,
            "hybrid_assessment": self.last_inference.get("hybrid_assessment"),
        }
