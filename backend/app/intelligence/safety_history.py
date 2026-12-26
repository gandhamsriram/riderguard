"""
RIDERGUARD Safety Score History & Trend Analytics (Phase 6)
Aggregates actual saved trip/session scores into daily, weekly, and monthly
buckets with period-over-period improvement percentages and risk distribution.
Never fabricates scores for missing periods or insufficient data.
"""
from datetime import datetime
from typing import Dict, List, Any, Optional
import numpy as np


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _bucket_key(dt: datetime, period: str) -> str:
    if period == "weekly":
        iso = dt.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    if period == "monthly":
        return f"{dt.year}-{dt.month:02d}"
    return f"{dt.year}-{dt.month:02d}-{dt.day:02d}"


def compute_safety_history(
    analyses: List[Dict[str, Any]],
    period: str = "daily",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute aggregated historical safety metrics strictly from real stored records."""
    period = period if period in ("daily", "weekly", "monthly") else "daily"
    start_dt = _parse_iso(start_date) if start_date else None
    end_dt = _parse_iso(end_date) if end_date else None

    valid_records: List[Dict[str, Any]] = []
    for a in analyses:
        score = a.get("safety_score")
        dt = _parse_iso(a.get("created_at"))
        if score is None or dt is None:
            continue
        if a.get("risk_classification") == "insufficient_data":
            continue
        if start_dt and dt.replace(tzinfo=None) < start_dt.replace(tzinfo=None):
            continue
        if end_dt and dt.replace(tzinfo=None) > end_dt.replace(tzinfo=None):
            continue
        valid_records.append({
            "id": a["id"],
            "dt": dt,
            "score": float(score),
            "risk_classification": a.get("risk_classification") or "unknown",
            "event_count": int(a.get("event_count") or 0),
        })

    if not valid_records:
        return {
            "period": period,
            "total_trips": 0,
            "buckets": [],
            "average_score": None,
            "highest_score": None,
            "lowest_score": None,
            "improvement_pct": None,
            "trend": "insufficient_data",
            "risk_distribution": {},
            "period_comparison": None,
            "message": "No valid historical trip scores available for the selected range.",
        }

    valid_records.sort(key=lambda r: r["dt"])

    buckets_map: Dict[str, List[Dict[str, Any]]] = {}
    risk_dist: Dict[str, int] = {}
    for rec in valid_records:
        key = _bucket_key(rec["dt"], period)
        buckets_map.setdefault(key, []).append(rec)
        rc = rec["risk_classification"]
        risk_dist[rc] = risk_dist.get(rc, 0) + 1

    buckets = []
    for key in sorted(buckets_map.keys()):
        items = buckets_map[key]
        sc = [i["score"] for i in items]
        buckets.append({
            "label": key,
            "trip_count": len(items),
            "avg_score": round(float(np.mean(sc)), 1),
            "min_score": round(float(np.min(sc)), 1),
            "max_score": round(float(np.max(sc)), 1),
            "total_events": sum(i["event_count"] for i in items),
        })

    all_scores = [r["score"] for r in valid_records]
    avg_score = round(float(np.mean(all_scores)), 1)
    highest = round(float(np.max(all_scores)), 1)
    lowest = round(float(np.min(all_scores)), 1)

    # Compare first half vs second half (or previous bucket vs latest bucket)
    improvement_pct = None
    period_comparison = None
    trend = "stable"
    if len(valid_records) >= 2:
        mid = len(valid_records) // 2
        prev_avg = float(np.mean([r["score"] for r in valid_records[:mid]]))
        curr_avg = float(np.mean([r["score"] for r in valid_records[mid:]]))
        delta = round(curr_avg - prev_avg, 1)
        improvement_pct = round((delta / prev_avg) * 100.0, 1) if prev_avg > 0 else None
        if delta > 2.0:
            trend = "improving"
        elif delta < -2.0:
            trend = "declining"
        period_comparison = {
            "previous_period_avg": round(prev_avg, 1),
            "current_period_avg": round(curr_avg, 1),
            "score_delta": delta,
            "improvement_pct": improvement_pct,
        }

    return {
        "period": period,
        "total_trips": len(valid_records),
        "buckets": buckets,
        "average_score": avg_score,
        "highest_score": highest,
        "lowest_score": lowest,
        "improvement_pct": improvement_pct,
        "trend": trend,
        "risk_distribution": risk_dist,
        "period_comparison": period_comparison,
        "message": f"Aggregated {len(valid_records)} trip(s) across {len(buckets)} {period} bucket(s).",
    }
