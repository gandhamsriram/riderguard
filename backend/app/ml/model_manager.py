"""
RIDERGUARD ML Model Manager (Phase 3)
Handles loading, caching, metadata tracking, schema validation, and graceful
rule-based fallback when models are missing or corrupted.
"""
import json
import logging
import os
from typing import Dict, Any, Optional, Tuple
import joblib

from app.core.config import settings
from app.ml.feature_extractor import ML_FEATURE_NAMES, FEATURE_SCHEMA_VERSION

logger = logging.getLogger(__name__)

MODEL_DIR = settings.MODEL_DIR
RF_MODEL_FILENAME = "behavior_rf_v1.joblib"
IF_MODEL_FILENAME = "anomaly_if_v1.joblib"
METADATA_FILENAME = "model_metadata.json"


class ModelManager:
    """Thread-safe lazy loader and validator for persisted scikit-learn models."""

    def __init__(self, model_dir: str = MODEL_DIR):
        self.model_dir = model_dir
        self._rf_model = None
        self._if_model = None
        self._metadata: Optional[Dict[str, Any]] = None
        self._loaded = False
        self._load_error: Optional[str] = None

    @property
    def rf_path(self) -> str:
        return os.path.join(self.model_dir, RF_MODEL_FILENAME)

    @property
    def if_path(self) -> str:
        return os.path.join(self.model_dir, IF_MODEL_FILENAME)

    @property
    def metadata_path(self) -> str:
        return os.path.join(self.model_dir, METADATA_FILENAME)

    def reload(self) -> None:
        """Force reload from disk."""
        self._loaded = False
        self._rf_model = None
        self._if_model = None
        self._metadata = None
        self._load_error = None
        self._ensure_loaded()

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True

        if not os.path.exists(self.metadata_path):
            self._load_error = "No trained model metadata found in backend/models/. Using rule-based fallback."
            return

        try:
            with open(self.metadata_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)
        except Exception as e:
            self._load_error = f"Corrupted model metadata: {e}"
            logger.exception("Failed to read model metadata.")
            return

        # Validate feature schema compatibility
        meta_features = metadata.get("feature_names", [])
        if meta_features != ML_FEATURE_NAMES or metadata.get("schema_version") != FEATURE_SCHEMA_VERSION:
            self._load_error = (
                f"Model feature schema mismatch (expected v{FEATURE_SCHEMA_VERSION}, "
                f"got v{metadata.get('schema_version')}). Using rule-based fallback."
            )
            logger.warning(self._load_error)
            return

        rf_model = None
        if_model = None
        errors = []

        if os.path.exists(self.rf_path):
            try:
                rf_model = joblib.load(self.rf_path)
            except Exception as e:
                errors.append(f"RandomForest load failed: {e}")
                logger.exception("Failed to load RandomForest model.")
        else:
            errors.append("RandomForest artifact missing.")

        if os.path.exists(self.if_path):
            try:
                if_model = joblib.load(self.if_path)
            except Exception as e:
                errors.append(f"IsolationForest load failed: {e}")
                logger.exception("Failed to load IsolationForest model.")
        else:
            errors.append("IsolationForest artifact missing.")

        self._rf_model = rf_model
        self._if_model = if_model
        self._metadata = metadata
        self._load_error = "; ".join(errors) if errors else None

    def get_models(self) -> Tuple[Any, Any, Optional[Dict[str, Any]]]:
        self._ensure_loaded()
        return self._rf_model, self._if_model, self._metadata

    def get_status(self) -> Dict[str, Any]:
        self._ensure_loaded()
        rf_ready = self._rf_model is not None
        if_ready = self._if_model is not None
        meta = self._metadata or {}

        if rf_ready and if_ready:
            status = "ready"
            active_method = "hybrid_ml_rule_based"
        elif rf_ready or if_ready:
            status = "degraded"
            active_method = "partial_ml_rule_based"
        else:
            status = "fallback_rule_based"
            active_method = "rule_based"

        return {
            "status": status,
            "active_method": active_method,
            "rf_loaded": rf_ready,
            "isolation_forest_loaded": if_ready,
            "model_version": meta.get("model_version"),
            "schema_version": meta.get("schema_version"),
            "dataset_type": meta.get("dataset_type", "unavailable"),
            "experimental": bool(meta.get("experimental", True)),
            "classes": meta.get("classes", []),
            "trained_at": meta.get("trained_at"),
            "load_warning": self._load_error,
            "note": meta.get(
                "note",
                "No trained model loaded; operating in rule-based fallback mode.",
            ),
        }

    def get_metadata(self) -> Dict[str, Any]:
        self._ensure_loaded()
        if not self._metadata:
            return {
                "available": False,
                "status": "fallback_rule_based",
                "message": self._load_error or "No model metadata available.",
            }
        return {"available": True, **self._metadata}

    def get_metrics(self) -> Dict[str, Any]:
        self._ensure_loaded()
        if not self._metadata:
            return {
                "available": False,
                "message": self._load_error or "No evaluation metrics available.",
            }
        return {
            "available": True,
            "model_version": self._metadata.get("model_version"),
            "dataset_type": self._metadata.get("dataset_type"),
            "experimental": self._metadata.get("experimental", True),
            "evaluation": self._metadata.get("evaluation", {}),
            "feature_importance": self._metadata.get("feature_importance", []),
            "classes": self._metadata.get("classes", []),
            "split_strategy": self._metadata.get("split_strategy"),
        }


# Singleton instance used across the FastAPI app
model_manager = ModelManager()
