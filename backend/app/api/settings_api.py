"""
RIDERGUARD Settings API
Read and update application configuration.
"""
from fastapi import APIRouter, HTTPException
from app.schemas.models import SettingsResponse, SettingsUpdateRequest
from app.core.config import settings

router = APIRouter()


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
    Update application settings.
    Changes affect subsequent analyses. Previous analysis results are not retroactively changed.
    """
    updated_fields = update.model_dump(exclude_none=True)

    # Validate weight sum if any weights are being changed
    weight_keys = [
        "weight_braking", "weight_accel_anomaly", "weight_impact",
        "weight_rotation", "weight_stability", "weight_speed", "weight_data_quality",
    ]
    if any(k in updated_fields for k in weight_keys):
        # Compute new total weight
        new_weights = {}
        for k in weight_keys:
            if k in updated_fields:
                new_weights[k] = updated_fields[k]
            else:
                new_weights[k] = getattr(settings, k.upper())

        total = sum(new_weights.values())
        if abs(total - 1.0) > 0.01:
            raise HTTPException(
                status_code=400,
                detail=f"Scoring weights must sum to 1.0. Current sum: {total:.3f}.",
            )

    # Apply updates
    for key, value in updated_fields.items():
        attr_name = key.upper()
        if hasattr(settings, attr_name):
            setattr(settings, attr_name, value)

    return await get_settings()
