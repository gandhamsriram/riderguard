"""
RIDERGUARD Hybrid AI/ML Inference Engine (Phase 3)
Combines:
  1. Existing Rule-Based Event & Accident Detection (never silently overridden)
  2. Random Forest Behavior Classifier (6 classes + probabilities)
  3. Isolation Forest Unsupervised Anomaly Detector
  4. Post-Impact Inactivity Verification
  5. Explainable AI (per-window & per-event feature contribution breakdown)
  6. Deterministic Rider Behavior Intelligence Report & Recommendations

Strict conceptual separation:
  - safety_score (0-100): rule-based weighted score (computed separately)
  - ml_confidence (0-1): model class confidence (NOT probability of an actual accident)
  - anomaly_score: Isolation Forest deviation indicator (anomaly != accident)
  - hybrid_assessment: combined decision across rules + RF + IF + post-impact stillness
"""
import numpy as np
import pandas as pd
from typing import Dict, List, Any, Optional

from app.core.config import settings
from app.schemas.models import DetectedEvent, AccidentDetectionResult
from app.ml.feature_extractor import (
    ML_FEATURE_NAMES,
    FEATURE_LABELS,
    extract_sliding_windows,
    validate_feature_matrix,
)
from app.ml.model_manager import model_manager

BEHAVIOR_DISPLAY: Dict[str, str] = {
    "normal_riding": "Normal Riding",
    "harsh_braking": "Harsh Braking",
    "aggressive_acceleration": "Aggressive Acceleration",
    "abrupt_turning": "Abrupt Turning / Swerving",
    "pothole_impact": "Pothole / Road Impact",
    "suspected_crash": "Suspected Crash Impact",
}

AGGRESSIVE_CLASSES = {"harsh_braking", "aggressive_acceleration", "abrupt_turning"}


def _verify_post_impact_inactivity(
    enriched_df: pd.DataFrame,
    row_index: int,
    lookahead_samples: int = 20,
) -> Dict[str, Any]:
    """
    Check whether the rider becomes motionless / near-stationary after a high-G event.
    Helps differentiate road impacts / potholes (rider keeps moving) from crashes.
    """
    if enriched_df is None or len(enriched_df) == 0 or "row_index" not in enriched_df.columns:
        return {"checked": False, "inactivity_detected": False, "reason": "Insufficient data."}

    positions = np.where(enriched_df["row_index"].to_numpy() >= row_index)[0]
    if len(positions) == 0:
        return {"checked": False, "inactivity_detected": False, "reason": "Event at end of trip."}

    start_pos = int(positions[0]) + 1
    end_pos = min(len(enriched_df), start_pos + lookahead_samples)
    if end_pos - start_pos < 5:
        return {"checked": False, "inactivity_detected": False, "reason": "Too few post-event samples."}

    post = enriched_df.iloc[start_pos:end_pos]
    low_speed = False
    mean_speed = None
    if "speed" in post.columns and post["speed"].notna().any():
        mean_speed = float(post["speed"].dropna().mean())
        low_speed = mean_speed < 5.0

    low_gyro = False
    mean_gyro = None
    if "gyro_magnitude" in post.columns and post["gyro_magnitude"].notna().any():
        mean_gyro = float(post["gyro_magnitude"].dropna().mean())
        low_gyro = mean_gyro < 10.0

    inactivity = bool(low_speed and low_gyro) if (mean_speed is not None and mean_gyro is not None) else bool(low_speed or low_gyro)
    return {
        "checked": True,
        "inactivity_detected": inactivity,
        "post_samples_checked": int(end_pos - start_pos),
        "post_mean_speed_kmh": round(mean_speed, 2) if mean_speed is not None else None,
        "post_mean_gyro_dps": round(mean_gyro, 2) if mean_gyro is not None else None,
        "reason": (
            "Post-impact near-stationary state detected (consistent with severe stop/crash)."
            if inactivity
            else "Rider motion continued after event (reduces likelihood of immobilizing crash)."
        ),
    }


def _explain_window(
    row_values: np.ndarray,
    feature_importance_map: Dict[str, float],
    scaler_means: Optional[np.ndarray] = None,
    scaler_stds: Optional[np.ndarray] = None,
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    """
    Generate human-readable local feature contribution entries using RF importance
    weighted by standardized deviation from the training normal/global mean.
    """
    contributions = []
    for i, name in enumerate(ML_FEATURE_NAMES):
        obs = float(row_values[i])
        imp = float(feature_importance_map.get(name, 0.0))
        if scaler_means is not None and scaler_stds is not None and scaler_stds[i] > 1e-6:
            z = (obs - float(scaler_means[i])) / float(scaler_stds[i])
        else:
            z = 0.0
        contrib_score = abs(z) * imp
        contributions.append({
            "feature": name,
            "label": FEATURE_LABELS.get(name, name),
            "observed_value": round(obs, 3),
            "importance": round(imp, 4),
            "z_deviation": round(z, 2),
            "contribution_score": round(contrib_score, 4),
        })
    contributions.sort(key=lambda c: c["contribution_score"], reverse=True)
    return contributions[:top_k]


def _relevant_rule_thresholds(category: Optional[str] = None) -> Dict[str, Any]:
    return {
        "harsh_braking_g_per_s": settings.HARSH_BRAKING_THRESHOLD_G,
        "high_accel_g": settings.HIGH_ACCEL_MAGNITUDE_G,
        "abrupt_rotation_dps": settings.ABRUPT_ROTATION_THRESHOLD_DPS,
        "suspected_impact_g": settings.SUSPECTED_IMPACT_G,
        "crash_threshold_g": settings.CRASH_THRESHOLD_G,
        "sudden_speed_drop_kmh_s": settings.SUDDEN_SPEED_DROP_KMH,
    }


def _build_behavior_report(
    safety_score: float,
    risk_classification: str,
    window_predictions: List[Dict[str, Any]],
    anomalies: List[Dict[str, Any]],
    events: List[DetectedEvent],
    hybrid_assessment: Dict[str, Any],
    score_breakdown: List[Any],
) -> Dict[str, Any]:
    """Build deterministic, metric-driven Rider Behavior Intelligence Report."""
    total_w = len(window_predictions)
    counts: Dict[str, int] = {k: 0 for k in BEHAVIOR_DISPLAY}
    for wp in window_predictions:
        cls = wp.get("predicted_class", "normal_riding")
        counts[cls] = counts.get(cls, 0) + 1

    normal_pct = round(100.0 * counts.get("normal_riding", 0) / max(1, total_w), 1) if total_w else 0.0
    aggressive_count = sum(counts.get(c, 0) for c in AGGRESSIVE_CLASSES)
    aggressive_pct = round(100.0 * aggressive_count / max(1, total_w), 1) if total_w else 0.0

    braking_events = sum(1 for e in events if e.category.value == "sudden_braking")
    accel_events = sum(1 for e in events if e.category.value == "high_acceleration")
    rot_events = sum(1 for e in events if e.category.value == "abrupt_rotation")
    crash_events = sum(1 for e in events if e.category.value == "possible_crash")

    # Main safety-score contributing factors (lowest scoring available categories)
    avail_bd = [b for b in score_breakdown if getattr(b, "available", False)]
    sorted_bd = sorted(avail_bd, key=lambda b: float(b.score))
    contributing_factors = [
        {
            "category": b.category,
            "score": round(float(b.score), 1),
            "weight": round(float(b.weight), 3),
            "impact": "high" if b.score < 50 else ("moderate" if b.score < 80 else "low"),
        }
        for b in sorted_bd[:3]
    ]

    # Overall riding behavior summary label
    if hybrid_assessment.get("assessment") in ("high_confidence_suspected_crash", "possible_crash"):
        overall_behavior = "Suspected Crash"
    elif len(anomalies) > max(3, int(total_w * 0.25)) and aggressive_pct < 20:
        overall_behavior = "Anomalous"
    elif aggressive_pct >= 20 or braking_events >= 3 or rot_events >= 3:
        overall_behavior = "Aggressive"
    elif aggressive_pct >= 8 or braking_events >= 1:
        overall_behavior = "Moderate"
    else:
        overall_behavior = "Normal"

    # Event-driven recommendations (deterministic, grounded in actual metrics)
    recommendations: List[str] = []
    if hybrid_assessment.get("assessment") in ("high_confidence_suspected_crash", "possible_crash"):
        recommendations.append(
            "Inspect the flagged high-G impact event immediately and verify rider safety before resuming operation."
        )
    if braking_events >= 2 or counts.get("harsh_braking", 0) >= 2:
        recommendations.append(
            f"{braking_events} sudden braking event(s) and {counts.get('harsh_braking', 0)} harsh-braking segment(s) detected: "
            "increase following distance and apply progressive front-rear braking."
        )
    if accel_events >= 2 or counts.get("aggressive_acceleration", 0) >= 2:
        recommendations.append(
            f"Elevated acceleration observed ({accel_events} event(s), {counts.get('aggressive_acceleration', 0)} ML segment(s)): "
            "modulate throttle smoothly on exits to improve stability and traction."
        )
    if rot_events >= 1 or counts.get("abrupt_turning", 0) >= 2:
        recommendations.append(
            f"Abrupt rotational maneuvers detected ({rot_events} event(s), {counts.get('abrupt_turning', 0)} swerving segment(s)): "
            "reduce corner entry speed and avoid sudden lane changes."
        )
    if counts.get("pothole_impact", 0) >= 1:
        recommendations.append(
            f"{counts.get('pothole_impact', 0)} road-impact/pothole signature(s) detected: "
            "note rough pavement segments and inspect suspension/tire pressure."
        )
    if len(anomalies) >= 3:
        recommendations.append(
            f"{len(anomalies)} unusual sensor window(s) flagged by Isolation Forest: "
            "verify phone/IMU mount rigidity and review highlighted timestamps in Waveform Studio."
        )
    if not recommendations:
        recommendations.append(
            "Riding telemetry remained steady and within configured thresholds. Maintain consistent speed and defensive spacing."
        )

    return {
        "overall_behavior": overall_behavior,
        "total_windows": total_w,
        "normal_riding_pct": normal_pct,
        "aggressive_riding_pct": aggressive_pct,
        "behavior_distribution": {k: int(v) for k, v in counts.items()},
        "harsh_braking_events": braking_events,
        "high_acceleration_events": accel_events,
        "abrupt_rotation_events": rot_events,
        "suspected_crash_events": crash_events,
        "anomaly_count": len(anomalies),
        "safety_score": round(float(safety_score), 1),
        "risk_classification": risk_classification,
        "contributing_factors": contributing_factors,
        "recommendations": recommendations,
    }


def run_ml_analysis(
    enriched_df: pd.DataFrame,
    events: List[DetectedEvent],
    accident_result: AccidentDetectionResult,
    safety_score: float,
    risk_classification: str,
    score_breakdown: List[Any],
) -> Dict[str, Any]:
    """
    Execute Phase 3 hybrid AI/ML inference on a processed trip DataFrame.
    Gracefully falls back to rule-based summary if models are unavailable/corrupted.
    """
    rf_model, if_model, metadata = model_manager.get_models()
    model_status = model_manager.get_status()

    features_df, window_meta = extract_sliding_windows(enriched_df, window_seconds=2.5, stride_seconds=1.25)
    validation = validate_feature_matrix(features_df)

    # Global RF importances map
    fi_map: Dict[str, float] = {}
    if metadata and metadata.get("feature_importance"):
        fi_map = {item["feature"]: float(item["importance"]) for item in metadata["feature_importance"]}

    scaler_means = None
    scaler_stds = None
    if rf_model is not None and hasattr(rf_model, "named_steps") and "scaler" in rf_model.named_steps:
        scaler = rf_model.named_steps["scaler"]
        scaler_means = getattr(scaler, "mean_", None)
        scaler_stds = getattr(scaler, "scale_", None)

    window_predictions: List[Dict[str, Any]] = []
    anomalies: List[Dict[str, Any]] = []

    if rf_model is not None and validation["valid"]:
        rf_preds = rf_model.predict(features_df)
        rf_probas = rf_model.predict_proba(features_df)
        rf_classes = list(rf_model.classes_)
    else:
        rf_preds = None
        rf_probas = None
        rf_classes = []

    if if_model is not None and validation["valid"]:
        if_preds = if_model.predict(features_df)  # 1 normal, -1 anomaly
        if_raw_scores = if_model.decision_function(features_df)  # lower = more anomalous
    else:
        if_preds = None
        if_raw_scores = None

    X_np = features_df.to_numpy(dtype=float) if len(features_df) else np.empty((0, len(ML_FEATURE_NAMES)))

    for i, wm in enumerate(window_meta):
        if rf_preds is not None:
            pred_cls = str(rf_preds[i])
            proba_vec = rf_probas[i]
            prob_map = {cls: round(float(p), 4) for cls, p in zip(rf_classes, proba_vec)}
            confidence = round(float(np.max(proba_vec)), 4)
        else:
            pred_cls = "normal_riding"
            prob_map = {}
            confidence = None

        if if_preds is not None:
            is_anom = bool(if_preds[i] == -1)
            # Invert & squash decision_function roughly to [0, 1] for intuitive display
            raw_s = float(if_raw_scores[i])
            anom_score = round(float(np.clip(0.5 - raw_s * 2.5, 0.0, 1.0)), 4)
        else:
            is_anom = False
            anom_score = None

        top_features = _explain_window(X_np[i], fi_map, scaler_means, scaler_stds, top_k=4) if len(X_np) else []

        wp = {
            **wm,
            "predicted_class": pred_cls,
            "predicted_label": BEHAVIOR_DISPLAY.get(pred_cls, pred_cls),
            "class_probabilities": prob_map,
            "ml_confidence": confidence,
            "is_anomaly": is_anom,
            "anomaly_score": anom_score,
            "top_features": top_features,
        }
        window_predictions.append(wp)

        if is_anom:
            anomalies.append({
                "window_index": wm["window_index"],
                "start_row": wm["start_row"],
                "end_row": wm["end_row"],
                "row_index": wm["row_index"],
                "timestamp": wm.get("timestamp"),
                "gps_lat": wm.get("gps_lat"),
                "gps_lon": wm.get("gps_lon"),
                "anomaly_score": anom_score,
                "classification": "anomaly",
                "predicted_behavior": pred_cls,
                "top_features": top_features[:3],
                "note": "Unusual sensor pattern detected (an anomaly is NOT automatically an accident).",
            })

    # Attach Explainable AI enrichment to each rule-based event (non-destructive)
    event_explanations: Dict[str, Dict[str, Any]] = {}
    ml_crash_windows = [w for w in window_predictions if w["predicted_class"] == "suspected_crash"]
    ml_pothole_windows = [w for w in window_predictions if w["predicted_class"] == "pothole_impact"]

    for ev in events:
        # Match overlapping or nearest window
        nearest_w = None
        if window_predictions:
            overlapping = [w for w in window_predictions if w["start_row"] <= ev.row_index <= w["end_row"]]
            if overlapping:
                nearest_w = max(overlapping, key=lambda w: w["anomaly_score"] or 0.0)
            else:
                nearest_w = min(window_predictions, key=lambda w: abs(w["row_index"] - ev.row_index))

        if nearest_w:
            pred_label = nearest_w["predicted_label"]
            conf_pct = f"{nearest_w['ml_confidence'] * 100:.0f}%" if nearest_w["ml_confidence"] is not None else "N/A"
            top_feats = nearest_w["top_features"][:3]
            feat_summary = ", ".join(f"{f['label']}={f['observed_value']}" for f in top_feats)
            explanation_text = (
                f"Rule detector flagged '{ev.category.value.replace('_', ' ')}' ({ev.severity.value}). "
                f"ML classifier labeled this segment '{pred_label}' (model confidence {conf_pct}). "
                f"Key drivers: {feat_summary}."
            )
            ex = {
                "event_id": ev.id,
                "predicted_class": nearest_w["predicted_class"],
                "predicted_label": pred_label,
                "ml_confidence": nearest_w["ml_confidence"],
                "anomaly_score": nearest_w["anomaly_score"],
                "is_anomaly": nearest_w["is_anomaly"],
                "top_features": top_feats,
                "rule_thresholds": _relevant_rule_thresholds(ev.category.value),
                "rule_evidence": ev.description,
                "explanation": explanation_text,
            }
            event_explanations[ev.id] = ex
            if ev.supporting_data is None:
                ev.supporting_data = {}
            ev.supporting_data["ml_explain"] = {
                "predicted_class": ex["predicted_class"],
                "predicted_label": ex["predicted_label"],
                "ml_confidence": ex["ml_confidence"],
                "anomaly_score": ex["anomaly_score"],
                "is_anomaly": ex["is_anomaly"],
                "top_features": top_feats,
                "explanation": explanation_text,
            }

    # Post-impact inactivity verification on severe events
    severe_events = [e for e in events if e.category.value in ("possible_crash", "suspected_impact") or e.severity.value == "critical"]
    post_impact_checks = []
    any_inactivity = False
    for se in severe_events[:5]:
        check = _verify_post_impact_inactivity(enriched_df, se.row_index)
        check["event_id"] = se.id
        check["row_index"] = se.row_index
        post_impact_checks.append(check)
        if check["inactivity_detected"]:
            any_inactivity = True

    # Hybrid Accident Decision Engine
    # NEVER allows ML to silently override strong rule-based safety evidence!
    rule_detected = bool(accident_result.detected)
    rule_critical = bool(accident_result.emergency_criteria_met)
    ml_crash_count = len(ml_crash_windows)
    pothole_count = len(ml_pothole_windows)
    strong_ml_crash = any((w["ml_confidence"] or 0.0) >= 0.65 for w in ml_crash_windows)

    reasons = []
    if rule_critical:
        reasons.append("Rule-based detector flagged critical crash-threshold exceedance.")
    elif rule_detected:
        reasons.append("Rule-based multi-signal detector flagged suspected impact evidence.")
    if ml_crash_count > 0:
        max_conf = max((w["ml_confidence"] or 0.0) for w in ml_crash_windows)
        reasons.append(f"Random Forest classified {ml_crash_count} segment(s) as suspected crash (max model confidence {max_conf * 100:.0f}%).")
    if pothole_count > 0:
        reasons.append(f"Random Forest identified {pothole_count} pothole/road-impact segment(s).")
    if any_inactivity:
        reasons.append("Post-impact inactivity verification detected near-stationary rider state after severe event.")
    if anomalies:
        reasons.append(f"Isolation Forest flagged {len(anomalies)} anomalous sensor window(s) (not automatically a crash).")

    if (rule_critical and (strong_ml_crash or any_inactivity)) or (rule_detected and strong_ml_crash and any_inactivity):
        assessment = "high_confidence_suspected_crash"
        emergency_recommended = True
    elif rule_critical or rule_detected or strong_ml_crash:
        assessment = "possible_crash"
        emergency_recommended = rule_critical
    elif pothole_count > 0:
        assessment = "road_impact_pothole"
        emergency_recommended = False
    elif any(w["predicted_class"] in AGGRESSIVE_CLASSES for w in window_predictions):
        assessment = "harsh_maneuver"
        emergency_recommended = False
    else:
        assessment = "normal_riding"
        emergency_recommended = False

    if not reasons:
        reasons.append("No crash, severe impact, or strong anomaly signals detected across rules or ML models.")

    hybrid_assessment = {
        "assessment": assessment,
        "assessment_label": assessment.replace("_", " ").title(),
        "rule_based_detected": rule_detected,
        "rule_based_critical": rule_critical,
        "ml_crash_segments": ml_crash_count,
        "pothole_segments": pothole_count,
        "post_impact_inactivity": any_inactivity,
        "post_impact_checks": post_impact_checks,
        "emergency_recommended": emergency_recommended,
        "reasons": reasons,
        "disclaimer": (
            "ML confidence reflects classifier certainty on synthetic experimental features, "
            "NOT the real-world probability of an accident. Rule-based safety evidence is never overridden."
        ),
    }

    behavior_report = _build_behavior_report(
        safety_score=safety_score,
        risk_classification=risk_classification,
        window_predictions=window_predictions,
        anomalies=anomalies,
        events=events,
        hybrid_assessment=hybrid_assessment,
        score_breakdown=score_breakdown,
    )

    confidences = [w["ml_confidence"] for w in window_predictions if w["ml_confidence"] is not None]
    avg_confidence = round(float(np.mean(confidences)), 4) if confidences else None
    anom_scores = [w["anomaly_score"] for w in window_predictions if w["anomaly_score"] is not None]
    max_anom_score = round(float(np.max(anom_scores)), 4) if anom_scores else None

    return {
        "model_status": model_status,
        "feature_validation": validation,
        "avg_ml_confidence": avg_confidence,
        "max_anomaly_score": max_anom_score,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
        "window_predictions": window_predictions[:250],  # cap stored window count for DB efficiency
        "event_explanations": event_explanations,
        "hybrid_assessment": hybrid_assessment,
        "behavior_report": behavior_report,
    }
