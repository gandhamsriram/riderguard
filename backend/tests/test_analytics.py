"""
RIDERGUARD Backend Tests
Tests for file processing, analytics, accident detection, scoring, and emergency workflow.
"""
import pytest
import numpy as np
import pandas as pd
import os
import sys
import json
import uuid
import tempfile
from datetime import datetime, timedelta

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.file_ingestion import parse_file, auto_map_columns, assess_data_quality, validate_column_mapping
from app.analytics.feature_engineering import (
    normalize_to_canonical, compute_accel_magnitude, compute_gyro_magnitude,
    extract_features,
)
from app.analytics.event_detection import detect_events
from app.analytics.accident_detection import detect_accidents
from app.analytics.scoring import calculate_safety_score
from app.analytics.pipeline import run_analysis
from app.services.synthetic_data import generate_synthetic_dataset
from app.schemas.models import EventCategory, EventSeverity


# ── Helpers ──────────────────────────────────────────────────────────

def _create_csv(data: dict, filepath: str):
    df = pd.DataFrame(data)
    df.to_csv(filepath, index=False)
    return filepath


def _create_xlsx(data: dict, filepath: str, sheet_name="Sheet1"):
    df = pd.DataFrame(data)
    df.to_excel(filepath, index=False, sheet_name=sheet_name)
    return filepath


def _make_steady_data(n=100):
    """Create steady riding data (low risk)."""
    rng = np.random.RandomState(0)
    return {
        "timestamp": [(datetime(2024, 1, 1) + timedelta(seconds=i * 0.1)).isoformat() for i in range(n)],
        "accel_x": rng.normal(0.0, 0.02, n).round(4),
        "accel_y": rng.normal(0.0, 0.02, n).round(4),
        "accel_z": rng.normal(1.0, 0.02, n).round(4),
        "gyro_x": rng.normal(0, 2, n).round(2),
        "gyro_y": rng.normal(0, 2, n).round(2),
        "gyro_z": rng.normal(0, 3, n).round(2),
        "speed": rng.normal(40, 0.2, n).round(1),
    }


def _make_crash_data(n=100):
    """Create data with a crash-like event in the middle."""
    rng = np.random.RandomState(1)
    data = _make_steady_data(n)
    # Insert crash-like readings at indices 50-52
    for i in range(50, 53):
        data["accel_x"][i] = 5.0 + rng.normal(0, 0.5)
        data["accel_y"][i] = 4.0 + rng.normal(0, 0.5)
        data["accel_z"][i] = 6.0 + rng.normal(0, 0.5)
        data["gyro_x"][i] = 200 + rng.normal(0, 20)
        data["gyro_y"][i] = 180 + rng.normal(0, 20)
        data["gyro_z"][i] = 250 + rng.normal(0, 30)
        data["speed"][i] = max(0, 5 - i + 50)
    return data


# ── File Processing Tests ────────────────────────────────────────────

class TestFileProcessing:

    def test_valid_csv_upload(self, tmp_path):
        data = _make_steady_data(20)
        filepath = _create_csv(data, str(tmp_path / "test.csv"))
        df, worksheets, ws = parse_file(filepath)
        assert len(df) == 20
        assert "accel_x" in df.columns

    def test_valid_xlsx_upload(self, tmp_path):
        data = _make_steady_data(20)
        filepath = _create_xlsx(data, str(tmp_path / "test.xlsx"))
        df, worksheets, ws = parse_file(filepath)
        assert len(df) == 20
        assert len(worksheets) >= 1

    def test_empty_file(self, tmp_path):
        filepath = str(tmp_path / "empty.csv")
        with open(filepath, "w") as f:
            f.write("")
        with pytest.raises(ValueError, match="empty|no data|No columns"):
            parse_file(filepath)

    def test_invalid_format(self, tmp_path):
        filepath = str(tmp_path / "test.txt")
        with open(filepath, "w") as f:
            f.write("hello")
        with pytest.raises(ValueError, match="Unsupported"):
            parse_file(filepath)

    def test_missing_columns_warning(self):
        mapping = {"accel_x": "nonexistent_col"}
        df = pd.DataFrame({"real_col": [1, 2, 3]})
        warnings = validate_column_mapping(df, mapping, {})
        assert any("does not exist" in w for w in warnings)

    def test_auto_map_standard_names(self):
        columns = ["timestamp", "accel_x", "accel_y", "accel_z", "speed", "latitude", "longitude"]
        mapping = auto_map_columns(columns)
        assert mapping["timestamp"] == "timestamp"
        assert mapping["accel_x"] == "accel_x"
        assert mapping["gps_lat"] == "latitude"

    def test_auto_map_variations(self):
        columns = ["time", "ax", "ay", "az", "lat", "lon"]
        mapping = auto_map_columns(columns)
        assert mapping.get("timestamp") == "time"
        assert mapping.get("accel_x") == "ax"

    def test_data_quality_assessment(self):
        data = _make_steady_data(50)
        df = pd.DataFrame(data)
        df.loc[0, "accel_x"] = None
        quality = assess_data_quality(df)
        assert quality["total_rows"] == 50
        assert "accel_x" in quality["missing_value_counts"]

    def test_invalid_gps_warning(self):
        mapping = {"gps_lat": "lat", "gps_lon": "lon"}
        df = pd.DataFrame({"lat": [999.0, 10.0], "lon": [77.0, -999.0]})
        warnings = validate_column_mapping(df, mapping, {})
        assert any("outside" in w for w in warnings)

    def test_duplicate_column_detection(self, tmp_path):
        filepath = str(tmp_path / "dup.csv")
        with open(filepath, "w") as f:
            f.write("a,a,b\n1,2,3\n")
        with pytest.raises(ValueError, match="Duplicate"):
            parse_file(filepath)

    def test_nonnumeric_sensor_warning(self):
        mapping = {"accel_x": "ax"}
        df = pd.DataFrame({"ax": ["abc", "def", "1.0"]})
        warnings = validate_column_mapping(df, mapping, {})
        assert any("non-numeric" in w for w in warnings)

    def test_worksheet_selection(self, tmp_path):
        filepath = str(tmp_path / "multi.xlsx")
        with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
            pd.DataFrame({"a": [1]}).to_excel(writer, sheet_name="First", index=False)
            pd.DataFrame({"b": [2]}).to_excel(writer, sheet_name="Second", index=False)
        df, worksheets, ws = parse_file(filepath, "Second")
        assert ws == "Second"
        assert "b" in df.columns


# ── Feature Engineering Tests ────────────────────────────────────────

class TestFeatureEngineering:

    def test_accel_magnitude_calculation(self):
        df = pd.DataFrame({
            "accel_x": [3.0, 0.0, 1.0],
            "accel_y": [4.0, 0.0, 0.0],
            "accel_z": [0.0, 1.0, 0.0],
        })
        mag = compute_accel_magnitude(df)
        assert abs(mag.iloc[0] - 5.0) < 0.001  # 3-4-5 triangle
        assert abs(mag.iloc[1] - 1.0) < 0.001  # pure gravity
        assert abs(mag.iloc[2] - 1.0) < 0.001

    def test_gyro_magnitude_calculation(self):
        df = pd.DataFrame({
            "gyro_x": [30.0],
            "gyro_y": [40.0],
            "gyro_z": [0.0],
        })
        mag = compute_gyro_magnitude(df)
        assert abs(mag.iloc[0] - 50.0) < 0.001

    def test_gravity_included_in_magnitude(self):
        """Verify that resting accelerometer (~1g on z) gives magnitude ~1g."""
        df = pd.DataFrame({
            "accel_x": [0.0],
            "accel_y": [0.0],
            "accel_z": [1.0],
        })
        mag = compute_accel_magnitude(df)
        assert abs(mag.iloc[0] - 1.0) < 0.001

    def test_unit_normalization_ms2_to_g(self):
        df = pd.DataFrame({
            "ax": [9.80665],  # 1g in m/s²
            "ay": [0.0],
            "az": [0.0],
        })
        mapping = {"accel_x": "ax", "accel_y": "ay", "accel_z": "az"}
        canonical = normalize_to_canonical(df, mapping, {"accel": "m/s2"})
        assert abs(canonical["accel_x"].iloc[0] - 1.0) < 0.01

    def test_unit_normalization_rps_to_dps(self):
        df = pd.DataFrame({
            "gx": [np.pi],  # π rad/s = 180 deg/s
            "gy": [0.0],
            "gz": [0.0],
        })
        mapping = {"gyro_x": "gx", "gyro_y": "gy", "gyro_z": "gz"}
        canonical = normalize_to_canonical(df, mapping, {"gyro": "rad/s"})
        assert abs(canonical["gyro_x"].iloc[0] - 180.0) < 0.1

    def test_feature_extraction_completeness(self):
        data = _make_steady_data(50)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g", "gyro": "deg/s"})
        result = extract_features(canonical)
        features = result["features"]
        assert features["has_accel"] is True
        assert features["has_gyro"] is True
        assert features["has_speed"] is True
        assert "accel_mean" in features
        assert "gyro_mean" in features

    def test_missing_signal_handling(self):
        df = pd.DataFrame({
            "timestamp": ["2024-01-01 00:00:00"],
            "speed": [40.0],
        })
        mapping = {"timestamp": "timestamp", "speed": "speed"}
        canonical = normalize_to_canonical(df, mapping, {})
        result = extract_features(canonical)
        assert result["features"]["has_accel"] is False
        assert result["features"]["has_gyro"] is False
        assert result["features"]["has_speed"] is True


# ── Event Detection Tests ────────────────────────────────────────────

class TestEventDetection:

    def test_no_events_in_steady_data(self):
        data = _make_steady_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g", "gyro": "deg/s"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        # Steady data should produce few or no high-severity events
        high_sev = [e for e in events if e.severity in (EventSeverity.HIGH, EventSeverity.CRITICAL)]
        assert len(high_sev) == 0

    def test_crash_event_detected(self):
        data = _make_crash_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g", "gyro": "deg/s"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        crash_events = [e for e in events if e.category == EventCategory.POSSIBLE_CRASH]
        assert len(crash_events) > 0

    def test_isolated_sensor_spike(self):
        """A single high reading should be flagged but severity should be documented."""
        data = _make_steady_data(100)
        data["accel_x"][50] = 10.0  # Single spike
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        # Should detect something at or near row 50
        events_near_50 = [e for e in events if abs(e.row_index - 50) <= 2]
        assert len(events_near_50) > 0

    def test_missing_speed_no_speed_events(self):
        """Without speed data, no speed anomaly events should be generated."""
        data = _make_steady_data(50)
        del data["speed"]
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        speed_events = [e for e in events if e.category == EventCategory.SPEED_ANOMALY]
        assert len(speed_events) == 0


# ── Accident Detection Tests ────────────────────────────────────────

class TestAccidentDetection:

    def test_no_accident_in_steady_data(self):
        data = _make_steady_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        accident = detect_accidents(result["enriched_df"], result["features"], events)
        assert accident.detected is False
        assert accident.emergency_criteria_met is False

    def test_crash_detected_in_crash_data(self):
        data = _make_crash_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        accident = detect_accidents(result["enriched_df"], result["features"], events)
        assert accident.detected is True

    def test_accident_separate_from_score(self):
        """A high safety score should NOT suppress a crash-like event."""
        data = _make_steady_data(200)
        # Add ONE crash event in an otherwise perfect dataset
        data["accel_x"][100] = 10.0
        data["accel_y"][100] = 8.0
        data["accel_z"][100] = 12.0
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])

        score, _, _, _ = calculate_safety_score(result["features"], events, 200)
        accident = detect_accidents(result["enriched_df"], result["features"], events)

        # Score should still be reasonably high (one event in 200 samples)
        # But accident should still be detected
        assert accident.detected is True

    def test_insufficient_evidence(self):
        """A moderate acceleration should not trigger crash detection."""
        data = _make_steady_data(100)
        # Add moderate (not crash-level) reading
        data["accel_x"][50] = 2.0  # Below crash threshold
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        accident = detect_accidents(result["enriched_df"], result["features"], events)
        # Not enough for crash
        assert accident.emergency_criteria_met is False


# ── Scoring Tests ────────────────────────────────────────────────────

class TestScoring:

    def test_safe_data_high_score(self):
        data = _make_steady_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        score, breakdown, risk_class, verdict = calculate_safety_score(
            result["features"], events, 100
        )
        assert score >= 70  # Should be relatively high

    def test_crash_data_lower_score(self):
        data = _make_crash_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        score, _, _, _ = calculate_safety_score(result["features"], events, 100)
        assert score < 80  # Should be penalized

    def test_reproducibility(self):
        """Same input + config should give same score."""
        data = _make_steady_data(100)
        results = []
        for _ in range(3):
            df = pd.DataFrame(data)
            mapping = {
                "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
                "accel_z": "accel_z",
            }
            canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
            result = extract_features(canonical)
            events = detect_events(result["enriched_df"], result["features"])
            score, _, _, _ = calculate_safety_score(result["features"], events, 100)
            results.append(score)
        assert results[0] == results[1] == results[2]

    def test_missing_signal_category_unavailable(self):
        """Categories without data should be marked unavailable."""
        df = pd.DataFrame({
            "timestamp": ["2024-01-01 00:00:00"] * 50,
            "speed": [40.0] * 50,
        })
        mapping = {"timestamp": "timestamp", "speed": "speed"}
        canonical = normalize_to_canonical(df, mapping, {})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        _, breakdown, _, _ = calculate_safety_score(result["features"], events, 50)
        # Accelerometer-dependent categories should be unavailable
        accel_cats = [b for b in breakdown if b.category in ("Sudden Braking", "Acceleration Anomalies")]
        for cat in accel_cats:
            assert cat.available is False


# ── Pipeline Tests ───────────────────────────────────────────────────

class TestPipeline:

    def test_full_pipeline_steady(self, tmp_path):
        data = _make_steady_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        result = run_analysis(df, mapping, {"accel": "g", "gyro": "deg/s", "speed": "km/h"},
                              "test.csv")
        assert result.status == "completed"
        assert result.safety_score > 0
        assert result.risk_classification is not None
        assert len(result.time_series) > 0

    def test_full_pipeline_crash(self, tmp_path):
        data = _make_crash_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z", "speed": "speed",
        }
        result = run_analysis(df, mapping, {"accel": "g"}, "crash_test.csv")
        assert result.accident_detection.detected is True
        assert len(result.crash_events) > 0

    def test_synthetic_data_pipeline(self):
        """The synthetic demo dataset should pass through the full pipeline."""
        df = generate_synthetic_dataset(duration_minutes=2, seed=42)
        mapping = auto_map_columns(list(df.columns))
        result = run_analysis(df, mapping, {"accel": "g", "gyro": "deg/s", "speed": "km/h"},
                              "riderguard_synthetic_demo.xlsx", is_synthetic=True)
        assert result.status == "completed"
        assert result.is_synthetic is True
        assert result.safety_score >= 0
        assert result.safety_score <= 100


# ── Emergency Workflow Tests ─────────────────────────────────────────

class TestEmergencyWorkflow:

    def test_no_accident_no_emergency(self):
        data = _make_steady_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        accident = detect_accidents(result["enriched_df"], result["features"], events)
        assert accident.emergency_criteria_met is False

    def test_crash_triggers_emergency_criteria(self):
        data = _make_crash_data(100)
        df = pd.DataFrame(data)
        mapping = {
            "timestamp": "timestamp", "accel_x": "accel_x", "accel_y": "accel_y",
            "accel_z": "accel_z", "gyro_x": "gyro_x", "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
        }
        canonical = normalize_to_canonical(df, mapping, {"accel": "g"})
        result = extract_features(canonical)
        events = detect_events(result["enriched_df"], result["features"])
        accident = detect_accidents(result["enriched_df"], result["features"], events)
        assert accident.emergency_criteria_met is True

    def test_disclaimer_always_present(self):
        from app.schemas.models import AccidentDetectionResult
        result = AccidentDetectionResult(detected=False)
        assert "false positives" in result.disclaimer.lower() or "prototype" in result.disclaimer.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
