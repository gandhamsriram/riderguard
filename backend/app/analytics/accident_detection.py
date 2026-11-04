"""
RIDERGUARD Accident Detection
Evaluates sensor data for crash-like events, separate from general riding risk scoring.

Detection Method: Rule-Based Multi-Signal Analysis (v0.1)

This module is logically separate from the general safety score.
A low safety score does NOT automatically trigger emergency response.
A high safety score does NOT suppress a credible crash-like event.

The detector looks for crash-like patterns:
1. Extreme acceleration magnitude (≥ crash_threshold)
2. Combined high acceleration + high rotation (impact-like)
3. Sudden speed drop followed by abnormal sensor readings
4. Multiple concurrent high-severity events in a short window

Important limitations:
- This is a prototype using configurable thresholds, NOT a validated crash detector
- False positives and false negatives are expected
- A single sensor spike alone receives lower confidence
- The system cannot distinguish between a crash and other high-g events
  (e.g., riding over a pothole, sensor malfunction)
"""
import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional
from app.schemas.models import (
    AccidentDetectionResult,
    DetectedEvent,
    EventCategory,
    EventSeverity,
)
from app.core.config import settings


def detect_accidents(
    enriched_df: pd.DataFrame,
    features: Dict[str, Any],
    all_events: List[DetectedEvent],
    config: Optional[Dict[str, Any]] = None,
) -> AccidentDetectionResult:
    """
    Evaluate whether crash-like events are present in the data.
    This analysis is SEPARATE from the general riding safety score.

    Returns an AccidentDetectionResult with detection details and evidence.
    """
    if config is None:
        config = {
            "crash_threshold_g": settings.CRASH_THRESHOLD_G,
            "suspected_impact_g": settings.SUSPECTED_IMPACT_G,
            "abrupt_rotation_dps": settings.ABRUPT_ROTATION_THRESHOLD_DPS,
        }

    crash_events: List[DetectedEvent] = []
    evidence_parts: List[str] = []
    max_severity = EventSeverity.LOW

    # 1. Check for extreme acceleration events (possible crash)
    crash_like = [
        e for e in all_events
        if e.category == EventCategory.POSSIBLE_CRASH
    ]
    if crash_like:
        crash_events.extend(crash_like)
        max_severity = EventSeverity.CRITICAL
        evidence_parts.append(
            f"{len(crash_like)} reading(s) with acceleration magnitude exceeding "
            f"the crash threshold ({config['crash_threshold_g']}g)."
        )

    # 2. Check for suspected impact events
    impact_events = [
        e for e in all_events
        if e.category == EventCategory.SUSPECTED_IMPACT
        and e.severity in (EventSeverity.HIGH, EventSeverity.CRITICAL)
    ]
    if impact_events:
        crash_events.extend(impact_events)
        if max_severity != EventSeverity.CRITICAL:
            max_severity = EventSeverity.HIGH
        evidence_parts.append(
            f"{len(impact_events)} suspected impact event(s) with combined "
            f"high acceleration and rotation."
        )

    # 3. Check for concentrated high-severity events in a time window
    high_severity_events = [
        e for e in all_events
        if e.severity in (EventSeverity.HIGH, EventSeverity.CRITICAL)
    ]
    if len(high_severity_events) >= 3:
        # Check if any 3+ events are within a small row window
        row_indices = sorted([e.row_index for e in high_severity_events])
        for i in range(len(row_indices) - 2):
            window = row_indices[i + 2] - row_indices[i]
            if window <= 10:  # Within 10 samples
                evidence_parts.append(
                    f"Cluster of {len(high_severity_events)} high-severity events "
                    f"detected within a narrow window of samples."
                )
                if max_severity != EventSeverity.CRITICAL:
                    max_severity = EventSeverity.HIGH
                break

    # 4. Check for sudden speed drop followed by sensor anomaly
    speed_anomalies = [
        e for e in all_events
        if e.category == EventCategory.SPEED_ANOMALY
        and e.severity in (EventSeverity.HIGH, EventSeverity.CRITICAL)
    ]
    if speed_anomalies:
        for speed_event in speed_anomalies:
            # Check if there's an acceleration or rotation event near the speed drop
            nearby_accel = [
                e for e in all_events
                if e.category in (EventCategory.HIGH_ACCELERATION, EventCategory.SUSPECTED_IMPACT)
                and abs(e.row_index - speed_event.row_index) <= 5
            ]
            if nearby_accel:
                if speed_event not in crash_events:
                    crash_events.append(speed_event)
                crash_events.extend([e for e in nearby_accel if e not in crash_events])
                evidence_parts.append(
                    f"Sudden speed drop at row {speed_event.row_index} coincides with "
                    f"elevated acceleration readings."
                )
                if max_severity != EventSeverity.CRITICAL:
                    max_severity = EventSeverity.HIGH

    # Determine result
    detected = len(crash_events) > 0
    emergency_criteria = max_severity == EventSeverity.CRITICAL

    if not detected:
        evidence_summary = "No crash-like events detected in the analyzed data."
    else:
        # Add nuance for single-spike events
        if len(crash_events) == 1 and crash_events[0].category == EventCategory.POSSIBLE_CRASH:
            evidence_parts.append(
                "Note: A single acceleration spike alone may have multiple causes "
                "(sensor malfunction, riding over an obstacle, device displacement). "
                "Additional corroborating signals would increase confidence."
            )
        evidence_summary = " ".join(evidence_parts)

    return AccidentDetectionResult(
        detected=detected,
        events=crash_events,
        severity=max_severity if detected else None,
        evidence_summary=evidence_summary,
        detection_method="rule_based_multi_signal_v0.1",
        emergency_criteria_met=emergency_criteria,
    )
