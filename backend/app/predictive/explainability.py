"""
RIDERGUARD Predictive Explainability Helper (Phase 8)
Combines global RF feature importances from model_manager with trip risk
factors into plain-language explanations without fabricating percentages.
"""
from typing import Dict, Any, Optional, List
from app.ml.model_manager import model_manager


def build_explainability_summary(
    risk_prediction: Dict[str, Any],
    ml_analysis: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    metrics = model_manager.get_metrics()
    top_global: List[Dict[str, Any]] = (metrics.get("feature_importance") or [])[:5]
    return {
        "risk_level": risk_prediction.get("risk_level"),
        "risk_score": risk_prediction.get("risk_score"),
        "uncertainty": risk_prediction.get("uncertainty"),
        "contributing_factors": risk_prediction.get("contributing_factors", []),
        "top_model_features": top_global,
        "model_version": (ml_analysis or {}).get("model_status", {}).get("model_version") or metrics.get("model_version"),
        "dataset_type": metrics.get("dataset_type", "unavailable"),
        "explanation": risk_prediction.get("explanation", ""),
    }
