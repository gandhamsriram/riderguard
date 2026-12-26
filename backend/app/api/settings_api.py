"""
RIDERGUARD Settings API
Read and update application configuration with SQLite persistence.
"""
import logging
from fastapi import APIRouter, HTTPException
from app.schemas.models import SettingsResponse, SettingsUpdateRequest
from app.core.config import settings
from app.core.database import save_persisted_settings

logger = logging.getLogger(__name__)

router = APIRouter()

_ALLOWED_ACCEL_UNITS = {"g", "m/s2"}
_ALLOWED_GYRO_UNITS = {"deg/s", "rad/s"}
_ALLOWED_SPEED_UNITS = {"km/h", "m/s"}

_WEIGHT_KEYS = [
    "weight_braking", "weight_accel_anomaly", "weight_impact",
    "weight_rotation", "weight_stability", "weight_speed", "weight_data_quality",
]


@router.get("/", response_model=SettingsResponse)
async def get_settings():
    """Get current application settings."""
    return SettingsResponse(
        default_accel_unit=settings.DEFAULT_ACCEL_UNIT,
        default_gyro_unit=settings.DEFAULT_GYRO_UNIT,
        default_speed_unit=settings.DEFAULT_SPEED_UNIT,
        harsh_braking_threshold_g=settings.HARSH_BRAKING_THRESHOLD_G,
        high_accel_magnitude_g=settings.HIGH_ACCEL_MAGNITUDE_G,
        abrupt_rotation_threshold_dps=settings.ABRUPT_ROTATION_THRESHOLD_DPS,
        suspected_impact_g=settings.SUSPECTED_IMPACT_G,
        crash_threshold_g=settings.CRASH_THRESHOLD_G,
        sudden_speed_drop_kmh=settings.SUDDEN_SPEED_DROP_KMH,
        weight_braking=settings.WEIGHT_BRAKING,
        weight_accel_anomaly=settings.WEIGHT_ACCEL_ANOMALY,
        weight_impact=settings.WEIGHT_IMPACT,
        weight_rotation=settings.WEIGHT_ROTATION,
        weight_stability=settings.WEIGHT_STABILITY,
        weight_speed=settings.WEIGHT_SPEED,
        weight_data_quality=settings.WEIGHT_DATA_QUALITY,
        max_upload_size_mb=settings.MAX_UPLOAD_SIZE_MB,
        max_row_count=settings.MAX_ROW_COUNT,
        emergency_simulation_enabled=settings.EMERGENCY_SIMULATION_ENABLED,
        emergency_contact_name=settings.EMERGENCY_CONTACT_NAME,
        emergency_contact_phone=settings.EMERGENCY_CONTACT_PHONE,
    )


@router.put("/", response_model=SettingsResponse)
async def update_settings(update: SettingsUpdateRequest):
    """
    Update application settings and persist them in SQLite.
    Changes affect subsequent analyses and survive backend restarts.
    """
    updated_fields = update.model_dump(exclude_none=True)

    # Validate unit choices if provided
    if "default_accel_unit" in updated_fields and updated_fields["default_accel_unit"] not in _ALLOWED_ACCEL_UNITS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid default_accel_unit. Allowed: {sorted(_ALLOWED_ACCEL_UNITS)}.",
        )
    if "default_gyro_unit" in updated_fields and updated_fields["default_gyro_unit"] not in _ALLOWED_GYRO_UNITS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid default_gyro_unit. Allowed: {sorted(_ALLOWED_GYRO_UNITS)}.",
        )
    if "default_speed_unit" in updated_fields and updated_fields["default_speed_unit"] not in _ALLOWED_SPEED_UNITS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid default_speed_unit. Allowed: {sorted(_ALLOWED_SPEED_UNITS)}.",
        )

    # Validate logical threshold ordering (high_accel < suspected_impact < crash_threshold)
    new_high = updated_fields.get("high_accel_magnitude_g", settings.HIGH_ACCEL_MAGNITUDE_G)
    new_impact = updated_fields.get("suspected_impact_g", settings.SUSPECTED_IMPACT_G)
    new_crash = updated_fields.get("crash_threshold_g", settings.CRASH_THRESHOLD_G)
    if new_high >= new_impact:
        raise HTTPException(
            status_code=400,
            detail=f"high_accel_magnitude_g ({new_high}) must be less than suspected_impact_g ({new_impact}).",
        )
    if new_impact >= new_crash:
        raise HTTPException(
            status_code=400,
            detail=f"suspected_impact_g ({new_impact}) must be less than crash_threshold_g ({new_crash}).",
        )

    # Validate weight sum if any weights are being changed
    if any(k in updated_fields for k in _WEIGHT_KEYS):
        new_weights = {
            k: updated_fields.get(k, getattr(settings, k.upper()))
            for k in _WEIGHT_KEYS
        }
        total = sum(new_weights.values())
        if abs(total - 1.0) > 0.01:
            raise HTTPException(
                status_code=400,
                detail=f"Scoring weights must sum to 1.0. Current sum: {total:.3f}.",
            )

    # Persist to SQLite first so runtime state stays consistent on failure
    if updated_fields:
        try:
            await save_persisted_settings(updated_fields)
        except Exception as e:
            logger.exception("Failed to persist settings to SQLite.")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to persist settings: {str(e)}",
            )

    # Apply updates to runtime config
    for key, value in updated_fields.items():
        attr_name = key.upper()
        if hasattr(settings, attr_name):
            setattr(settings, attr_name, value)

    return await get_settings()
