"""
RIDERGUARD Smart Geo-Fencing Engine (Phase 6)
Evaluates ordered GPS coordinates against SQLite-persisted geofences using
Haversine distance. Prevents duplicate alerts while a rider remains inside
a zone and strictly tags `gps_source` as `real` or `simulated`.
"""
from typing import Dict, List, Any
from app.analytics.risk_zones import haversine_km, is_valid_coord


def evaluate_geofences_for_track(
    geofences: List[Dict[str, Any]],
    gps_points: List[Dict[str, Any]],
    gps_source: str = "real",
    analysis_id: str = "",
) -> List[Dict[str, Any]]:
    """
    Detect geofence entry and exit transitions along a GPS track.
    Avoids emitting duplicate alerts while remaining inside a zone.
    Never mixes simulated and real GPS labels.
    """
    enabled_zones = [z for z in geofences if z.get("enabled", True)]
    valid_pts = [p for p in gps_points if is_valid_coord(p.get("lat"), p.get("lon"))]
    if not enabled_zones or not valid_pts:
        return []

    source_tag = "simulated" if gps_source == "simulated" else "real"
    transitions: List[Dict[str, Any]] = []

    for zone in enabled_zones:
        zlat = float(zone["center_lat"])
        zlon = float(zone["center_lon"])
        radius_m = float(zone["radius_meters"])
        was_inside = False

        for pt in valid_pts:
            plat = float(pt["lat"])
            plon = float(pt["lon"])
            dist_m = haversine_km(zlat, zlon, plat, plon) * 1000.0
            is_inside = dist_m <= radius_m

            if is_inside and not was_inside:
                transitions.append({
                    "geofence_id": zone["id"],
                    "geofence_name": zone["name"],
                    "analysis_id": analysis_id,
                    "event_type": "enter",
                    "gps_lat": round(plat, 6),
                    "gps_lon": round(plon, 6),
                    "gps_source": source_tag,
                    "distance_meters": round(dist_m, 1),
                    "timestamp": pt.get("timestamp"),
                })
                was_inside = True
            elif not is_inside and was_inside:
                transitions.append({
                    "geofence_id": zone["id"],
                    "geofence_name": zone["name"],
                    "analysis_id": analysis_id,
                    "event_type": "exit",
                    "gps_lat": round(plat, 6),
                    "gps_lon": round(plon, 6),
                    "gps_source": source_tag,
                    "distance_meters": round(dist_m, 1),
                    "timestamp": pt.get("timestamp"),
                })
                was_inside = False

    return transitions
