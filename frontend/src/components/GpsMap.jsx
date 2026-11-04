import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { MapPin, Navigation, AlertTriangle, Compass, ShieldAlert, Layers } from 'lucide-react';

export default function GpsMap({ gpsPoints = [], events = [], onTriggerEmergency }) {
  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const [mapStats, setMapStats] = useState({ distanceKm: 0, avgSpeed: 0, pointCount: 0 });

  useEffect(() => {
    if (!mapContainerRef.current) return;
    if (!gpsPoints || gpsPoints.length === 0) return;

    // Filter valid lat/lon
    const validPoints = gpsPoints.filter(
      p => p.lat != null && p.lon != null && !isNaN(p.lat) && !isNaN(p.lon) &&
           p.lat >= -90 && p.lat <= 90 && p.lon >= -180 && p.lon <= 180
    );

    if (validPoints.length === 0) return;

    // Calculate approximate distance
    let totalDist = 0;
    for (let i = 1; i < validPoints.length; i++) {
      const p1 = validPoints[i - 1];
      const p2 = validPoints[i];
      // Haversine
      const R = 6371; // Earth radius in km
      const dLat = (p2.lat - p1.lat) * (Math.PI / 180);
      const dLon = (p2.lon - p1.lon) * (Math.PI / 180);
      const a =
        Math.sin(dLat / 2) * Math.sin(dLat / 2) +
        Math.cos(p1.lat * (Math.PI / 180)) * Math.cos(p2.lat * (Math.PI / 180)) *
        Math.sin(dLon / 2) * Math.sin(dLon / 2);
      const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
      totalDist += R * c;
    }

    setMapStats({
      distanceKm: totalDist,
      pointCount: validPoints.length,
    });

    // Clean up previous map if exists
    if (mapInstanceRef.current) {
      mapInstanceRef.current.remove();
      mapInstanceRef.current = null;
    }

    const startPt = validPoints[0];
    const map = L.map(mapContainerRef.current, {
      zoomControl: true,
      attributionControl: false,
    }).setView([startPt.lat, startPt.lon], 14);

    mapInstanceRef.current = map;

    // Sleek Dark Matter CartoDB Tiles
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      maxZoom: 19,
      subdomains: 'abcd',
    }).addTo(map);

    // Draw route polyline with cyan glow
    const latLngs = validPoints.map(p => [p.lat, p.lon]);
    const routeLine = L.polyline(latLngs, {
      color: '#06b6d4',
      weight: 4,
      opacity: 0.85,
      smoothFactor: 1,
    }).addTo(map);

    // Fit bounds to entire route
    map.fitBounds(routeLine.getBounds(), { padding: [40, 40] });

    // Start Marker (Green)
    const startIcon = L.divIcon({
      className: 'custom-map-marker',
      html: `<div style="background: #10b981; width: 14px; height: 14px; border-radius: 50%; border: 3px solid #ffffff; box-shadow: 0 0 10px #10b981;"></div>`,
      iconSize: [14, 14],
      iconAnchor: [7, 7],
    });
    L.marker([startPt.lat, startPt.lon], { icon: startIcon })
      .bindPopup(`<strong style="color: #0f172a;">Trip Origin</strong><br><span style="font-size: 11px; color: #475569;">${startPt.timestamp || 'Start point'}</span>`)
      .addTo(map);

    // End Marker
    const endPt = validPoints[validPoints.length - 1];
    const endIcon = L.divIcon({
      className: 'custom-map-marker',
      html: `<div style="background: #3b82f6; width: 14px; height: 14px; border-radius: 50%; border: 3px solid #ffffff; box-shadow: 0 0 10px #3b82f6;"></div>`,
      iconSize: [14, 14],
      iconAnchor: [7, 7],
    });
    L.marker([endPt.lat, endPt.lon], { icon: endIcon })
      .bindPopup(`<strong style="color: #0f172a;">Trip Destination</strong><br><span style="font-size: 11px; color: #475569;">${endPt.timestamp || 'Final point'}</span>`)
      .addTo(map);

    // Overlay severe crash/impact events on map
    const severeEvents = events.filter(
      e => e.severity === 'critical' || e.severity === 'high'
    );

    severeEvents.forEach(evt => {
      // Find nearest GPS point by row_index
      const match = validPoints.find(p => p.row_index === evt.row_index) ||
                    validPoints[Math.min(evt.row_index || 0, validPoints.length - 1)];

      if (match) {
        const pulseIcon = L.divIcon({
          className: 'crash-pulse-marker',
          html: `<div style="background: #ef4444; width: 18px; height: 18px; border-radius: 50%; border: 3px solid #ffffff; box-shadow: 0 0 16px #ef4444; animation: ping 1.5s cubic-bezier(0, 0, 0.2, 1) infinite;"></div>`,
          iconSize: [18, 18],
          iconAnchor: [9, 9],
        });

        const popupContent = `
          <div style="font-family: Inter, sans-serif; min-width: 180px; color: #0f172a;">
            <div style="font-weight: 700; color: #dc2626; font-size: 13px; margin-bottom: 4px;">
              ⚠️ ${evt.category.replace(/_/g, ' ').toUpperCase()}
            </div>
            <div style="font-size: 11px; color: #334155; margin-bottom: 6px;">
              ${evt.description}
            </div>
            <div style="font-size: 10px; font-family: monospace; color: #64748b;">
              Lat: ${match.lat.toFixed(5)}, Lon: ${match.lon.toFixed(5)}
            </div>
          </div>
        `;

        L.marker([match.lat, match.lon], { icon: pulseIcon })
          .bindPopup(popupContent)
          .addTo(map);
      }
    });

    return () => {
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
    };
  }, [gpsPoints, events]);

  if (!gpsPoints || gpsPoints.length === 0) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '4rem 1rem', color: 'var(--text-muted)' }}>
        <MapPin size={48} style={{ margin: '0 auto 1rem', opacity: 0.4 }} />
        <h3 style={{ fontFamily: 'var(--font-display)', color: 'var(--text-main)', marginBottom: '0.5rem' }}>
          GPS Spatial Telemetry Not Present
        </h3>
        <p style={{ fontSize: '0.875rem', maxWidth: '480px', margin: '0 auto' }}>
          This dataset does not contain mapped Latitude and Longitude channels. The analytical pipeline continued using IMU accelerometer and gyroscope channels.
        </p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Map Control Bar & Trip Stats */}
      <div className="card" style={{ padding: '1rem 1.5rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Navigation size={18} color="var(--accent-cyan)" />
              <div>
                <div style={{ fontSize: '0.725rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>GPS Route Distance</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '1.1rem', color: 'var(--text-main)' }}>
                  {mapStats.distanceKm.toFixed(2)} km
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Compass size={18} color="var(--accent-purple)" />
              <div>
                <div style={{ fontSize: '0.725rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Spatial Coordinates</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '1.1rem', color: 'var(--text-main)' }}>
                  {mapStats.pointCount.toLocaleString()} fixes
                </div>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#10b981' }} /> Origin
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#3b82f6' }} /> Destination
            </span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <span style={{ width: '10px', height: '10px', borderRadius: '50%', background: '#ef4444' }} /> High-G Impact Flag
            </span>
          </div>
        </div>
      </div>

      {/* Leaflet Map Card */}
      <div className="card" style={{ padding: '0.75rem' }}>
        <div ref={mapContainerRef} className="map-container" id="riderguard-leaflet-map" />
      </div>
    </div>
  );
}
