"""
Phase 6 unit tests:
  - Recommendation generation, priority sorting, and rule vs ML separation
  - Safety score history aggregation, missing-data handling, and trend deltas
  - Accident detection timeline reconstruction & missing telemetry labeling
  - Geofence Haversine entry/exit transitions, duplicate suppression, real vs simulated separation
  - Preliminary vehicle health indicators
"""
from app.intelligence.recommendations import generate_recommendations
from app.intelligence.safety_history import compute_safety_history
from app.intelligence.accident_timeline import build_accident_timeline
from app.intelligence.geofencing import evaluate_geofences_for_track
from app.intelligence.vehicle_health import analyze_vehicle_health


class TestRecommendations:
    def test_empty_trips_returns_empty(self):
        assert generate_recommendations([], {}, {}) == []

    def test_prioritizes_critical_crash_and_tags_source(self):
        analyses = [{"id": "a1", "safety_score": 28.0}]
        events = {
            "a1": [
                {"category": "possible_crash", "severity": "critical"},
                {"category": "sudden_braking", "severity": "medium"},
                {"category": "sudden_braking", "severity": "high"},
            ]
        }
        ml = {
            "a1": {
                "anomaly_count": 7,
                "behavior_report": {"behavior_distribution": {"pothole_impact": 3}},
            }
        }
        recs = generate_recommendations(analyses, events, ml)
        assert recs[0]["priority"] == "critical"
        assert recs[0]["source_type"] == "rule_based"
        assert any(r["source_type"] == "ml_insight" for r in recs)


class TestSafetyHistory:
    def test_missing_data_returns_insufficient(self):
        res = compute_safety_history([], period="daily")
        assert res["total_trips"] == 0
        assert res["trend"] == "insufficient_data"
        assert res["average_score"] is None

    def test_daily_aggregation_and_improvement(self):
        analyses = [
            {"id": "1", "safety_score": 50.0, "risk_classification": "elevated_risk", "event_count": 8, "created_at": "2026-12-20T10:00:00+00:00"},
            {"id": "2", "safety_score": 80.0, "risk_classification": "moderate_risk", "event_count": 2, "created_at": "2026-12-25T10:00:00+00:00"},
        ]
        res = compute_safety_history(analyses, period="daily")
        assert res["total_trips"] == 2
        assert res["average_score"] == 65.0
        assert res["highest_score"] == 80.0
        assert res["lowest_score"] == 50.0
        assert res["trend"] == "improving"
        assert res["improvement_pct"] == 60.0


class TestAccidentTimeline:
    def test_missing_telemetry_explicitly_labeled(self):
        res = build_accident_timeline(
            analysis_row={"id": "x1", "filename": "legacy.xlsx", "is_synthetic": 1},
            events=[],
            accident_detection={"detected": False, "emergency_criteria_met": False},
            ml_analysis=None,
            time_series=[],
            gps_points=[],
        )
        assert len(res["unavailable_evidence"]) == 3
        assert res["evidence_status"] == "no_crash_evidence"

    def test_crash_timeline_marks_suspected_not_confirmed(self):
        res = build_accident_timeline(
            analysis_row={"id": "x2", "filename": "crash.xlsx", "is_synthetic": 1, "created_at": "2026-12-26T00:00:00Z"},
            events=[{"category": "possible_crash", "severity": "critical", "row_index": 2, "magnitude": 9.1, "description": "Crash spike", "supporting_data": {}}],
            accident_detection={"detected": True, "emergency_criteria_met": True},
            ml_analysis={"hybrid_assessment": {"assessment": "high_confidence_suspected_crash", "assessment_label": "High Confidence Suspected Crash", "reasons": ["Crash spike"], "post_impact_checks": []}, "model_status": {"model_version": "rf-if-v2.0-exp"}},
            time_series=[{"row_index": 0, "values": {"speed": 45.0, "accel_magnitude": 1.0}}, {"row_index": 2, "values": {"speed": 5.0, "accel_magnitude": 9.1}}],
            gps_points=[{"lat": 12.97, "lon": 77.59, "row_index": 0}, {"lat": 12.971, "lon": 77.591, "row_index": 2}],
        )
        assert res["evidence_status"] == "suspected_crash_requires_verification"
        assert any(s["stage"] == "pre_impact_behavior" for s in res["timeline"])
        assert any(s["stage"] == "impact_event" for s in res["timeline"])
        assert any(s["stage"] == "hybrid_assessment" for s in res["timeline"])


class TestGeofencing:
    def test_entry_exit_without_duplicate_inside_alerts(self):
        zones = [{"id": "z1", "name": "Campus", "center_lat": 12.9716, "center_lon": 77.5946, "radius_meters": 200.0, "enabled": True}]
        track = [
            {"lat": 12.9750, "lon": 77.5946, "timestamp": "t0"},  # outside
            {"lat": 12.9716, "lon": 77.5946, "timestamp": "t1"},  # enter
            {"lat": 12.9717, "lon": 77.5947, "timestamp": "t2"},  # still inside (no dup)
            {"lat": 12.9718, "lon": 77.5947, "timestamp": "t3"},  # still inside (no dup)
            {"lat": 12.9760, "lon": 77.5946, "timestamp": "t4"},  # exit
        ]
        ev_sim = evaluate_geofences_for_track(zones, track, gps_source="simulated", analysis_id="a-sim")
        assert [e["event_type"] for e in ev_sim] == ["enter", "exit"]
        assert all(e["gps_source"] == "simulated" for e in ev_sim)

        ev_real = evaluate_geofences_for_track(zones, track, gps_source="real", analysis_id="a-real")
        assert all(e["gps_source"] == "real" for e in ev_real)


class TestVehicleHealth:
    def test_flags_suspension_on_repeated_impacts(self):
        analyses = [{"id": "a1"}]
        events = {"a1": [{"category": "suspected_impact"}, {"category": "suspected_impact"}]}
        ml = {"a1": {"behavior_report": {"behavior_distribution": {"pothole_impact": 3}}}}
        inds = analyze_vehicle_health(analyses, events, {"a1": []}, ml)
        assert any(i["indicator_key"] == "suspension_inspection" for i in inds)
