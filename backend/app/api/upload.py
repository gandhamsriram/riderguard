"""
RIDERGUARD Upload API
Handles file upload, parsing, validation, and preview.
"""
import os
import uuid
import shutil
from fastapi import APIRouter, UploadFile, File, HTTPException, Query
from typing import Optional

from app.core.config import settings
from app.services.file_ingestion import (
    parse_file,
    auto_map_columns,
    assess_data_quality,
    validate_column_mapping,
)
from app.schemas.models import (
    UploadResponse,
    FileInfo,
    DataQualitySummary,
    ColumnMappingRequest,
    ColumnMappingResponse,
)

router = APIRouter()

# In-memory store for uploaded file paths (prototype — per-process only)
_upload_store = {}


@router.post("", response_model=UploadResponse)
@router.post("/", response_model=UploadResponse)
@router.post("/file", response_model=UploadResponse)
async def upload_file(
    file: UploadFile = File(...),
    worksheet: Optional[str] = Query(None, description="Worksheet name for Excel files"),
):
    """
    Upload a sensor data file (Excel or CSV).
    Returns file info, data quality assessment, preview rows, and auto-detected column mapping.
    """
    # Validate file extension
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Accepted: {', '.join(settings.ALLOWED_EXTENSIONS)}",
        )

    # Check file size
    contents = await file.read()
    file_size = len(contents)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if file_size > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File size ({file_size / 1024 / 1024:.1f} MB) exceeds limit ({settings.MAX_UPLOAD_SIZE_MB} MB).",
        )

    if file_size == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    # Save to temp location
    upload_id = str(uuid.uuid4())
    filepath = os.path.join(settings.UPLOAD_DIR, f"{upload_id}{ext}")

    try:
        with open(filepath, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Parse
    try:
        df, worksheets, selected_ws = parse_file(filepath, worksheet)
    except ValueError as e:
        os.remove(filepath)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        os.remove(filepath)
        raise HTTPException(status_code=500, detail=f"Unexpected error parsing file: {str(e)}")

    # Data quality
    quality = assess_data_quality(df)

    # Auto-map columns
    auto_mapping = auto_map_columns(list(df.columns))

    # Preview (first 50 rows, convert to string-safe dicts)
    preview_df = df.head(50)
    preview_rows = []
    for _, row in preview_df.iterrows():
        row_dict = {}
        for col in preview_df.columns:
            val = row[col]
            row_dict[col] = None if val is None or (isinstance(val, float) and str(val) == 'nan') else str(val)
        preview_rows.append(row_dict)

    # Store reference
    _upload_store[upload_id] = {
        "filepath": filepath,
        "filename": file.filename,
        "worksheets": worksheets,
        "selected_worksheet": selected_ws,
    }

    file_info = FileInfo(
        filename=file.filename,
        file_size=file_size,
        row_count=len(df),
        column_count=len(df.columns),
        columns=list(df.columns),
        worksheets=worksheets,
        selected_worksheet=selected_ws,
    )

    data_quality = DataQualitySummary(**quality)

    return UploadResponse(
        upload_id=upload_id,
        file_info=file_info,
        data_quality=data_quality,
        preview_rows=preview_rows,
        auto_mapping=auto_mapping,
    )


@router.post("/validate-mapping", response_model=ColumnMappingResponse)
async def validate_mapping(request: ColumnMappingRequest):
    """Validate a column mapping against the uploaded data."""
    upload_info = _upload_store.get(request.upload_id)
    if not upload_info:
        raise HTTPException(status_code=404, detail="Upload not found. Please re-upload the file.")

    try:
        df, _, _ = parse_file(
            upload_info["filepath"],
            request.selected_worksheet or upload_info["selected_worksheet"],
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to re-read file: {str(e)}")

    warnings = validate_column_mapping(df, request.mapping, request.units)

    # Check minimum requirements
    has_accel = all(
        f in request.mapping and request.mapping[f] in df.columns
        for f in ["accel_x", "accel_y", "accel_z"]
    )
    has_any_sensor = has_accel or ("speed" in request.mapping and request.mapping["speed"] in df.columns)

    ready = has_any_sensor and len([w for w in warnings if "does not exist" in w]) == 0

    if not has_any_sensor:
        warnings.append(
            "At least accelerometer (3-axis) or speed data is required for analysis."
        )

    return ColumnMappingResponse(
        upload_id=request.upload_id,
        mapping=request.mapping,
        units=request.units,
        validation_warnings=warnings,
        ready_for_analysis=ready,
    )


@router.get("/worksheets/{upload_id}")
async def get_worksheets(upload_id: str):
    """Get available worksheets for an uploaded Excel file."""
    upload_info = _upload_store.get(upload_id)
    if not upload_info:
        raise HTTPException(status_code=404, detail="Upload not found.")

    return {
        "upload_id": upload_id,
        "worksheets": upload_info["worksheets"],
        "selected": upload_info["selected_worksheet"],
    }


@router.post("/preview/{upload_id}")
async def preview_worksheet(upload_id: str, worksheet: str = Query(...)):
    """Preview data from a specific worksheet."""
    upload_info = _upload_store.get(upload_id)
    if not upload_info:
        raise HTTPException(status_code=404, detail="Upload not found.")

    try:
        df, _, _ = parse_file(upload_info["filepath"], worksheet)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    quality = assess_data_quality(df)
    auto_mapping = auto_map_columns(list(df.columns))

    preview_df = df.head(50)
    preview_rows = []
    for _, row in preview_df.iterrows():
        row_dict = {}
        for col in preview_df.columns:
            val = row[col]
            row_dict[col] = None if val is None or (isinstance(val, float) and str(val) == 'nan') else str(val)
        preview_rows.append(row_dict)

    return {
        "columns": list(df.columns),
        "row_count": len(df),
        "data_quality": quality,
        "preview_rows": preview_rows,
        "auto_mapping": auto_mapping,
    }


def get_upload_store():
    """Expose upload store for other modules."""
    return _upload_store
