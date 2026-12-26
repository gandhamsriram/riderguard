"""
RIDERGUARD Database - SQLite database initialization and access.
"""
import aiosqlite
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Any
from app.core.config import settings

logger = logging.getLogger(__name__)

DB_PATH = settings.DATABASE_PATH

# Columns added in Phase 1 migration (safe ALTER TABLE for existing DBs)
_ANALYSES_MIGRATIONS = [
    ("verdict_explanation", "TEXT"),
    ("available_signals", "TEXT"),
    ("missing_signals", "TEXT"),
    ("limitations", "TEXT"),
    ("accident_detection_json", "TEXT"),
    ("time_series_json", "TEXT"),
    ("gps_points_json", "TEXT"),
    ("ml_results_json", "TEXT"),
    ("rider_id", "TEXT"),
    ("vehicle_id", "TEXT"),
]


async def get_db():
    """Get a database connection with foreign keys and WAL mode enabled."""
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON;")
    await db.execute("PRAGMA journal_mode = WAL;")
    await db.execute("PRAGMA busy_timeout = 5000;")
    return db


async def init_db():
    """Initialize database tables, indexes, and non-destructive migrations."""
    db = await get_db()
    try:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                file_size INTEGER,
                row_count INTEGER,
                column_count INTEGER,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT DEFAULT 'pending',
                safety_score REAL,
                risk_classification TEXT,
                event_count INTEGER DEFAULT 0,
                crash_event_count INTEGER DEFAULT 0,
                verdict TEXT,
                data_quality_summary TEXT,
                column_mapping TEXT,
                config_snapshot TEXT,
                analysis_method TEXT DEFAULT 'rule_based',
                model_version TEXT,
                error_message TEXT,
                is_synthetic INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                analysis_id TEXT NOT NULL,
                timestamp TEXT,
                row_index INTEGER,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                magnitude REAL,
                description TEXT,
                detection_method TEXT,
                supporting_data TEXT,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS emergency_simulations (
                id TEXT PRIMARY KEY,
                analysis_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                event_id TEXT,
                severity TEXT,
                gps_lat REAL,
                gps_lon REAL,
                contact_name TEXT,
                contact_phone TEXT,
                status TEXT DEFAULT 'simulated',
                notes TEXT,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS score_breakdown (
                id TEXT PRIMARY KEY,
                analysis_id TEXT NOT NULL,
                category TEXT NOT NULL,
                score REAL NOT NULL,
                weight REAL NOT NULL,
                weighted_score REAL NOT NULL,
                available INTEGER DEFAULT 1,
                description TEXT,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS uploads (
                upload_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL,
                file_size INTEGER,
                worksheets TEXT,
                selected_worksheet TEXT,
                status TEXT DEFAULT 'ready',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS live_sessions (
                session_id TEXT PRIMARY KEY,
                analysis_id TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                scenario TEXT,
                source TEXT DEFAULT 'simulator',
                is_simulated INTEGER DEFAULT 1,
                packet_count INTEGER DEFAULT 0,
                event_count INTEGER DEFAULT 0,
                anomaly_count INTEGER DEFAULT 0,
                final_safety_score REAL,
                hybrid_assessment TEXT,
                status TEXT DEFAULT 'completed',
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_analyses_created_at
                ON analyses(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_events_analysis_id
                ON events(analysis_id);
            CREATE INDEX IF NOT EXISTS idx_score_breakdown_analysis_id
                ON score_breakdown(analysis_id);
            CREATE INDEX IF NOT EXISTS idx_emergency_simulations_analysis_id
                ON emergency_simulations(analysis_id);
            CREATE INDEX IF NOT EXISTS idx_uploads_expires_at
                ON uploads(expires_at);
            CREATE INDEX IF NOT EXISTS idx_live_sessions_started_at
                ON live_sessions(started_at DESC);

            -- Phase 6: Rider & Vehicle Profiles, Recommendations, Geofencing, Vehicle Health
            CREATE TABLE IF NOT EXISTS rider_profiles (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                age_range TEXT,
                experience_category TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vehicle_profiles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                manufacturer TEXT,
                model TEXT,
                vehicle_type TEXT,
                registration_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS recommendations (
                id TEXT PRIMARY KEY,
                analysis_id TEXT,
                fingerprint TEXT UNIQUE,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'medium',
                source_type TEXT NOT NULL DEFAULT 'rule_based',
                evidence TEXT,
                event_count INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS geofences (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                center_lat REAL NOT NULL,
                center_lon REAL NOT NULL,
                radius_meters REAL NOT NULL,
                zone_type TEXT DEFAULT 'safety_zone',
                enabled INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS geofence_events (
                id TEXT PRIMARY KEY,
                geofence_id TEXT NOT NULL,
                analysis_id TEXT,
                event_type TEXT NOT NULL,
                gps_lat REAL NOT NULL,
                gps_lon REAL NOT NULL,
                gps_source TEXT NOT NULL DEFAULT 'real',
                distance_meters REAL,
                timestamp TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (geofence_id) REFERENCES geofences(id) ON DELETE CASCADE,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS vehicle_health_indicators (
                id TEXT PRIMARY KEY,
                analysis_id TEXT,
                vehicle_id TEXT,
                indicator_key TEXT UNIQUE,
                title TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'low',
                evidence TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL,
                FOREIGN KEY (vehicle_id) REFERENCES vehicle_profiles(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_recommendations_status
                ON recommendations(status);
            CREATE INDEX IF NOT EXISTS idx_geofence_events_geofence_id
                ON geofence_events(geofence_id);
            CREATE INDEX IF NOT EXISTS idx_vehicle_health_status
                ON vehicle_health_indicators(status);

            -- Phase 8: Advanced AI & Predictive Safety
            CREATE TABLE IF NOT EXISTS rider_risk_predictions (
                id TEXT PRIMARY KEY,
                analysis_id TEXT,
                rider_id TEXT,
                risk_score REAL NOT NULL,
                risk_level TEXT NOT NULL,
                trend TEXT,
                uncertainty TEXT,
                contributing_factors_json TEXT,
                explanation TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL,
                FOREIGN KEY (rider_id) REFERENCES rider_profiles(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS early_warnings (
                id TEXT PRIMARY KEY,
                analysis_id TEXT,
                fingerprint TEXT UNIQUE,
                severity TEXT NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                evidence TEXT,
                timestamp TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS rider_behavior_baselines (
                id TEXT PRIMARY KEY,
                rider_id TEXT UNIQUE,
                trip_count INTEGER DEFAULT 0,
                metrics_json TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (rider_id) REFERENCES rider_profiles(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS predictive_model_evaluations (
                id TEXT PRIMARY KEY,
                model_version TEXT NOT NULL,
                dataset_type TEXT NOT NULL,
                metrics_json TEXT NOT NULL,
                evaluated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_risk_pred_created_at
                ON rider_risk_predictions(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_early_warnings_created_at
                ON early_warnings(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_model_eval_at
                ON predictive_model_evaluations(evaluated_at DESC);
        """)

        # Non-destructive column migrations for existing databases
        cursor = await db.execute("PRAGMA table_info(analyses)")
        existing_cols = {row[1] for row in await cursor.fetchall()}
        for col_name, col_type in _ANALYSES_MIGRATIONS:
            if col_name not in existing_cols:
                await db.execute(f"ALTER TABLE analyses ADD COLUMN {col_name} {col_type}")
                logger.info("Added column '%s' (%s) to analyses table.", col_name, col_type)

        await db.commit()
    finally:
        await db.close()


async def load_persisted_settings() -> Dict[str, Any]:
    """Load persisted settings overrides from SQLite."""
    db = await get_db()
    try:
        cursor = await db.execute("SELECT key, value FROM app_settings")
        rows = await cursor.fetchall()
        loaded: Dict[str, Any] = {}
        for row in rows:
            try:
                loaded[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                logger.warning("Ignoring malformed persisted setting for key '%s'.", row["key"])
        return loaded
    finally:
        await db.close()


async def save_persisted_settings(values: Dict[str, Any]) -> None:
    """Persist settings key/value pairs in SQLite."""
    now = datetime.now(timezone.utc).isoformat()
    db = await get_db()
    try:
        for key, value in values.items():
            await db.execute(
                """INSERT INTO app_settings (key, value, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                       value = excluded.value,
                       updated_at = excluded.updated_at""",
                (key, json.dumps(value), now),
            )
        await db.commit()
    finally:
        await db.close()


async def apply_persisted_settings() -> None:
    """Load persisted settings from SQLite and apply them to runtime config."""
    try:
        persisted = await load_persisted_settings()
        applied = 0
        for key, value in persisted.items():
            attr_name = key.upper()
            if hasattr(settings, attr_name):
                setattr(settings, attr_name, value)
                applied += 1
        if applied:
            logger.info("Applied %d persisted setting(s) from SQLite.", applied)
    except Exception:
        logger.exception("Failed to load persisted settings from SQLite.")
