"""
RIDERGUARD Model Evaluation Center (Phase 8)
Reports real held-out evaluation metrics for Random Forest & Isolation Forest
with strict separation of synthetic experimental metrics vs real-world metrics.
Never fabricates real-world performance.
"""
from datetime import datetime, timezone
from typing import Dict, Any
from app.ml.model_manager import model_manager


def get_model_evaluation_report() -> Dict[str, Any]:
    meta = model_manager.get_metadata()
    if not meta.get("available"):
        return {
            "available": False,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "dataset_type": "unavailable",
            "experimental": True,
            "message": meta.get("message", "No trained model metadata available."),
        }

    ev = meta.get("evaluation", {})
    rf = ev.get("random_forest", {})
    iso = ev.get("isolation_forest", {})
    corpus = meta.get("training_corpus", {})

    # Compute false-negative rate honestly from recall
    rf_fnr = round(1.0 - float(rf["recall_macro"]), 4) if rf.get("recall_macro") is not None else None
    rf_fpr_approx = round(1.0 - float(rf["precision_macro"]), 4) if rf.get("precision_macro") is not None else None
    iso_fp = iso.get("held_out_normal_false_positive_rate")
    iso_rec = iso.get("held_out_abnormal_detection_rate")
    iso_fn = round(1.0 - float(iso_rec), 4) if iso_rec is not None else None

    return {
        "available": True,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": meta.get("model_version"),
        "dataset_type": meta.get("dataset_type", "synthetic_experimental"),
        "experimental": bool(meta.get("experimental", True)),
        "split_strategy": meta.get("split_strategy"),
        "train_size": corpus.get("train_windows"),
        "test_size": corpus.get("test_windows"),
        "real_world_evaluation": {
            "available": False,
            "message": "No externally labeled real-world two-wheeler crash dataset is bundled. Real-world accuracy is NOT yet validated.",
        },
        "synthetic_evaluation": {
            "random_forest": {
                "accuracy": rf.get("accuracy"),
                "precision_macro": rf.get("precision_macro"),
                "recall_macro": rf.get("recall_macro"),
                "f1_macro": rf.get("f1_macro"),
                "roc_auc_ovr_macro": rf.get("roc_auc_ovr_macro"),
                "false_positive_rate_approx": rf_fpr_approx,
                "false_negative_rate": rf_fnr,
                "confusion_matrix": rf.get("confusion_matrix"),
                "confusion_matrix_labels": rf.get("confusion_matrix_labels"),
            },
            "isolation_forest": {
                "precision": iso.get("precision"),
                "recall": iso.get("recall"),
                "f1_score": iso.get("f1_score"),
                "false_positive_rate": iso_fp,
                "false_negative_rate": iso_fn,
            },
            "comparison_vs_previous": ev.get("comparison_vs_previous"),
        },
        "note": meta.get("note", ""),
    }
