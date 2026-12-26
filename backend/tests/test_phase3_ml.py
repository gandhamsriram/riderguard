"""
Phase 3 unit & integration tests:
  - ML feature extraction & missing channel handling
  - Random Forest & Isolation Forest predictions
  - Hybrid accident decision engine (never overrides rule-based safety evidence)
  - Explainable AI breakdown
  - ModelManager missing/corrupted fallback
  - Full pipeline integration with Phase 3 ML results
"""
import json
import os
import tempfile
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from app.ml.feature_extractor import (
    ML_FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    extract_window_features,
    extract_sliding_windows,
    validate_feature_matrix,
)
from app.ml.model_manager import ModelManager, model_manager
from app.ml.inference import run_ml_analysis, _verify_post_impact_inactivity
from app.analytics.pipeline import run_analysis
from app.schemas.models import (
    DetectedEvent,
    EventCategory,
    EventSeverity,
    AccidentDetectionResult,
)
from app.services.synthetic_data import generate_synthetic_dataset


class TestMLFeatureExtraction:
    def test_window_features_complete(self):
        n = 25
        base = datetime(2026, 1, 1, 8, 0, 0)
        df = pd.DataFrame({
            "timestamp": [base + timedelta(seconds=0.1 * i) for i in range(n)],
            "accel_x": np.random.normal(0, 0.2, n),
            "accel_y": np.random.normal(0, 0.1, n),
            "accel_z": np.random.normal(1.0, 0.1, n),
            "gyro_x": np.random.normal(0, 5, n),
            "gyro_y": np.random.normal(0, 5, n),
            "gyro_z": np.random.normal(0, 5, n),
            "speed": np.linspace(40, 30, n),
        })
        feats = extract_window_features(df, sampling_hz=10.0)
        assert list(feats.keys()) == ML_FEATURE_NAMES
        assert all(np.isfinite(v) for v in feats.values())
        assert feats["accel_rms"] > 0.5
        assert feats["fft_spectral_energy"] >= 0.0

    def test_missing_channels_handled_gracefully(self):
        df = pd.DataFrame({
            "accel_x": [0.0, 0.1, 0.2, 0.1, 0.0],
            "accel_y": [0.0] * 5,
            "accel_z": [1.0] * 5,
        })
        feats = extract_window_features(df, sampling_hz=10.0)
        assert feats["gyro_mean"] == 0.0
        assert feats["speed_mean"] == 0.0
        assert feats["accel_gyro_corr"] == 0.0
        assert all(np.isfinite(v) for v in feats.values())

    def test_sliding_windows_validation(self):
        df = generate_synthetic_dataset(duration_minutes=0.25, sampling_rate_hz=10.0, scenario="safe", seed=1)
        df["row_index"] = range(len(df))
        X, meta = extract_sliding_windows(df, window_seconds=2.0, stride_seconds=1.0, sampling_hz=10.0)
        val = validate_feature_matrix(X)
        assert val["valid"] is True
        assert val["feature_count"] == len(ML_FEATURE_NAMES)
        assert len(meta) == len(X)


class TestModelManagerFallback:
    def test_missing_model_falls_back_to_rule_based(self):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ModelManager(model_dir=tmp)
            status = mm.get_status()
            assert status["status"] == "fallback_rule_based"
            assert status["active_method"] == "rule_based"
            assert status["rf_loaded"] is False
            assert status["isolation_forest_loaded"] is False

    def test_corrupted_metadata_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "model_metadata.json"), "w", encoding="utf-8") as f:
                f.write("{not valid json")
            mm = ModelManager(model_dir=tmp)
            status = mm.get_status()
            assert status["status"] == "fallback_rule_based"
            assert status["load_warning"] is not None

    def test_schema_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "model_metadata.json"), "w", encoding="utf-8") as f:
                json.dump({"schema_version": "0.0", "feature_names": ["wrong"]}, f)
            mm = ModelManager(model_dir=tmp)
            status = mm.get_status()
            assert status["status"] == "fallback_rule_based"
            assert "mismatch" in (status["load_warning"] or "").lower()


class TestHybridInferenceAndExplainability:
    def test_post_impact_inactivity_detection(self):
        df = pd.DataFrame({
            "row_index": range(30),
            "speed": [50.0] * 5 + [0.0] * 25,
            "gyro_magnitude": [60.0] * 5 + [1.5] * 25,
        })
        check = _verify_post_impact_inactivity(df, row_index=4, lookahead_samples=15)
        assert check["checked"] is True
        assert check["inactivity_detected"] is True

    def test_rule_based_crash_never_overridden(self):
        df = generate_synthetic_dataset(duration_minutes=0.5, sampling_rate_hz=10.0, scenario="safe", seed=9)
        df["row_index"] = range(len(df))
        ev = DetectedEvent(
            id="ev-crit",
            timestamp=str(df["timestamp"].iloc[10]),
            row_index=10,
            category=EventCategory.POSSIBLE_CRASH,
            severity=EventSeverity.CRITICAL,
            magnitude=9.2,
            description="Synthetic critical spike",
            detection_method="rule_based_threshold",
            supporting_data={},
        )
        acc_res = AccidentDetectionResult(
            detected=True,
            events=[ev],
            severity=EventSeverity.CRITICAL,
            emergency_criteria_met=True,
        )
        model_manager.reload()
        ml_out = run_ml_analysis(df, [ev], acc_res, 25.0, "high_risk", [])
        hy = ml_out["hybrid_assessment"]
        assert hy["rule_based_critical"] is True
        assert hy["assessment"] in ("possible_crash", "high_confidence_suspected_crash")
        assert hy["emergency_recommended"] is True

    def test_pipeline_attaches_ml_analysis_and_explanations(self):
        model_manager.reload()
        df = generate_synthetic_dataset(duration_minutes=0.75, sampling_rate_hz=10.0, scenario="crash", seed=17)
        mapping = {
            "timestamp": "timestamp",
            "accel_x": "accel_x",
            "accel_y": "accel_y",
            "accel_z": "accel_z",
            "gyro_x": "gyro_x",
            "gyro_y": "gyro_y",
            "gyro_z": "gyro_z",
            "speed": "speed",
            "gps_lat": "latitude",
            "gps_lon": "longitude",
        }
        res = run_analysis(df, mapping, {"accel": "g", "gyro": "deg/s", "speed": "km/h"}, "p3_crash.xlsx", is_synthetic=True)
        assert res.ml_analysis is not None
        assert res.ml_analysis["model_status"]["status"] in ("ready", "fallback_rule_based")
        assert "behavior_report" in res.ml_analysis
        assert "hybrid_assessment" in res.ml_analysis
        assert len(res.ml_analysis["behavior_report"]["recommendations"]) >= 1
        if res.events:
            assert "ml_explain" in res.events[0].supporting_data
