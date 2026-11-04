"""
RIDERGUARD File Ingestion Service
Handles parsing of Excel and CSV files with validation and data quality assessment.
Does not execute macros, formulas, or arbitrary content from uploaded files.
"""
import pandas as pd
import numpy as np
import os
import uuid
from typing import Dict, List, Optional, Tuple, Any
from app.core.config import settings


# Known column name variations mapped to canonical field names.
# Ambiguous names are NOT auto-mapped — the user must confirm those manually.
COLUMN_NAME_MAP: Dict[str, str] = {
    # Timestamp
    "timestamp": "timestamp",
    "time": "timestamp",
    "datetime": "timestamp",
    "date_time": "timestamp",
    "time_stamp": "timestamp",
    "t": "timestamp",
    "epoch": "timestamp",
    # Speed
    "speed": "speed",
    "speed_kmh": "speed",
    "speed_km_h": "speed",
    "velocity": "speed",
    "spd": "speed",
    "speed_ms": "speed",
    # Accelerometer
    "accel_x": "accel_x",
    "acc_x": "accel_x",
    "ax": "accel_x",
    "accelerometer_x": "accel_x",
    "acceleration_x": "accel_x",
    "accelx": "accel_x",
    "accel_y": "accel_y",
    "acc_y": "accel_y",
    "ay": "accel_y",
    "accelerometer_y": "accel_y",
    "acceleration_y": "accel_y",
    "accely": "accel_y",
    "accel_z": "accel_z",
    "acc_z": "accel_z",
    "az": "accel_z",
    "accelerometer_z": "accel_z",
    "acceleration_z": "accel_z",
    "accelz": "accel_z",
    # Gyroscope
    "gyro_x": "gyro_x",
    "gx": "gyro_x",
    "gyroscope_x": "gyro_x",
    "gyrox": "gyro_x",
    "gyro_y": "gyro_y",
    "gy": "gyro_y",
    "gyroscope_y": "gyro_y",
    "gyroy": "gyro_y",
    "gyro_z": "gyro_z",
    "gz": "gyro_z",
    "gyroscope_z": "gyro_z",
    "gyroz": "gyro_z",
    # GPS
    "latitude": "gps_lat",
    "lat": "gps_lat",
    "gps_lat": "gps_lat",
    "gps_latitude": "gps_lat",
    "longitude": "gps_lon",
    "lon": "gps_lon",
    "lng": "gps_lon",
    "gps_lon": "gps_lon",
    "gps_longitude": "gps_lon",
    "altitude": "gps_alt",
    "alt": "gps_alt",
    "gps_alt": "gps_alt",
    "gps_altitude": "gps_alt",
    # Labels
    "label": "label",
    "crash": "label",
    "accident": "label",
    "event_label": "label",
    "is_crash": "label",
    "is_accident": "label",
    "crash_label": "label",
    # Braking
    "braking": "braking",
    "sudden_braking": "braking",
    "brake": "braking",
    "hard_brake": "braking",
    # IDs
    "rider_id": "rider_id",
    "rider": "rider_id",
    "user_id": "rider_id",
    "trip_id": "trip_id",
    "trip": "trip_id",
    "session_id": "trip_id",
}


def parse_file(
    filepath: str,
    worksheet: Optional[str] = None,
) -> Tuple[pd.DataFrame, List[str], str]:
    """
    Parse an uploaded Excel or CSV file into a DataFrame.
    Returns (dataframe, worksheet_names, selected_worksheet).
    Raises ValueError for unsupported/corrupt/empty files.
    """
    ext = os.path.splitext(filepath)[1].lower()
    worksheets = []
    selected_ws = ""

    if ext == ".csv":
        import csv
        try:
            with open(filepath, "r", encoding="utf-8-sig", errors="replace") as f:
                header_line = f.readline()
            if header_line.strip():
                header_cols = next(csv.reader([header_line]))
                cleaned_headers = [c.strip() for c in header_cols]
                seen = set()
                dupes = [c for c in cleaned_headers if c in seen or seen.add(c)]
                if dupes:
                    raise ValueError(f"Duplicate column names detected: {dupes}. Please rename them.")
        except ValueError:
            raise
        except Exception:
            pass

        try:
            df = pd.read_csv(filepath, dtype=str, na_values=["", "NA", "N/A", "null", "NULL", "NaN"])
        except Exception as e:
            raise ValueError(f"Failed to parse CSV file: {str(e)}")
        worksheets = ["Sheet1"]
        selected_ws = "Sheet1"

    elif ext in (".xlsx", ".xls"):
        try:
            xls = pd.ExcelFile(filepath, engine="openpyxl" if ext == ".xlsx" else None)
            worksheets = xls.sheet_names
            if worksheet and worksheet in worksheets:
                selected_ws = worksheet
            elif worksheets:
                selected_ws = worksheets[0]
            else:
                raise ValueError("Workbook contains no worksheets.")

            header_df = pd.read_excel(xls, sheet_name=selected_ws, header=None, nrows=1)
            if not header_df.empty:
                raw_headers = [str(c).strip() for c in header_df.iloc[0].tolist()]
                seen = set()
                dupes = [c for c in raw_headers if c in seen or seen.add(c)]
                if dupes:
                    raise ValueError(f"Duplicate column names detected: {dupes}. Please rename them.")

            df = pd.read_excel(
                xls,
                sheet_name=selected_ws,
                dtype=str,
                na_values=["", "NA", "N/A", "null", "NULL", "NaN"],
            )
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Failed to parse Excel file: {str(e)}")
    else:
        raise ValueError(f"Unsupported file format: {ext}. Accepted: .xlsx, .xls, .csv")

    if df.empty or (df.shape[0] == 0 and df.shape[1] == 0):
        raise ValueError("The uploaded file is empty or contains no data rows.")

    if df.shape[0] > settings.MAX_ROW_COUNT:
        raise ValueError(
            f"File contains {df.shape[0]:,} rows, exceeding the limit of "
            f"{settings.MAX_ROW_COUNT:,}. Please reduce the dataset."
        )

    # Strip whitespace from column names
    df.columns = [str(c).strip() for c in df.columns]

    # Detect duplicate columns
    dupes = df.columns[df.columns.duplicated()].tolist()
    if dupes:
        raise ValueError(f"Duplicate column names detected: {dupes}. Please rename them.")

    return df, worksheets, selected_ws


def auto_map_columns(columns: List[str]) -> Dict[str, str]:
    """
    Attempt to auto-map spreadsheet column names to canonical fields.
    Only maps unambiguous matches. Returns {canonical_field: spreadsheet_column}.
    """
    mapping = {}
    used_canonical = set()

    for col in columns:
        normalized = col.strip().lower().replace(" ", "_").replace("-", "_")
        if normalized in COLUMN_NAME_MAP:
            canonical = COLUMN_NAME_MAP[normalized]
            if canonical not in used_canonical:
                mapping[canonical] = col
                used_canonical.add(canonical)

    return mapping


def assess_data_quality(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Assess the data quality of a parsed DataFrame.
    Returns a dict with quality metrics and warnings.
    """
    warnings = []
    total_rows = len(df)
    total_cols = len(df.columns)

    # Missing values per column
    missing_counts = {}
    for col in df.columns:
        n_missing = df[col].isna().sum()
        if n_missing > 0:
            missing_counts[col] = int(n_missing)

    # Duplicate rows
    dup_count = int(df.duplicated().sum())
    if dup_count > 0:
        warnings.append(f"{dup_count} duplicate rows detected.")

    # Detect data types
    detected_types = {}
    for col in df.columns:
        non_null = df[col].dropna()
        if len(non_null) == 0:
            detected_types[col] = "empty"
            warnings.append(f"Column '{col}' has no values.")
            continue

        # Try numeric
        numeric_vals = pd.to_numeric(non_null, errors="coerce")
        numeric_ratio = numeric_vals.notna().sum() / len(non_null)

        if numeric_ratio > 0.9:
            detected_types[col] = "numeric"
        else:
            # Try datetime
            try:
                dt_vals = pd.to_datetime(non_null, errors="coerce", format="mixed")
                dt_ratio = dt_vals.notna().sum() / len(non_null)
                if dt_ratio > 0.8:
                    detected_types[col] = "datetime"
                else:
                    detected_types[col] = "text"
            except Exception:
                detected_types[col] = "text"

    # Constant columns
    constant_cols = []
    for col in df.columns:
        non_null = df[col].dropna()
        if len(non_null) > 0 and non_null.nunique() <= 1:
            constant_cols.append(col)
            warnings.append(f"Column '{col}' has constant values — may not be informative.")

    # Timestamp issues
    timestamp_issues = []

    # GPS issues
    gps_issues = []

    # Sampling interval (will be computed later when timestamp column is known)
    sampling_stats = None

    if total_rows < 10:
        warnings.append("Very few data rows — analysis results may be unreliable.")

    return {
        "total_rows": total_rows,
        "total_columns": total_cols,
        "missing_value_counts": missing_counts,
        "duplicate_rows": dup_count,
        "constant_columns": constant_cols,
        "detected_types": detected_types,
        "warnings": warnings,
        "timestamp_issues": timestamp_issues,
        "gps_issues": gps_issues,
        "sampling_interval_stats": sampling_stats,
    }


def validate_column_mapping(
    df: pd.DataFrame,
    mapping: Dict[str, str],
    units: Dict[str, str],
) -> List[str]:
    """
    Validate a column mapping and return warnings.
    Checks that mapped columns exist and contain plausible data for their role.
    """
    warnings = []

    for canonical, col_name in mapping.items():
        if col_name not in df.columns:
            warnings.append(f"Mapped column '{col_name}' for '{canonical}' does not exist in the data.")
            continue

        non_null = df[col_name].dropna()
        if len(non_null) == 0:
            warnings.append(f"Column '{col_name}' mapped to '{canonical}' contains no values.")
            continue

        # Check numeric fields
        numeric_fields = [
            "speed", "accel_x", "accel_y", "accel_z",
            "gyro_x", "gyro_y", "gyro_z",
            "gps_lat", "gps_lon", "gps_alt",
        ]
        if canonical in numeric_fields:
            numeric_vals = pd.to_numeric(non_null, errors="coerce")
            non_numeric_count = numeric_vals.isna().sum()
            if non_numeric_count > len(non_null) * 0.1:
                warnings.append(
                    f"Column '{col_name}' mapped to '{canonical}' contains "
                    f"{non_numeric_count} non-numeric values."
                )

        # GPS range checks
        if canonical == "gps_lat":
            numeric_vals = pd.to_numeric(non_null, errors="coerce").dropna()
            if len(numeric_vals) > 0:
                if numeric_vals.min() < -90 or numeric_vals.max() > 90:
                    warnings.append(
                        f"GPS latitude values in '{col_name}' are outside [-90, 90] range."
                    )

        if canonical == "gps_lon":
            numeric_vals = pd.to_numeric(non_null, errors="coerce").dropna()
            if len(numeric_vals) > 0:
                if numeric_vals.min() < -180 or numeric_vals.max() > 180:
                    warnings.append(
                        f"GPS longitude values in '{col_name}' are outside [-180, 180] range."
                    )

    return warnings
