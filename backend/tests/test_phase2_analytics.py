"""
Phase 2 unit tests: signal processing, DBSCAN GPS risk-zone clustering,
and backward-compatible pipeline integration.
"""
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from app.analytics.signal_processing import (
    apply_gravity_removal,
    estimate_orientation,
    compute_uniform_resampled_stats,
    process_signals,
)
from app.analytics.risk_zones import (
    cluster_risk_zones,
    compute_route_distance_km,
    haversine_km,
)
from app.analytics.pipeline import run_analysis
from app.services.synthetic_data import generate_synthetic_dataset


class TestSignalProcessing:
    def test_gravity_removal_preserves_raw(self):
        n = 50
        df = pd.DataFrame({
            "accel_x": np.zeros(n),
            "accel_y": np.zeros(n),
            "accel_z": np.ones(n),
        })
        out, meta = apply_gravity_removal(df)
        assert meta["gravity_removed"] is True
        # Raw z stays ~1g
        assert np.allclose(out["accel_z"], 1.0)
        # Linear z at constant 1g rest should be ~0g
        assert np.allclose(out["linear_accel_z"], 0.0, atol=1e-6)
        assert "linear_accel_magnitude" in out.columns

    def test_orientation_unavailable_without_gyro(self):
        df = pd.DataFrame({
            "accel_x": [0.0, 0.1, 0.0],
            "accel_y": [0.0, 0.0, 0.0],
            "accel_z": [1.0, 1.0, 1.0],
            "time_delta_s": [np.nan, 0.1, 0.1],
        })
        _, meta = estimate_orientation(df)
        assert meta["orientation_estimated"] is False
        assert "gyroscope" in meta["orientation_note"].lower()

    def test_orientation_estimated_with_gyro_and_dt(self):
        n = 30
        df = pd.DataFrame({
            "accel_x": np.zeros(n),
            "accel_y": np.full(n, 0.2),
            "accel_z": np.full(n, 0.98),
            "gyro_x": np.full(n, 5.0),
            "gyro_y": np.zeros(n),
            "gyro_z": np.zeros(n),
            "time_delta_s": [np.nan] + [0.1] * (n - 1),
        })
        out, meta = estimate_orientation(df)
        assert meta["orientation_estimated"] is True
        assert "estimated_roll_deg" in out.columns
        assert "estimated_pitch_deg" in out.columns

    def test_uniform_resampling_stats(self):
        base = datetime(2025, 1, 1, 10, 0, 0)
        # Slightly irregular intervals
        offsets = [0, 0.1, 0.22, 0.31, 0.45, 0.55, 0.68, 0.80, 0.91, 1.05]
        df = pd.DataFrame({
            "timestamp": [base + timedelta(seconds=o) for o in offsets],
            "linear_accel_magnitude": [0.05, 0.1, 0.2, 0.8, 0.3, 0.1, 0.05, 0.04, 0.05, 0.06],
        })
        info = compute_uniform_resampled_stats(df)
        assert info["resampling_applied"] is True
        assert info["target_hz"] > 0
        assert info["resampled_sample_count"] >= 3

    def test_process_signals_handles_missing_values(self):
        base = datetime(2025, 1, 1, 10, 0, 0)
        df = pd.DataFrame({
            "timestamp": [base + timedelta(seconds=0.1 * i) for i in range(15)],
            "accel_x": [0.0, np.nan, 0.1, 0.0, 0.2] * 3,
            "accel_y": [0.0] * 15,
            "accel_z": [1.0] * 15,
            "gyro_x": [0.0] * 15,
            "gyro_y": [0.0] * 15,
            "gyro_z": [0.0] * 15,
            "time_delta_s": [np.nan] + [0.1] * 14,
        })
        out, meta = process_signals(df)
        assert meta["gravity_removed"] is True
        # Original NaN rows remain NaN in raw and processed columns
        assert np.isnan(out.loc[1, "accel_x"])
        assert np.isnan(out.loc[1, "linear_accel_x"])


class TestRiskZones:
    def test_insufficient_gps_returns_empty(self):
        res = cluster_risk_zones([{"lat": 12.97, "lon": 77.59, "analysis_id": "t1", "category": "sudden_braking", "severity": "high"}], min_samples=2)
        assert res["sufficient_data"] is False
        assert res["zones"] == []

    def test_invalid_coordinates_ignored(self):
        res = cluster_risk_zones([
            {"lat": 999.0, "lon": 77.59, "analysis_id": "t1", "category": "sudden_braking", "severity": "high"},
            {"lat": None, "lon": 77.59, "analysis_id": "t2", "category": "sudden_braking", "severity": "high"},
        ], min_samples=2)
        assert res["sufficient_data"] is False
        assert res["total_gps_events"] == 0

    def test_dbscan_clusters_nearby_events(self):
        events = [
            {"lat": 12.97160, "lon": 77.59460, "analysis_id": "trip-1", "category": "sudden_braking", "severity": "high"},
            {"lat": 12.97180, "lon": 77.59475, "analysis_id": "trip-2", "category": "possible_crash", "severity": "critical"},
            # Far away noise point
            {"lat": 13.05000, "lon": 77.70000, "analysis_id": "trip-3", "category": "sudden_braking", "severity": "low"},
        ]
        res = cluster_risk_zones(events, eps_meters=150.0, min_samples=2)
        assert res["sufficient_data"] is True
        assert len(res["zones"]) == 1
        zone = res["zones"][0]
        assert zone["event_count"] == 2
        assert zone["trip_count"] == 2
        assert zone["risk_level"] == "high"
        assert res["noise_events"] == 1

    def test_route_distance_haversine(self):
        pts = [
            {"lat": 12.9716, "lon": 77.5946},
            {"lat": 12.9816, "lon": 77.5946},
        ]
        d = compute_route_distance_km(pts)
        assert 1.0 < d < 1.2
        assert haversine_km(0, 0, 0, 0) == 0.0


class TestPhase2PipelineIntegration:
    def test_pipeline_includes_raw_and_processed_signals(self):
        df = generate_synthetic_dataset(duration_minutes=0.5, sampling_rate_hz=10.0, scenario="safe", seed=7)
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
        result = run_analysis(df, mapping, {"accel": "g", "gyro": "deg/s", "speed": "km/h"}, "p2_test.xlsx", is_synthetic=True)
        sp = result.config_snapshot.get("signal_processing", {})
        assert sp.get("gravity_removed") is True
        assert sp.get("orientation_estimated") is True
        first_vals = result.time_series[0].values
        assert "accel_magnitude" in first_vals
        assert "linear_accel_magnitude" in first_vals
        assert "estimated_roll_deg" in first_vals
