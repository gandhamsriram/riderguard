"""
Phase 7 backend tests:
  - Mobile batch ingestion & offline-queue packet deduplication
  - Real vs simulated GPS/device source tagging
  - Device session isolation
  - Invalid mobile packet rejection
"""
import asyncio
from pydantic import ValidationError
import pytest

from app.realtime.session_engine import LiveSessionEngine, TelemetryPacket


class TestPhase7MobileBackend:
    def test_duplicate_packet_id_is_ignored(self):
        eng = LiveSessionEngine(session_id="mob-dedup", source="device", is_simulated=False)
        pkt = {
            "packet_id": "pkt-001",
            "device_id": "android-test-1",
            "accel_x": 0.05,
            "accel_y": -0.02,
            "accel_z": 0.99,
            "speed": 36.0,
            "gps_lat": 12.9716,
            "gps_lon": 77.5946,
            "gps_accuracy_m": 6.5,
            "gps_source": "device",
            "is_simulated": False,
            "sensor_availability": {"accelerometer": True, "gyroscope": True, "gps": True},
        }

        async def run():
            r1 = await eng.process_packet(pkt)
            r2 = await eng.process_packet(pkt)
            return r1, r2

        first, second = asyncio.run(run())
        assert first.get("duplicate") is not True
        assert second.get("duplicate") is True
        assert eng.packet_count == 1
        assert eng.device_id == "android-test-1"
        assert eng.sensor_availability["gps"] is True

    def test_invalid_gps_accuracy_rejected(self):
        with pytest.raises(ValidationError):
            TelemetryPacket(accel_x=0.0, accel_y=0.0, accel_z=1.0, gps_accuracy_m=-5.0)

    def test_real_and_simulated_devices_remain_isolated(self):
        real_eng = LiveSessionEngine(session_id="real-dev", source="device", is_simulated=False)
        sim_eng = LiveSessionEngine(session_id="sim-dev", source="simulator", is_simulated=True)

        async def run():
            await real_eng.process_packet({
                "packet_id": "r1", "device_id": "pixel-8",
                "accel_x": 0.0, "accel_y": 0.0, "accel_z": 1.0,
                "gps_source": "device", "is_simulated": False,
            })

        asyncio.run(run())
        assert real_eng.packet_count == 1 and real_eng.is_simulated is False
        assert sim_eng.packet_count == 0 and sim_eng.is_simulated is True
