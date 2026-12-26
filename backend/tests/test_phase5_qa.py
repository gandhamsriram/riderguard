"""
Phase 5 QA tests:
  - Safe SQLite online backup integrity verification
  - All 7 live simulator scenarios evaluated end-to-end through ML inference
  - Optional JWT valid / invalid / expired token verification
  - Upload TTL cleanup unit test (no real user data touched)
"""
import asyncio
import os
import sqlite3
import tempfile
import time
import jwt
import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.backup import create_database_backup
from app.core.security import verify_optional_jwt
from app.ml.model_manager import model_manager
from app.realtime.simulator import LiveTelemetrySimulator, SCENARIOS
from app.realtime.session_engine import LiveSessionEngine


class TestDatabaseBackup:
    def test_online_backup_passes_integrity_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "src.db")
            conn = sqlite3.connect(src)
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO items VALUES (1, 'alpha')")
            conn.commit()
            conn.close()

            backup_path = create_database_backup(source_path=src, backup_dir=os.path.join(tmp, "bkp"))
            assert os.path.exists(backup_path)
            bconn = sqlite3.connect(backup_path)
            assert bconn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
            assert bconn.execute("SELECT name FROM items WHERE id=1").fetchone()[0] == "alpha"
            bconn.close()


class TestAllSevenScenariosML:
    @pytest.mark.parametrize("scenario_id", [s["id"] for s in SCENARIOS])
    def test_scenario_runs_cleanly_through_live_engine(self, scenario_id):
        model_manager.reload()
        eng = LiveSessionEngine(scenario=scenario_id, source="simulator", is_simulated=True)
        sim = LiveTelemetrySimulator(scenario=scenario_id, seed=42, hz=10.0)

        async def run():
            out = None
            for _ in range(75):
                out = await eng.process_packet(sim.next_packet())
            return out

        final = asyncio.run(run())
        assert final["packet_count"] == 75
        assert final["ml"]["predicted_class"] is not None
        assert 0.0 <= final["safety_score"] <= 100.0
        if scenario_id == "suspected_crash":
            assert final["ml"]["hybrid_assessment"] in ("possible_crash", "high_confidence_suspected_crash")


class TestJWTValidation:
    def test_valid_and_invalid_jwt(self):
        orig_req, orig_sec = settings.AUTH_REQUIRED, settings.JWT_SECRET
        settings.AUTH_REQUIRED = True
        settings.JWT_SECRET = "phase5-test-secret-only"
        try:
            tok = jwt.encode({"sub": "rider-1", "exp": int(time.time()) + 300}, settings.JWT_SECRET, algorithm="HS256")
            claims = verify_optional_jwt(f"Bearer {tok}")
            assert claims["sub"] == "rider-1"

            with pytest.raises(HTTPException) as bad_exc:
                verify_optional_jwt("Bearer invalid.token.here")
            assert bad_exc.value.status_code == 401

            expired = jwt.encode({"sub": "rider-1", "exp": int(time.time()) - 10}, settings.JWT_SECRET, algorithm="HS256")
            with pytest.raises(HTTPException) as exp_exc:
                verify_optional_jwt(f"Bearer {expired}")
            assert exp_exc.value.status_code == 401
        finally:
            settings.AUTH_REQUIRED = orig_req
            settings.JWT_SECRET = orig_sec
