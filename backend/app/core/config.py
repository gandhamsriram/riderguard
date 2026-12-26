"""
RIDERGUARD Configuration - Application settings with environment variable support.
"""
from pydantic_settings import BaseSettings
from typing import List
import os


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    # CORS
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://localhost:3000", "http://127.0.0.1:5173"]

    # File upload
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_ROW_COUNT: int = 500_000
    ALLOWED_EXTENSIONS: List[str] = [".xlsx", ".xls", ".csv"]

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./riderguard.db"
    DATABASE_PATH: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "riderguard.db")

    # Storage
    UPLOAD_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "uploads")
    MODEL_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models")

    # Analysis defaults - these are initial prototype thresholds, NOT validated safety thresholds
    DEFAULT_ACCEL_UNIT: str = "g"  # "g" or "m/s2"
    DEFAULT_GYRO_UNIT: str = "deg/s"  # "deg/s" or "rad/s"
    DEFAULT_SPEED_UNIT: str = "km/h"  # "km/h" or "m/s"

    # Event detection thresholds (configurable, rule-based prototype defaults)
    HARSH_BRAKING_THRESHOLD_G: float = 0.6  # acceleration change in g
    HIGH_ACCEL_MAGNITUDE_G: float = 3.0  # total magnitude in g (includes gravity ~1g)
    ABRUPT_ROTATION_THRESHOLD_DPS: float = 200.0  # degrees per second
    SUSPECTED_IMPACT_G: float = 5.0  # combined acceleration magnitude
    CRASH_THRESHOLD_G: float = 8.0  # severe impact threshold
    SUDDEN_SPEED_DROP_KMH: float = 30.0  # km/h drop in short interval

    # Scoring weights (must sum to 1.0, documented in methodology)
    WEIGHT_BRAKING: float = 0.15
    WEIGHT_ACCEL_ANOMALY: float = 0.20
    WEIGHT_IMPACT: float = 0.20
    WEIGHT_ROTATION: float = 0.15
    WEIGHT_STABILITY: float = 0.15
    WEIGHT_SPEED: float = 0.10
    WEIGHT_DATA_QUALITY: float = 0.05

    # Emergency simulation
    EMERGENCY_CONTACT_NAME: str = ""
    EMERGENCY_CONTACT_PHONE: str = ""
    EMERGENCY_SIMULATION_ENABLED: bool = True

    # Phase 4: Production readiness, upload TTL, realtime buffers & security
    UPLOAD_TTL_HOURS: int = 24
    LIVE_BUFFER_MAX_SAMPLES: int = 600
    LIVE_ALERT_COOLDOWN_SECONDS: float = 4.0
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 240
    AUTH_REQUIRED: bool = False
    JWT_SECRET: str = ""  # Must be set via env var when AUTH_REQUIRED=True
    JWT_ALGORITHM: str = "HS256"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.MODEL_DIR, exist_ok=True)
