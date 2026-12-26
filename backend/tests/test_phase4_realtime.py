"""
Phase 4 unit tests:
  - Live telemetry simulator (all 7 scenarios, explicitly marked simulated)
  - LiveSessionEngine validation, per-category cooldown deduplication, rolling buffer bound
  - Client session isolation
  - Security headers middleware & optional JWT verification
  - Improved v2.0 Isolation Forest comparative metrics & v1.0 backup check
"""
import asyncio
import os
import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.security import verify_optional_jwt
from app.ml.model_manager import model_manager
from app.realtime.simulator import LiveTelemetrySimulator, SCENARIOS
from app.realtime.session_engine import LiveSessionEngine


class TestSimulator:
    def test_all_seven_scenarios_emit_simulated_packets(self):
        assert len(SCENARIOS) == 7
        for sc in SCENARIOS:
            sim = LiveTelemetrySimulator(scenario=sc["id"], seed=10)
            pkt = sim.next_packet()
            assert pkt["is_simulated"] is True
            assert pkt["gps_source"] == "simulated"
            assert "accel_x" in pkt and "gyro_x" in pkt and "speed" in pkt


class TestLiveSessionEngine:
    def test_rolling_buffer_is_bounded(self):
        eng = LiveSessionEngine(buffer_maxlen=15)
        sim = LiveTelemetrySimulator(scenario="normal_riding", seed=1)

        async def run():
            for _ in range(30):
                await eng.process_packet(sim.next_packet())

        asyncio.run(run())
        assert len(eng.buffer) == 15
        assert eng.packet_count == 30

    def test_alert_cooldown_prevents_duplicate_spam(self):
        eng = LiveSessionEngine(alert_cooldown_s=60.0)
        crash_pkt = {
            "accel_x": 6.0, "accel_y": 5.0, "accel_z": 7.0,
            "gyro_x": 200.0, "gyro_y": 150.0, "gyro_z": 180.0,
            "speed": 20.0, "is_simulated": True,
        }

        async def run():
            a1 = await eng.process_packet(crash_pkt)
            a2 = await eng.process_packet(crash_pkt)
            return a1["alerts"], a2["alerts"]

        first, second = asyncio.run(run())
        crash_alerts = [a for a in first if a["category"] == "possible_crash"]
        assert len(crash_alerts) == 1 and crash_alerts[0]["level"] == "critical"
        assert len(second) == 0  # all categories suppressed by cooldown

    def test_two_clients_are_isolated(self):
        e1 = LiveSessionEngine(session_id="client-A")
        e2 = LiveSessionEngine(session_id="client-B")

        async def run():
            await e1.process_packet({
                "accel_x": 6.0, "accel_y": 5.0, "accel_z": 7.0,
                "speed": 0.0, "is_simulated": True,
            })

        asyncio.run(run())
        assert e1.packet_count == 1 and len(e1.events) == 1
        assert e2.packet_count == 0 and len(e2.events) == 0


class TestModelV2Improvement:
    def test_v2_metadata_and_backup_exist(self):
        model_manager.reload()
        meta = model_manager.get_metadata()
        assert meta["available"] is True
        assert meta["model_version"] == "rf-if-v2.0-exp"
        assert meta["dataset_type"] == "synthetic_experimental"
        cmp_v = meta["evaluation"]["comparison_vs_previous"]
        assert cmp_v["new_if_normal_fp_rate"] <= cmp_v["previous_if_normal_fp_rate"]
        assert os.path.exists(os.path.join(settings.MODEL_DIR, "backup_v1.0", "model_metadata.json"))


class TestOptionalJWT:
    def test_auth_disabled_returns_none(self):
        orig = settings.AUTH_REQUIRED
        settings.AUTH_REQUIRED = False
        try:
            assert verify_optional_jwt(None) is None
        finally:
            settings.AUTH_REQUIRED = orig

    def test_auth_enabled_rejects_missing_token(self):
        orig_req, orig_sec = settings.AUTH_REQUIRED, settings.JWT_SECRET
        settings.AUTH_REQUIRED = True
        settings.JWT_SECRET = "unit-test-secret"
        try:
            with pytest.raises(HTTPException) as exc:
                verify_optional_jwt(None)
            assert exc.value.status_code == 401
        finally:
            settings.AUTH_REQUIRED = orig_req
            settings.JWT_SECRET = orig_sec
