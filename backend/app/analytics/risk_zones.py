"""
RIDERGUARD GPS Risk-Zone Clustering & Trip Metrics (Phase 2)
Uses Haversine-metric DBSCAN (scikit-learn) to cluster real GPS-tagged riding
events across historical trips into low / medium / high risk zones.

Strict rule: Never fabricate GPS coordinates. When insufficient valid GPS-tagged
events exist, return an empty cluster list with a clear explanation.
"""
import math
import numpy as np
from typing import List, Dict, Any, Optional
from sklearn.cluster import DBSCAN

EARTH_RADIUS_KM = 6371.0088

SEVERITY_WEIGHT = {
    "low": 1.0,
    "medium": 2.0,
    "high": 4.0,
    "critical": 8.0,
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two decimal-degree coordinates in kilometers."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def is_valid_coord(lat: Any, lon: Any) -> bool:
    if lat is None or lon is None:
        return False
    try:
        lf, lof = float(lat), float(lon)
    except (ValueError, TypeError):
        return False
    if math.isnan(lf) or math.isnan(lof):
        return False
    return -90.0 <= lf <= 90.0 and -180.0 <= lof <= 180.0


def compute_route_distance_km(gps_points: List[Dict[str, Any]]) -> float:
    """Compute total polyline distance in km from ordered GPS points."""
    valid = [p for p in gps_points if is_valid_coord(p.get("lat"), p.get("lon"))]
    if len(valid) < 2:
        return 0.0
    total = 0.0
    for i in range(1, len(valid)):
        total += haversine_km(
            float(valid[i - 1]["lat"]),
            float(valid[i - 1]["lon"]),
            float(valid[i]["lat"]),
            float(valid[i]["lon"]),
        )
    return round(total, 3)


def compute_trip_duration_seconds(time_series: List[Dict[str, Any]], gps_points: List[Dict[str, Any]]) -> float:
    """Compute trip duration in seconds from timestamps when available."""
    from datetime import datetime

    source = time_series if time_series else gps_points
    timestamps = []
    for pt in source:
        ts = pt.get("timestamp")
        if not ts:
            continue
        try:
            timestamps.append(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
        except ValueError:
            continue
    if len(timestamps) < 2:
        return 0.0
    return max(0.0, (timestamps[-1] - timestamps[0]).total_seconds())


def cluster_risk_zones(
    tagged_events: List[Dict[str, Any]],
    eps_meters: float = 150.0,
    min_samples: int = 2,
) -> Dict[str, Any]:
    """
    Cluster GPS-tagged safety events using DBSCAN with haversine metric.

    Each item in tagged_events should contain:
      - lat, lon (decimal degrees)
      - analysis_id (trip ID)
      - category (event category)
      - severity (low|medium|high|critical)
      - timestamp (optional)
      - filename (optional)
    """
    valid_events = [e for e in tagged_events if is_valid_coord(e.get("lat"), e.get("lon"))]

    if len(valid_events) < min_samples:
        return {
            "zones": [],
            "total_gps_events": len(valid_events),
            "algorithm": "DBSCAN_haversine",
            "eps_meters": eps_meters,
            "min_samples": min_samples,
            "sufficient_data": False,
            "message": (
                f"Insufficient GPS-tagged events ({len(valid_events)}) to identify risk zones. "
                f"At least {min_samples} geo-located events are required."
            ),
        }

    coords_rad = np.radians([[float(e["lat"]), float(e["lon"])] for e in valid_events])
    eps_rad = (eps_meters / 1000.0) / EARTH_RADIUS_KM

    clustering = DBSCAN(eps=eps_rad, min_samples=min_samples, metric="haversine")
    labels = clustering.fit_predict(coords_rad)

    clusters: Dict[int, List[Dict[str, Any]]] = {}
    for ev, label in zip(valid_events, labels):
        if label == -1:
            continue  # noise point
        clusters.setdefault(int(label), []).append(ev)

    zones: List[Dict[str, Any]] = []
    for cluster_id, items in clusters.items():
        lats = [float(i["lat"]) for i in items]
        lons = [float(i["lon"]) for i in items]
        center_lat = float(np.mean(lats))
        center_lon = float(np.mean(lons))

        # Cluster radius in meters (max distance from centroid, minimum 35m for visibility)
        max_dist_m = max(
            (haversine_km(center_lat, center_lon, lat, lon) * 1000.0 for lat, lon in zip(lats, lons)),
            default=0.0,
        )
        radius_m = max(35.0, round(max_dist_m, 1))

        trip_ids = sorted({str(i.get("analysis_id", "")) for i in items if i.get("analysis_id")})
        severity_counts: Dict[str, int] = {"low": 0, "medium": 0, "high": 0, "critical": 0}
        category_counts: Dict[str, int] = {}
        weighted_score = 0.0

        for item in items:
            sev = str(item.get("severity", "low")).lower()
            cat = str(item.get("category", "unknown")).lower()
            if sev in severity_counts:
                severity_counts[sev] += 1
            category_counts[cat] = category_counts.get(cat, 0) + 1
            weighted_score += SEVERITY_WEIGHT.get(sev, 1.0)

        # Normalize intensity 0-100 (soft saturation)
        intensity = min(100.0, round(weighted_score * 8.0, 1))
        if severity_counts["critical"] > 0 or intensity >= 65.0:
            risk_level = "high"
        elif severity_counts["high"] > 0 or intensity >= 35.0:
            risk_level = "medium"
        else:
            risk_level = "low"

        top_category = max(category_counts.items(), key=lambda kv: kv[1])[0] if category_counts else "unknown"

        zones.append({
            "zone_id": f"zone-{cluster_id + 1}",
            "center_lat": round(center_lat, 6),
            "center_lon": round(center_lon, 6),
            "radius_meters": radius_m,
            "event_count": len(items),
            "trip_count": len(trip_ids),
            "trip_ids": trip_ids,
            "risk_intensity": intensity,
            "risk_level": risk_level,
            "severity_counts": severity_counts,
            "category_counts": category_counts,
            "dominant_category": top_category,
        })

    # Sort highest risk first
    zones.sort(key=lambda z: (z["risk_intensity"], z["event_count"]), reverse=True)

    return {
        "zones": zones,
        "total_gps_events": len(valid_events),
        "clustered_events": sum(z["event_count"] for z in zones),
        "noise_events": len(valid_events) - sum(z["event_count"] for z in zones),
        "algorithm": "DBSCAN_haversine",
        "eps_meters": eps_meters,
        "min_samples": min_samples,
        "sufficient_data": True,
        "message": (
            f"Identified {len(zones)} risk zone(s) from {len(valid_events)} GPS-tagged event(s)."
            if zones
            else f"No dense clusters found across {len(valid_events)} GPS-tagged event(s) (eps={eps_meters}m, min_samples={min_samples})."
        ),
    }
