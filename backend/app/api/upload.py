"""
RIDERGUARD Upload API (Phase 4 Hardened)
Handles chunked file uploads, persistent SQLite upload registry (`uploads` table),
TTL cleanup of expired temporary files, worksheet preview, and column mapping validation.
"""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

from fastapi import APIRouter, UploadFile, File, HTTPException, Query

from app.core.config import settings
from app.core.database import get_db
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

logger = logging.getLogger(__name__)
router = APIRouter()

# In-memory cache synced with SQLite `uploads` table for fast lookups & backward compatibility
_upload_store: Dict[str, Dict[str, Any]] = {}


async def _save_upload_record(
    upload_id: str,
    filename: str,
    filepath: str,
    file_size: int,
    worksheets: list,
    selected_worksheet: str,
) -> None:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=max(1, settings.UPLOAD_TTL_HOURS))
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO uploads
               (upload_id, filename, filepath, file_size, worksheets, selected_worksheet, status, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, 'ready', ?, ?)
               ON CONFLICT(upload_id) DO UPDATE SET
                 selected_worksheet = excluded.selected_worksheet,
                 status = 'ready'""",
            (
                upload_id, filename, filepath, file_size,
                json.dumps(worksheets), selected_worksheet,
                now.isoformat(), expires.isoformat(),
            ),
        )
        await db.commit()
    finally:
        await db.close()


async def resolve_upload_info(upload_id: str) -> Optional[Dict[str, Any]]:
    """Resolve upload metadata from memory cache or persistent SQLite table."""
    cached = _upload_store.get(upload_id)
    if cached and os.path.exists(cached["filepath"]):
        return cached

    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM uploads WHERE upload_id = ?", (upload_id,))
        row = await cursor.fetchone()
        if not row:
            return None
        rd = dict(row)
        if not os.path.exists(rd["filepath"]):
            return None
        info = {
            "filepath": rd["filepath"],
            "filename": rd["filename"],
            "file_size": rd.get("file_size"),
            "worksheets": json.loads(rd.get("worksheets") or "[]"),
            "selected_worksheet": rd.get("selected_worksheet"),
        }
        _upload_store[upload_id] = info
        return info
    finally:
        await db.close()


async def cleanup_expired_uploads() -> int:
    """Remove expired temp upload files and mark/delete expired rows from SQLite."""
    now_iso = datetime.now(timezone.utc).isoformat()
    removed = 0
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT upload_id, filepath FROM uploads WHERE expires_at < ?",
            (now_iso,),
        )
        rows = [dict(r) for r in await cursor.fetchall()]
        for r in rows:
            fp = r.get("filepath")
            if fp and os.path.exists(fp):
                try:
                    os.remove(fp)
                except OSError:
                    logger.warning("Could not remove expired upload file: %s", fp)
            _upload_store.pop(r["upload_id"], None)
            await db.execute("DELETE FROM uploads WHERE upload_id = ?", (r["upload_id"],))
            removed += 1
        if removed:
            await db.commit()
            logger.info("Cleaned up %d expired upload(s).", removed)
        return removed
    finally:
        await db.close()


@router.post("", response_model=UploadResponse)
@router.post("/", response_model=UploadResponse)
@router.post("/file", response_model=UploadResponse)
async def upload_file(
    file: UploadFile = File(...),
    worksheet: Optional[str] = Query(None, description="Worksheet name for Excel files"),
):
    """Upload a sensor data file (CSV, XLSX, XLS) with chunked size enforcement & SQLite persistence."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Accepted: {', '.join(settings.ALLOWED_EXTENSIONS)}",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    upload_id = str(uuid.uuid4())
    filepath = os.path.join(settings.UPLOAD_DIR, f"{upload_id}{ext}")
    file_size = 0
    chunk_size = 1024 * 1024  # 1 MB chunks

    try:
        with open(filepath, "wb") as out_f:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > max_bytes:
                    out_f.close()
                    os.remove(filepath)
                    raise HTTPException(
                        status_code=400,
                        detail=f"File size exceeds limit ({settings.MAX_UPLOAD_SIZE_MB} MB).",
                    )
                out_f.write(chunk)
    except HTTPException:
        raise
    except Exception as e:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    if file_size == 0:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        df, worksheets, selected_ws = await asyncio.to_thread(parse_file, filepath, worksheet)
    except ValueError as e:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise HTTPException(status_code=500, detail=f"Unexpected error parsing file: {str(e)}")

    quality = assess_data_quality(df)
    auto_mapping = auto_map_columns(list(df.columns))

    preview_df = df.head(50)
    preview_rows = []
    for _, row in preview_df.iterrows():
        row_dict = {}
        for col in preview_df.columns:
            val = row[col]
            row_dict[col] = None if val is None or (isinstance(val, float) and str(val) == "nan") else str(val)
        preview_rows.append(row_dict)

    _upload_store[upload_id] = {
        "filepath": filepath,
        "filename": file.filename,
        "file_size": file_size,
        "worksheets": worksheets,
        "selected_worksheet": selected_ws,
    }
    await _save_upload_record(upload_id, file.filename, filepath, file_size, worksheets, selected_ws)

    # Best-effort TTL cleanup
    try:
        await cleanup_expired_uploads()
    except Exception:
        logger.warning("Expired upload cleanup skipped due to error.", exc_info=True)

    return UploadResponse(
        upload_id=upload_id,
        file_info=FileInfo(
            filename=file.filename,
            file_size=file_size,
            row_count=len(df),
            column_count=len(df.columns),
            columns=list(df.columns),
            worksheets=worksheets,
            selected_worksheet=selected_ws,
        ),
        data_quality=DataQualitySummary(**quality),
        preview_rows=preview_rows,
        auto_mapping=auto_mapping,
    )


@router.post("/validate-mapping", response_model=ColumnMappingResponse)
async def validate_mapping(request: ColumnMappingRequest):
    """Validate a column mapping against the uploaded data."""
    upload_info = await resolve_upload_info(request.upload_id)
    if not upload_info:
        raise HTTPException(status_code=404, detail="Upload not found. Please re-upload the file.")

    try:
        df, _, _ = await asyncio.to_thread(
            parse_file,
            upload_info["filepath"],
            request.selected_worksheet or upload_info["selected_worksheet"],
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to re-read file: {str(e)}")

    warnings = validate_column_mapping(df, request.mapping, request.units)
    has_accel = all(
        f in request.mapping and request.mapping[f] in df.columns
        for f in ["accel_x", "accel_y", "accel_z"]
    )
    has_any_sensor = has_accel or ("speed" in request.mapping and request.mapping["speed"] in df.columns)
    ready = has_any_sensor and len([w for w in warnings if "does not exist" in w]) == 0

    if not has_any_sensor:
        warnings.append("At least accelerometer (3-axis) or speed data is required for analysis.")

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
    upload_info = await resolve_upload_info(upload_id)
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
    upload_info = await resolve_upload_info(upload_id)
    if not upload_info:
        raise HTTPException(status_code=404, detail="Upload not found.")

    try:
        df, _, _ = await asyncio.to_thread(parse_file, upload_info["filepath"], worksheet)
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
            row_dict[col] = None if val is None or (isinstance(val, float) and str(val) == "nan") else str(val)
        preview_rows.append(row_dict)

    return {
        "columns": list(df.columns),
        "row_count": len(df),
        "data_quality": quality,
        "preview_rows": preview_rows,
        "auto_mapping": auto_mapping,
    }


@router.get("/registry")
async def list_uploads():
    """List persisted upload metadata (non-sensitive summary)."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT upload_id, filename, file_size, selected_worksheet, status, created_at, expires_at FROM uploads ORDER BY created_at DESC LIMIT 50"
        )
        rows = [dict(r) for r in await cursor.fetchall()]
        return {"uploads": rows, "total": len(rows)}
    finally:
        await db.close()


def get_upload_store():
    """Expose upload store cache for backward compatibility."""
    return _upload_store
