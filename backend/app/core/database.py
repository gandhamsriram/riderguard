"""
RIDERGUARD Database - SQLite database initialization and access.
"""
import aiosqlite
import os
import json
from datetime import datetime
from app.core.config import settings


DB_PATH = settings.DATABASE_PATH


async def get_db():
    """Get a database connection."""
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    return db


async def init_db():
    """Initialize database tables."""
    db = await aiosqlite.connect(DB_PATH)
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
    """)
    await db.commit()
    await db.close()
