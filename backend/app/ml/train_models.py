"""
RIDERGUARD ML Model Training & Evaluation Script (Phase 4 — v2.0)

Improvements over v1.0:
  - Backs up previous v1.0 model artifacts to backend/models/backup_v1.0/
  - Expands `normal_riding` training windows to include DIVERSE normal riding
    regimes (steady cruising, moderate acceleration, normal smooth braking,
    ordinary gentle turning, varied speeds 20-70 km/h, realistic sensor noise).
  - Evaluates Isolation Forest with normal FP rate, abnormal detection rate,
    precision, recall, and F1-score on held-out synthetic trips.
  - Records comparative v1.0 vs v2.0 metrics honestly in model_metadata.json.

SCIENTIFIC HONESTY NOTE:
All training & evaluation data here is SYNTHETIC EXPERIMENTAL data, explicitly
labeled `dataset_type = "synthetic_experimental"`, `experimental = True`.
Metrics MUST NOT be represented as validated real-world accident accuracy.
"""
import json
import os
import shutil
from datetime import datetime, timezone
from typing import List, Dict, Any, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    roc_auc_score,
    classification_report,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.core.config import settings
from app.analytics.feature_engineering import extract_features
from app.ml.feature_extractor import (
    ML_FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    FEATURE_LABELS,
    extract_sliding_windows,
    validate_feature_matrix,
)
from app.ml.model_manager import (
    RF_MODEL_FILENAME,
    IF_MODEL_FILENAME,
    METADATA_FILENAME,
)

MODEL_VERSION = "rf-if-v2.0-exp"

BEHAVIOR_CLASSES = [
    "normal_riding",
    "harsh_braking",
    "aggressive_acceleration",
    "abrupt_turning",
    "pothole_impact",
    "suspected_crash",
]


def _backup_existing_model(model_dir: str) -> Dict[str, Any]:
    """Back up previous model artifacts into backup_v1.0/ and return its metadata if present."""
    backup_dir = os.path.join(model_dir, "backup_v1.0")
    meta_path = os.path.join(model_dir, METADATA_FILENAME)
    prev_meta = None
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                prev_meta = json.load(f)
        except Exception:
            prev_meta = None

        # Only copy if we haven't already backed up v1.0
        if prev_meta and prev_meta.get("model_version", "").startswith("rf-if-v1"):
            os.makedirs(backup_dir, exist_ok=True)
            for fname in (RF_MODEL_FILENAME, IF_MODEL_FILENAME, METADATA_FILENAME):
                src = os.path.join(model_dir, fname)
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(backup_dir, fname))
    elif os.path.exists(os.path.join(backup_dir, METADATA_FILENAME)):
        try:
            with open(os.path.join(backup_dir, METADATA_FILENAME), "r", encoding="utf-8") as f:
                prev_meta = json.load(f)
        except Exception:
            prev_meta = None
    return prev_meta or {}


def _simulate_trip_segment(
    rng: np.random.RandomState,
    behavior: str,
    n_samples: int,
    hz: float = 10.0,
) -> pd.DataFrame:
    """Generate one synthetic IMU+speed segment for a given behavior class."""
    dt = 1.0 / hz
    noise = float(rng.uniform(0.015, 0.032))

    ax = rng.normal(0.0, noise, n_samples)
    ay = rng.normal(0.0, noise, n_samples)
    az = rng.normal(1.0, noise, n_samples)
    gx = rng.normal(0.0, 2.2, n_samples)
    gy = rng.normal(0.0, 2.2, n_samples)
    gz = rng.normal(0.0, 2.8, n_samples)
    base_speed = float(rng.uniform(20.0, 68.0))
    speed = np.clip(base_speed + np.cumsum(rng.normal(0.0, 0.14, n_samples)), 5.0, 95.0)

    if behavior == "normal_riding":
        # Diverse realistic normal commuting sub-regimes (Phase 4 fix)
        sub_regime = rng.choice(
            ["steady_cruise", "moderate_accel", "smooth_braking", "ordinary_turn"],
            p=[0.35, 0.25, 0.20, 0.20],
        )
        if sub_regime == "moderate_accel":
            acc = float(rng.uniform(0.12, 0.36))
            ax += rng.normal(acc, 0.035, n_samples)
            gy += rng.normal(4.0, 1.5, n_samples)
            gain = np.linspace(0, acc * 9.81 * 3.6 * dt * n_samples * 0.45, n_samples)
            speed = np.clip(base_speed + gain, 8.0, 82.0)
        elif sub_regime == "smooth_braking":
            dec = float(rng.uniform(0.18, 0.42))
            ax += rng.normal(-dec, 0.035, n_samples)
            gy += rng.normal(-6.0, 2.0, n_samples)
            drop = np.linspace(0, dec * 9.81 * 3.6 * dt * n_samples * 0.5, n_samples)
            speed = np.clip(base_speed - drop, 5.0, 82.0)
        elif sub_regime == "ordinary_turn":
            direction = -1.0 if rng.rand() < 0.5 else 1.0
            lean = float(rng.uniform(0.14, 0.42))
            yaw = float(rng.uniform(14.0, 48.0))
            ay += direction * rng.normal(lean, 0.04, n_samples)
            az = rng.normal(0.97, noise, n_samples)
            gx += direction * rng.normal(4.0, 2.5, n_samples)
            gz += direction * rng.normal(yaw, 6.0, n_samples)
            speed = np.clip(base_speed + np.cumsum(rng.normal(0.0, 0.08, n_samples)), 14.0, 62.0)

    elif behavior == "harsh_braking":
        decel = float(rng.uniform(0.80, 1.40))
        ax += rng.normal(-decel, 0.12, n_samples)
        gy += rng.normal(-24.0, 6.0, n_samples)
        drop = np.linspace(0, decel * 9.81 * 3.6 * dt * n_samples * 0.8, n_samples)
        speed = np.clip(base_speed - drop, 0.0, 95.0)

    elif behavior == "aggressive_acceleration":
        acc = float(rng.uniform(0.60, 1.20))
        ax += rng.normal(acc, 0.12, n_samples)
        gy += rng.normal(14.0, 4.0, n_samples)
        gain = np.linspace(0, acc * 9.81 * 3.6 * dt * n_samples * 0.7, n_samples)
        speed = np.clip(base_speed + gain, 0.0, 120.0)

    elif behavior == "abrupt_turning":
        direction = -1.0 if rng.rand() < 0.5 else 1.0
        ay += direction * rng.normal(float(rng.uniform(0.90, 1.55)), 0.18, n_samples)
        gz += direction * rng.normal(float(rng.uniform(115.0, 240.0)), 25.0, n_samples)
        gx += direction * rng.normal(float(rng.uniform(40.0, 95.0)), 15.0, n_samples)
        speed = np.clip(base_speed - np.linspace(0, 6.5, n_samples), 10.0, 95.0)

    elif behavior == "pothole_impact":
        center = n_samples // 2
        width = int(rng.randint(1, 3))
        lo, hi = max(0, center - width), min(n_samples, center + width + 1)
        az[lo:hi] += rng.normal(float(rng.uniform(3.2, 5.2)), 0.5, hi - lo)
        ax[lo:hi] += rng.normal(0.0, 0.5, hi - lo)
        ay[lo:hi] += rng.normal(0.0, 0.45, hi - lo)
        gx[lo:hi] += rng.normal(0.0, 35.0, hi - lo)
        gy[lo:hi] += rng.normal(0.0, 40.0, hi - lo)
        speed = np.clip(base_speed + rng.normal(0.0, 0.8, n_samples), 15.0, 95.0)

    elif behavior == "suspected_crash":
        center = max(2, n_samples // 3)
        hi = min(n_samples, center + int(rng.randint(2, 5)))
        peak_g = float(rng.uniform(5.2, 9.0))
        ax[center:hi] += rng.normal(peak_g * 0.55, 0.6, hi - center)
        ay[center:hi] += rng.normal(peak_g * 0.50, 0.6, hi - center)
        az[center:hi] += rng.normal(peak_g * 0.65, 0.6, hi - center)
        gx[center:hi] += rng.normal(float(rng.uniform(160, 260)), 30, hi - center)
        gy[center:hi] += rng.normal(float(rng.uniform(140, 240)), 30, hi - center)
        gz[center:hi] += rng.normal(float(rng.uniform(180, 280)), 30, hi - center)
        speed[:center] = base_speed
        speed[center:hi] = np.linspace(base_speed, base_speed * 0.12, hi - center)
        speed[hi:] = rng.uniform(0.0, 2.5, n_samples - hi)

    return pd.DataFrame({
        "accel_x": ax,
        "accel_y": ay,
        "accel_z": az,
        "gyro_x": gx,
        "gyro_y": gy,
        "gyro_z": gz,
        "speed": speed,
    })


def generate_synthetic_training_corpus(
    n_trips: int = 60,
    hz: float = 10.0,
    seed: int = 2026,
) -> Tuple[pd.DataFrame, pd.Series, pd.Series]:
    rng = np.random.RandomState(seed)
    X_parts: List[pd.DataFrame] = []
    y_parts: List[str] = []
    groups: List[str] = []

    base_time = datetime(2026, 1, 1, 8, 0, 0)
    class_schedule = [
        ("normal_riding", 10),
        ("harsh_braking", 2),
        ("aggressive_acceleration", 2),
        ("abrupt_turning", 2),
        ("pothole_impact", 2),
        ("suspected_crash", 1),
    ]

    for trip_idx in range(n_trips):
        trip_id = f"synthetic_trip_{trip_idx:03d}"
        seg_frames = []
        cursor_samples = 0
        seg_len = int(round(2.5 * hz))

        for behavior, count in class_schedule:
            for _ in range(count):
                seg_df = _simulate_trip_segment(rng, behavior, seg_len, hz=hz)
                ts_list = [base_time + pd.Timedelta(seconds=(cursor_samples + i) / hz) for i in range(seg_len)]
                seg_df["timestamp"] = ts_list
                seg_df["row_index"] = range(cursor_samples, cursor_samples + seg_len)
                seg_df["_label"] = behavior
                seg_frames.append(seg_df)
                cursor_samples += seg_len

        trip_df = pd.concat(seg_frames, ignore_index=True)
        feat_out = extract_features(trip_df.drop(columns=["_label"]))
        enriched = feat_out["enriched_df"]
        enriched["_label"] = trip_df["_label"].values

        for s_idx in range(0, len(enriched), seg_len):
            wdf = enriched.iloc[s_idx : s_idx + seg_len]
            if len(wdf) < 4:
                continue
            label = str(wdf["_label"].iloc[0])
            w_feats, _ = extract_sliding_windows(
                wdf.drop(columns=["_label"]),
                window_seconds=2.5,
                stride_seconds=2.5,
                sampling_hz=hz,
            )
            if len(w_feats) == 0:
                continue
            X_parts.append(w_feats.iloc[[0]])
            y_parts.append(label)
            groups.append(trip_id)

    X = pd.concat(X_parts, ignore_index=True)
    y = pd.Series(y_parts, name="behavior")
    g = pd.Series(groups, name="trip_id")
    return X, y, g


def train_and_save_models(
    model_dir: str = settings.MODEL_DIR,
    n_trips: int = 60,
    seed: int = 2026,
) -> Dict[str, Any]:
    os.makedirs(model_dir, exist_ok=True)
    prev_meta = _backup_existing_model(model_dir)

    X, y, groups = generate_synthetic_training_corpus(n_trips=n_trips, seed=seed)
    validation = validate_feature_matrix(X)
    if not validation["valid"]:
        raise ValueError(f"Invalid ML feature matrix: {validation}")

    gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed)
    train_idx, test_idx = next(gss.split(X, y, groups))

    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
    train_trips = sorted(groups.iloc[train_idx].unique().tolist())
    test_trips = sorted(groups.iloc[test_idx].unique().tolist())

    # 1. Random Forest Classifier
    rf_pipeline = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", RandomForestClassifier(
            n_estimators=240,
            max_depth=16,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=seed,
            n_jobs=-1,
        )),
    ])
    rf_pipeline.fit(X_train, y_train)

    y_pred = rf_pipeline.predict(X_test)
    y_proba = rf_pipeline.predict_proba(X_test)
    classes = list(rf_pipeline.classes_)

    acc = float(accuracy_score(y_test, y_pred))
    prec_macro = float(precision_score(y_test, y_pred, average="macro", zero_division=0))
    rec_macro = float(recall_score(y_test, y_pred, average="macro", zero_division=0))
    f1_macro = float(f1_score(y_test, y_pred, average="macro", zero_division=0))
    f1_weighted = float(f1_score(y_test, y_pred, average="weighted", zero_division=0))
    cm = confusion_matrix(y_test, y_pred, labels=classes).tolist()
    per_class = classification_report(y_test, y_pred, labels=classes, output_dict=True, zero_division=0)

    try:
        roc_auc_ovr = float(roc_auc_score(y_test, y_proba, multi_class="ovr", average="macro", labels=classes))
    except Exception:
        roc_auc_ovr = None

    raw_importances = rf_pipeline.named_steps["clf"].feature_importances_
    feature_importance = sorted(
        [
            {
                "feature": name,
                "label": FEATURE_LABELS.get(name, name),
                "importance": round(float(imp), 4),
            }
            for name, imp in zip(ML_FEATURE_NAMES, raw_importances)
        ],
        key=lambda d: d["importance"],
        reverse=True,
    )

    # 2. Improved Isolation Forest trained on DIVERSE normal riding windows
    normal_mask = y_train == "normal_riding"
    if_pipeline = Pipeline([
        ("scaler", StandardScaler()),
        ("iso", IsolationForest(
            n_estimators=220,
            contamination=0.04,
            random_state=seed,
            n_jobs=-1,
        )),
    ])
    if_pipeline.fit(X_train.loc[normal_mask])

    if_preds_test = if_pipeline.predict(X_test)  # 1 normal, -1 anomaly
    y_is_abn = (y_test != "normal_riding").astype(int).to_numpy()
    pred_is_abn = (if_preds_test == -1).astype(int)

    if_fp_rate = float(np.mean(pred_is_abn[y_is_abn == 0] == 1)) if (y_is_abn == 0).any() else 0.0
    if_abn_recall = float(np.mean(pred_is_abn[y_is_abn == 1] == 1)) if (y_is_abn == 1).any() else 0.0
    if_prec = float(precision_score(y_is_abn, pred_is_abn, zero_division=0))
    if_rec = float(recall_score(y_is_abn, pred_is_abn, zero_division=0))
    if_f1 = float(f1_score(y_is_abn, pred_is_abn, zero_division=0))

    # Persist artifacts
    joblib.dump(rf_pipeline, os.path.join(model_dir, RF_MODEL_FILENAME))
    joblib.dump(if_pipeline, os.path.join(model_dir, IF_MODEL_FILENAME))

    prev_if_eval = ((prev_meta.get("evaluation") or {}).get("isolation_forest") or {})
    comparison = {
        "previous_version": prev_meta.get("model_version"),
        "previous_if_normal_fp_rate": prev_if_eval.get("held_out_normal_false_positive_rate"),
        "previous_if_abnormal_recall": prev_if_eval.get("held_out_abnormal_detection_rate"),
        "new_if_normal_fp_rate": round(if_fp_rate, 4),
        "new_if_abnormal_recall": round(if_abn_recall, 4),
        "training_change": "Expanded normal_riding with steady cruise, moderate accel, smooth braking, and ordinary turning across 20-68 km/h.",
    }

    metadata = {
        "model_version": MODEL_VERSION,
        "schema_version": FEATURE_SCHEMA_VERSION,
        "feature_names": ML_FEATURE_NAMES,
        "classes": classes,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_type": "synthetic_experimental",
        "experimental": True,
        "note": (
            "Experimental v2.0 models trained on diverse synthetic riding trips (steady cruise, "
            "moderate accel, smooth braking, ordinary turns + 5 abnormal classes). Metrics reflect "
            "held-out synthetic trips only and are NOT validated real-world accident accuracy."
        ),
        "split_strategy": "GroupShuffleSplit by trip_id (75% train / 25% held-out test, zero window leakage)",
        "training_corpus": {
            "total_trips": n_trips,
            "train_trip_count": len(train_trips),
            "test_trip_count": len(test_trips),
            "train_windows": int(len(X_train)),
            "test_windows": int(len(X_test)),
            "train_class_distribution": {k: int(v) for k, v in y_train.value_counts().to_dict().items()},
            "test_class_distribution": {k: int(v) for k, v in y_test.value_counts().to_dict().items()},
            "seed": seed,
        },
        "evaluation": {
            "random_forest": {
                "accuracy": round(acc, 4),
                "precision_macro": round(prec_macro, 4),
                "recall_macro": round(rec_macro, 4),
                "f1_macro": round(f1_macro, 4),
                "f1_weighted": round(f1_weighted, 4),
                "roc_auc_ovr_macro": round(roc_auc_ovr, 4) if roc_auc_ovr is not None else None,
                "confusion_matrix": cm,
                "confusion_matrix_labels": classes,
                "per_class": {
                    cls: {
                        "precision": round(float(per_class[cls]["precision"]), 4),
                        "recall": round(float(per_class[cls]["recall"]), 4),
                        "f1_score": round(float(per_class[cls]["f1-score"]), 4),
                        "support": int(per_class[cls]["support"]),
                    }
                    for cls in classes
                    if cls in per_class
                },
            },
            "isolation_forest": {
                "contamination": 0.04,
                "trained_on": "diverse normal_riding windows (cruise, mod-accel, smooth-brake, ordinary-turn)",
                "held_out_normal_false_positive_rate": round(if_fp_rate, 4),
                "held_out_abnormal_detection_rate": round(if_abn_recall, 4),
                "precision": round(if_prec, 4),
                "recall": round(if_rec, 4),
                "f1_score": round(if_f1, 4),
            },
            "comparison_vs_previous": comparison,
        },
        "feature_importance": feature_importance,
    }

    with open(os.path.join(model_dir, METADATA_FILENAME), "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    return metadata


if __name__ == "__main__":
    meta = train_and_save_models()
    rf_eval = meta["evaluation"]["random_forest"]
    if_eval = meta["evaluation"]["isolation_forest"]
    cmp_v = meta["evaluation"]["comparison_vs_previous"]
    print(f"Trained {meta['model_version']} ({meta['dataset_type']})")
    print(f"  RF  -> Acc={rf_eval['accuracy']}, Macro-F1={rf_eval['f1_macro']}, ROC-AUC={rf_eval['roc_auc_ovr_macro']}")
    print(f"  ISO -> FP={if_eval['held_out_normal_false_positive_rate']}, Recall={if_eval['held_out_abnormal_detection_rate']}, Prec={if_eval['precision']}, F1={if_eval['f1_score']}")
    print(f"  Prev ({cmp_v['previous_version']}) ISO -> FP={cmp_v['previous_if_normal_fp_rate']}, Recall={cmp_v['previous_if_abnormal_recall']}")
