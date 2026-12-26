"""
Phase 8 unit tests:
  - Risk prediction & classification (LOW / MODERATE / HIGH / CRITICAL)
  - Insufficient telemetry returns insufficient_data state
  - Early warnings & evidence requirements
  - Personalized rider baseline (honest insufficient history message)
  - Temporal risk trends
  - Crash pattern multi-signal evidence & never confirms accident
  - Model evaluation separation (synthetic vs real-world)
"""
from app.predictive.risk_predictor import predict_rider_risk
from app.predictive.early_warning import generate_early_warnings
from app.predictive.rider_baseline import compute_rider_baseline
from app.predictive.risk_trends import compute_risk_trends
from app.predictive.crash_patterns import analyze_crash_patterns
from app.predictive.model_evaluation import get_model_evaluation_report


class TestRiskPredictor:
    def test_insufficient_data_handled(self):
        res = predict_rider_risk({"id": "a0", "safety_score": None, "row_count": 0}, [])
        assert res["insufficient_data"] is True
        assert res["risk_score"] is None

    def test_crash_yields_high_or_critical_risk(self):
        res = predict_rider_risk(
            {"id": "a1", "safety_score": 25.0, "row_count": 300},
            [{"category": "possible_crash", "severity": "critical"}, {"category": "sudden_braking", "severity": "high"}],
            ml_analysis={"anomaly_count": 6},
        )
        assert res["risk_level"] in ("HIGH", "CRITICAL")
        assert 0.0 <= res["risk_score"] <= 100.0
        assert len(res["contributing_factors"]) >= 3


class TestEarlyWarnings:
    def test_no_warnings_without_evidence(self):
        assert generate_early_warnings({"id": "a1"}, [], None) == []

    def test_repeated_braking_triggers_warning(self):
        warns = generate_early_warnings(
            {"id": "a1", "safety_score": 60.0},
            [
                {"category": "sudden_braking", "magnitude": 1.2, "severity": "medium", "row_index": 5},
                {"category": "sudden_braking", "magnitude": 1.8, "severity": "high", "row_index": 20},
            ],
        )
        assert any(w["category"] == "repeated_harsh_braking" for w in warns)


class TestRiderBaseline:
    def test_insufficient_history_message(self):
        res = compute_rider_baseline([{"id": "1", "safety_score": 80.0}], {"1": []}, min_trips=3)
        assert res["sufficient_data"] is False
        assert res["message"] == "Insufficient rider history to establish a personalized baseline."

    def test_baseline_established_with_three_trips(self):
        analyses = [
            {"id": "1", "safety_score": 80.0, "created_at": "2026-12-01T00:00:00Z"},
            {"id": "2", "safety_score": 82.0, "created_at": "2026-12-02T00:00:00Z"},
            {"id": "3", "safety_score": 92.0, "created_at": "2026-12-03T00:00:00Z"},
        ]
        res = compute_rider_baseline(analyses, {"1": [], "2": [], "3": []}, min_trips=3)
        assert res["sufficient_data"] is True
        assert res["latest_comparison"]["status"] == "improving"


class TestRiskTrendsAndCrashPatterns:
    def test_trends_direction(self):
        preds = [
            {"analysis_id": "1", "risk_score": 70.0, "risk_level": "HIGH", "created_at": "2026-12-01"},
            {"analysis_id": "2", "risk_score": 25.0, "risk_level": "MODERATE", "created_at": "2026-12-05"},
        ]
        tr = compute_risk_trends(preds)
        assert tr["sufficient_data"] is True
        assert tr["trend"] == "improving"

    def test_crash_pattern_never_confirms_accident(self):
        cp = analyze_crash_patterns(
            {"id": "c1", "filename": "crash.xlsx"},
            [{"category": "possible_crash", "magnitude": 9.0}, {"category": "abrupt_rotation", "magnitude": 230.0}],
            missing_signals=["GPS Location"],
            ml_analysis={"hybrid_assessment": {"post_impact_inactivity": True}},
        )
        assert cp["confirmed_accident"] is False
        assert cp["pattern_status"] == "high_concern_suspected_crash"
        assert "GPS Location" in cp["missing_sensors"]


class TestModelEvaluationSeparation:
    def test_separates_synthetic_and_real_world(self):
        rep = get_model_evaluation_report()
        assert rep["available"] is True
        assert rep["dataset_type"] == "synthetic_experimental"
        assert rep["real_world_evaluation"]["available"] is False
        assert rep["synthetic_evaluation"]["random_forest"]["accuracy"] is not None
