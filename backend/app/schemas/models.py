"""
RIDERGUARD Schemas - Pydantic models for API request/response validation.
"""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from enum import Enum


# ── Enums ─────────────────────────────────────────────────────────────

class RiskClassification(str, Enum):
    LOWER = "lower_risk"
    MODERATE = "moderate_risk"
    ELEVATED = "elevated_risk"
    HIGH = "high_risk"
    INSUFFICIENT = "insufficient_data"


class EventCategory(str, Enum):
    SUDDEN_BRAKING = "sudden_braking"
    HIGH_ACCELERATION = "high_acceleration"
    ABRUPT_ROTATION = "abrupt_rotation"
    SUSPECTED_IMPACT = "suspected_impact"
    POSSIBLE_CRASH = "possible_crash"
    SPEED_ANOMALY = "speed_anomaly"
    INSTABILITY = "instability"


class EventSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AccelUnit(str, Enum):
    G = "g"
    MS2 = "m/s2"


class GyroUnit(str, Enum):
    DPS = "deg/s"
    RPS = "rad/s"


class SpeedUnit(str, Enum):
    KMH = "km/h"
    MS = "m/s"


# ── Upload & Preview ─────────────────────────────────────────────────

class FileInfo(BaseModel):
    filename: str
    file_size: int
    row_count: int
    column_count: int
    columns: List[str]
    worksheets: List[str] = []
    selected_worksheet: Optional[str] = None


class DataQualitySummary(BaseModel):
    total_rows: int
    total_columns: int
    missing_value_counts: Dict[str, int] = {}
    duplicate_rows: int = 0
    constant_columns: List[str] = []
    detected_types: Dict[str, str] = {}
    warnings: List[str] = []
    timestamp_issues: List[str] = []
    gps_issues: List[str] = []
    sampling_interval_stats: Optional[Dict[str, Any]] = None


class UploadResponse(BaseModel):
    upload_id: str
    file_info: FileInfo
    data_quality: DataQualitySummary
    preview_rows: List[Dict[str, Any]]
    auto_mapping: Dict[str, str] = {}


# ── Column Mapping ───────────────────────────────────────────────────

class ColumnMappingRequest(BaseModel):
    upload_id: str
    mapping: Dict[str, str]  # canonical_field -> spreadsheet_column
    units: Dict[str, str] = {}  # canonical_field -> unit string
    selected_worksheet: Optional[str] = None


class ColumnMappingResponse(BaseModel):
    upload_id: str
    mapping: Dict[str, str]
    units: Dict[str, str]
    validation_warnings: List[str] = []
    ready_for_analysis: bool


# ── Analysis ─────────────────────────────────────────────────────────

class AnalysisRequest(BaseModel):
    upload_id: str
    column_mapping: Dict[str, str]
    units: Dict[str, str] = {}
    selected_worksheet: Optional[str] = None
    rider_id: Optional[str] = None
    vehicle_id: Optional[str] = None


class ScoreBreakdownItem(BaseModel):
    category: str
    score: float = Field(ge=0, le=100)
    weight: float
    weighted_score: float
    available: bool = True
    description: str = ""


class DetectedEvent(BaseModel):
    id: str
    timestamp: Optional[str] = None
    row_index: int
    category: EventCategory
    severity: EventSeverity
    magnitude: Optional[float] = None
    description: str
    detection_method: str
    supporting_data: Dict[str, Any] = {}


class AccidentDetectionResult(BaseModel):
    detected: bool
    events: List[DetectedEvent] = []
    severity: Optional[EventSeverity] = None
    evidence_summary: str = ""
    detection_method: str = "rule_based"
    emergency_criteria_met: bool = False
    disclaimer: str = (
        "This is a prototype detection system. Automated detection can produce "
        "false positives and false negatives. This system must not replace "
        "emergency services or validated safety equipment."
    )


class GPSPoint(BaseModel):
    lat: float
    lon: float
    timestamp: Optional[str] = None
    row_index: Optional[int] = None
    event_id: Optional[str] = None


class TimeSeriesPoint(BaseModel):
    timestamp: Optional[str] = None
    row_index: int
    values: Dict[str, Optional[float]]


class AnalysisResult(BaseModel):
    model_config = {"protected_namespaces": ()}
    id: str
    filename: str
    created_at: str
    completed_at: str
    status: str
    safety_score: float
    risk_classification: RiskClassification
    score_breakdown: List[ScoreBreakdownItem]
    events: List[DetectedEvent]
    crash_events: List[DetectedEvent] = []
    accident_detection: AccidentDetectionResult
    verdict: str
    verdict_explanation: str
    data_quality: DataQualitySummary
    column_mapping: Dict[str, str]
    units: Dict[str, str]
    available_signals: List[str]
    missing_signals: List[str]
    time_series: List[TimeSeriesPoint] = []
    gps_points: List[GPSPoint] = []
    analysis_method: str = "rule_based"
    model_version: Optional[str] = None
    config_snapshot: Dict[str, Any] = {}
    is_synthetic: bool = False
    limitations: List[str] = []
    ml_analysis: Optional[Dict[str, Any]] = None
    rider_id: Optional[str] = None
    vehicle_id: Optional[str] = None


# ── History ──────────────────────────────────────────────────────────

class AnalysisSummary(BaseModel):
    model_config = {"protected_namespaces": ()}
    id: str
    filename: str
    created_at: str
    safety_score: Optional[float] = None
    risk_classification: Optional[str] = None
    event_count: int = 0
    crash_event_count: int = 0
    verdict: Optional[str] = None
    status: str
    is_synthetic: bool = False
    analysis_method: str = "rule_based"
    rider_id: Optional[str] = None
    vehicle_id: Optional[str] = None


class HistoryResponse(BaseModel):
    analyses: List[AnalysisSummary]
    total: int


# ── Emergency ────────────────────────────────────────────────────────

class EmergencySimulationRequest(BaseModel):
    analysis_id: str
    event_id: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    notes: Optional[str] = None


class EmergencySimulationResponse(BaseModel):
    id: str
    analysis_id: str
    created_at: str
    severity: Optional[str] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    status: str = "simulated"
    notes: Optional[str] = None
    disclaimer: str = (
        "This is a SIMULATED emergency alert. No actual emergency service, "
        "hospital, or contact has been notified. This prototype does not have "
        "access to real communication services."
    )


# ── Settings ─────────────────────────────────────────────────────────

class SettingsResponse(BaseModel):
    default_accel_unit: str
    default_gyro_unit: str
    default_speed_unit: str
    harsh_braking_threshold_g: float
    high_accel_magnitude_g: float
    abrupt_rotation_threshold_dps: float
    suspected_impact_g: float
    crash_threshold_g: float
    sudden_speed_drop_kmh: float
    weight_braking: float
    weight_accel_anomaly: float
    weight_impact: float
    weight_rotation: float
    weight_stability: float
    weight_speed: float
    weight_data_quality: float
    max_upload_size_mb: int
    max_row_count: int
    emergency_simulation_enabled: bool
    emergency_contact_name: str
    emergency_contact_phone: str


class SettingsUpdateRequest(BaseModel):
    default_accel_unit: Optional[str] = None
    default_gyro_unit: Optional[str] = None
    default_speed_unit: Optional[str] = None
    harsh_braking_threshold_g: Optional[float] = Field(None, gt=0)
    high_accel_magnitude_g: Optional[float] = Field(None, gt=0)
    abrupt_rotation_threshold_dps: Optional[float] = Field(None, gt=0)
    suspected_impact_g: Optional[float] = Field(None, gt=0)
    crash_threshold_g: Optional[float] = Field(None, gt=0)
    sudden_speed_drop_kmh: Optional[float] = Field(None, gt=0)
    weight_braking: Optional[float] = Field(None, ge=0, le=1)
    weight_accel_anomaly: Optional[float] = Field(None, ge=0, le=1)
    weight_impact: Optional[float] = Field(None, ge=0, le=1)
    weight_rotation: Optional[float] = Field(None, ge=0, le=1)
    weight_stability: Optional[float] = Field(None, ge=0, le=1)
    weight_speed: Optional[float] = Field(None, ge=0, le=1)
    weight_data_quality: Optional[float] = Field(None, ge=0, le=1)
    max_upload_size_mb: Optional[int] = Field(None, gt=0)
    max_row_count: Optional[int] = Field(None, gt=0)
    emergency_simulation_enabled: Optional[bool] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
