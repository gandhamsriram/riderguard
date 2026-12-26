import React, { useEffect, useRef, useState, useMemo } from 'react';
import L from 'leaflet';
import {
  MapPin,
  Navigation,
  Compass,
  Play,
  Pause,
  RotateCcw,
  Layers,
  AlertTriangle
} from 'lucide-react';
import { getRiskZones } from '../api';

const SEGMENT_COLORS = {
  low: '#10b981',
  medium: '#06b6d4',
  high: '#f59e0b',
  critical: '#ef4444',
};

const ZONE_COLORS = {
  low: { stroke: '#10b981', fill: '#10b981' },
  medium: { stroke: '#f59e0b', fill: '#f59e0b' },
  high: { stroke: '#ef4444', fill: '#ef4444' },
};

const SEVERITY_RANK = { low: 1, medium: 2, high: 3, critical: 4 };

function matchEventToGps(evt, validPoints) {
  const sd = evt.supporting_data || {};
  if (
    sd.gps_lat != null && sd.gps_lon != null &&
    !isNaN(sd.gps_lat) && !isNaN(sd.gps_lon) &&
    sd.gps_lat >= -90 && sd.gps_lat <= 90 &&
    sd.gps_lon >= -180 && sd.gps_lon <= 180
  ) {
    return { lat: Number(sd.gps_lat), lon: Number(sd.gps_lon) };
  }
  if (evt.id) {
    const byId = validPoints.find(p => p.event_id === evt.id);
    if (byId) return byId;
  }
  if (evt.row_index != null) {
    const byRow = validPoints.find(p => p.row_index === evt.row_index);
    if (byRow) return byRow;
  }
  if (evt.timestamp) {
    const byTs = validPoints.find(p => p.timestamp === evt.timestamp);
    if (byTs) return byTs;
  }
  if (evt.row_index != null && validPoints.length) {
    let best = null;
    let bestDiff = Infinity;
    for (const pt of validPoints) {
      if (pt.row_index == null) continue;
      const diff = Math.abs(pt.row_index - evt.row_index);
      if (diff < bestDiff) {
        bestDiff = diff;
        best = pt;
      }
    }
    return best;
  }
  return null;
}

export default function GpsMap({
  gpsPoints = [],
  events = [],
  selectedEvent = null,
  onSelectEvent = null,
}) {
  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const layerGroupsRef = useRef({ route: null, braking: null, impacts: null, zones: null });
  const playbackMarkerRef = useRef(null);

  const [showRoute, setShowRoute] = useState(true);
  const [showBraking, setShowBraking] = useState(true);
  const [showImpacts, setShowImpacts] = useState(true);
  const [showZones, setShowZones] = useState(true);

  const [riskZonesState, setRiskZonesState] = useState({ zones: [], message: '', loading: false });
  const [playbackIdx, setPlaybackIdx] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playSpeed, setPlaySpeed] = useState(2);

  const validPoints = useMemo(
    () =>
      (gpsPoints || []).filter(
        p =>
          p.lat != null && p.lon != null &&
          !isNaN(p.lat) && !isNaN(p.lon) &&
          p.lat >= -90 && p.lat <= 90 &&
          p.lon >= -180 && p.lon <= 180
      ),
    [gpsPoints]
  );

  const distanceKm = useMemo(() => {
    let total = 0;
    for (let i = 1; i < validPoints.length; i++) {
      const p1 = validPoints[i - 1];
      const p2 = validPoints[i];
      const R = 6371;
      const dLat = (p2.lat - p1.lat) * (Math.PI / 180);
      const dLon = (p2.lon - p1.lon) * (Math.PI / 180);
      const a =
        Math.sin(dLat / 2) ** 2 +
        Math.cos(p1.lat * (Math.PI / 180)) * Math.cos(p2.lat * (Math.PI / 180)) *
        Math.sin(dLon / 2) ** 2;
      total += R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    }
    return total;
  }, [validPoints]);

  // Fetch cross-trip DBSCAN risk zones
  useEffect(() => {
    let cancelled = false;
    async function loadZones() {
      setRiskZonesState(prev => ({ ...prev, loading: true }));
      try {
        const res = await getRiskZones(150, 2);
        if (!cancelled) {
          setRiskZonesState({
            zones: res.zones || [],
            message: res.message || '',
            totalGpsEvents: res.total_gps_events || 0,
            loading: false,
          });
        }
      } catch {
        if (!cancelled) {
          setRiskZonesState({ zones: [], message: 'Unable to load risk zones.', loading: false });
        }
      }
    }
    loadZones();
    return () => { cancelled = true; };
  }, [events.length]);

  // Reset playback when points change
  useEffect(() => {
    setPlaybackIdx(0);
    setIsPlaying(false);
  }, [validPoints.length]);

  // Playback timer
  useEffect(() => {
    if (!isPlaying || validPoints.length < 2) return;
    const step = Math.max(1, Math.round((validPoints.length / 220) * playSpeed));
    const timer = setInterval(() => {
      setPlaybackIdx(prev => {
        const next = prev + step;
        if (next >= validPoints.length - 1) {
          setIsPlaying(false);
          return validPoints.length - 1;
        }
        return next;
      });
    }, 80);
    return () => clearInterval(timer);
  }, [isPlaying, playSpeed, validPoints.length]);

  // Build map & layers
  useEffect(() => {
    if (!mapContainerRef.current || validPoints.length === 0) return;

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

    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      maxZoom: 19,
      subdomains: 'abcd',
    }).addTo(map);

    const routeGroup = L.layerGroup();
    const brakingGroup = L.layerGroup();
    const impactsGroup = L.layerGroup();
    const zonesGroup = L.layerGroup();

    // Map each row_index near an event to highest severity for risk-colored segments
    const severityByRow = new Map();
    for (const evt of events) {
      const r = evt.row_index;
      if (r == null) continue;
      const rank = SEVERITY_RANK[evt.severity] || 1;
      for (let off = -6; off <= 6; off++) {
        const existing = severityByRow.get(r + off);
        if (!existing || rank > SEVERITY_RANK[existing]) {
          severityByRow.set(r + off, evt.severity);
        }
      }
    }

    // Build contiguous color-coded segments
    if (validPoints.length >= 2) {
      let currentSev = severityByRow.get(validPoints[0].row_index) || 'low';
      let chunk = [[validPoints[0].lat, validPoints[0].lon]];

      for (let i = 1; i < validPoints.length; i++) {
        const pt = validPoints[i];
        const sev = severityByRow.get(pt.row_index) || 'low';
        chunk.push([pt.lat, pt.lon]);
        if (sev !== currentSev || i === validPoints.length - 1) {
          L.polyline(chunk, {
            color: SEGMENT_COLORS[currentSev] || '#06b6d4',
            weight: currentSev === 'critical' ? 5.5 : 4,
            opacity: 0.9,
          }).addTo(routeGroup);
          chunk = [[pt.lat, pt.lon]];
          currentSev = sev;
        }
      }
    }

    // Origin & Destination markers
    const startIcon = L.divIcon({
      className: 'custom-map-marker',
      html: `<div style="background:#10b981;width:13px;height:13px;border-radius:50%;border:2.5px solid #fff;box-shadow:0 0 10px #10b981;"></div>`,
      iconSize: [13, 13],
      iconAnchor: [6.5, 6.5],
    });
    L.marker([startPt.lat, startPt.lon], { icon: startIcon })
      .bindPopup(`<strong style="color:#0f172a;">Trip Origin</strong><br><span style="font-size:11px;color:#475569;">${startPt.timestamp || 'Start'}</span>`)
      .addTo(routeGroup);

    const endPt = validPoints[validPoints.length - 1];
    const endIcon = L.divIcon({
      className: 'custom-map-marker',
      html: `<div style="background:#3b82f6;width:13px;height:13px;border-radius:50%;border:2.5px solid #fff;box-shadow:0 0 10px #3b82f6;"></div>`,
      iconSize: [13, 13],
      iconAnchor: [6.5, 6.5],
    });
    L.marker([endPt.lat, endPt.lon], { icon: endIcon })
      .bindPopup(`<strong style="color:#0f172a;">Trip Destination</strong><br><span style="font-size:11px;color:#475569;">${endPt.timestamp || 'End'}</span>`)
      .addTo(routeGroup);

    // Event markers separated into Braking vs Impacts/Severe
    for (const evt of events) {
      const match = matchEventToGps(evt, validPoints);
      if (!match) continue;
      const isSelected = selectedEvent?.id === evt.id;

      const mlEx = evt.supporting_data?.ml_explain;
      const mlHtml = mlEx
        ? `<div style="margin-top:4px;padding:3px 6px;background:#e0f2fe;border-radius:4px;font-size:10px;color:#0369a1;">
             ML: <strong>${mlEx.predicted_label}</strong>${mlEx.ml_confidence != null ? ` (${Math.round(mlEx.ml_confidence * 100)}%)` : ''}${mlEx.is_anomaly ? ' • ANOMALY' : ''}
           </div>`
        : '';

      const popupHtml = `
        <div style="font-family:Inter,sans-serif;min-width:190px;color:#0f172a;">
          <div style="font-weight:700;color:${evt.severity === 'critical' ? '#dc2626' : '#b45309'};font-size:12.5px;margin-bottom:4px;">
            ${evt.category.replace(/_/g, ' ').toUpperCase()} (${evt.severity.toUpperCase()})
          </div>
          <div style="font-size:11px;color:#334155;margin-bottom:5px;">${evt.description}</div>
          ${mlHtml}
          <div style="font-size:10px;font-family:monospace;color:#64748b;margin-top:4px;">
            Row #${evt.row_index} • ${match.lat.toFixed(5)}, ${match.lon.toFixed(5)}
          </div>
        </div>
      `;

      if (evt.category === 'sudden_braking' || evt.category === 'speed_anomaly') {
        const icon = L.divIcon({
          className: 'rg-brake-marker',
          html: `<div style="background:${isSelected ? '#22d3ee' : '#f59e0b'};width:${isSelected ? 15 : 11}px;height:${isSelected ? 15 : 11}px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 8px #f59e0b;"></div>`,
          iconSize: [14, 14],
          iconAnchor: [7, 7],
        });
        const m = L.marker([match.lat, match.lon], { icon }).bindPopup(popupHtml);
        if (onSelectEvent) m.on('click', () => onSelectEvent(evt));
        m.addTo(brakingGroup);
      } else if (evt.severity === 'critical' || evt.severity === 'high' || evt.category === 'possible_crash' || evt.category === 'suspected_impact') {
        const color = isSelected ? '#22d3ee' : (evt.severity === 'critical' ? '#ef4444' : '#f97316');
        const size = isSelected ? 20 : 16;
        const icon = L.divIcon({
          className: 'rg-impact-marker',
          html: `<div style="background:${color};width:${size}px;height:${size}px;border-radius:50%;border:2.5px solid #fff;box-shadow:0 0 14px ${color};"></div>`,
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        });
        const m = L.marker([match.lat, match.lon], { icon }).bindPopup(popupHtml);
        if (onSelectEvent) m.on('click', () => onSelectEvent(evt));
        m.addTo(impactsGroup);
      }
    }

    // DBSCAN Risk Zones
    for (const z of riskZonesState.zones || []) {
      const col = ZONE_COLORS[z.risk_level] || ZONE_COLORS.medium;
      L.circle([z.center_lat, z.center_lon], {
        radius: z.radius_meters,
        color: col.stroke,
        weight: 2,
        fillColor: col.fill,
        fillOpacity: z.risk_level === 'high' ? 0.25 : 0.16,
      })
        .bindPopup(`
          <div style="font-family:Inter,sans-serif;min-width:190px;color:#0f172a;">
            <div style="font-weight:700;color:${col.stroke};font-size:12.5px;margin-bottom:4px;">
              ${z.risk_level.toUpperCase()} RISK ZONE (${z.zone_id})
            </div>
            <div style="font-size:11px;color:#334155;">
              Events: <strong>${z.event_count}</strong> across <strong>${z.trip_count}</strong> trip(s)<br/>
              Intensity: <strong>${z.risk_intensity}/100</strong><br/>
              Dominant: ${z.dominant_category.replace(/_/g, ' ')}<br/>
              Radius: ${z.radius_meters.toFixed(0)} m
            </div>
          </div>
        `)
        .addTo(zonesGroup);
    }

    layerGroupsRef.current = { route: routeGroup, braking: brakingGroup, impacts: impactsGroup, zones: zonesGroup };

    if (showRoute) routeGroup.addTo(map);
    if (showBraking) brakingGroup.addTo(map);
    if (showImpacts) impactsGroup.addTo(map);
    if (showZones) zonesGroup.addTo(map);

    const bounds = L.latLngBounds(validPoints.map(p => [p.lat, p.lon]));
    map.fitBounds(bounds, { padding: [40, 40] });

    // Playback rider marker
    const riderIcon = L.divIcon({
      className: 'rg-playback-marker',
      html: `<div style="background:#22d3ee;width:14px;height:14px;border-radius:50%;border:3px solid #0f172a;box-shadow:0 0 14px #22d3ee;"></div>`,
      iconSize: [14, 14],
      iconAnchor: [7, 7],
    });
    playbackMarkerRef.current = L.marker([startPt.lat, startPt.lon], { icon: riderIcon, zIndexOffset: 1000 }).addTo(map);

    return () => {
      playbackMarkerRef.current = null;
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
    };
  }, [validPoints, events, riskZonesState.zones, selectedEvent?.id]);

  // Toggle layers without recreating the map
  useEffect(() => {
    const map = mapInstanceRef.current;
    const g = layerGroupsRef.current;
    if (!map || !g.route) return;
    if (showRoute) g.route.addTo(map); else map.removeLayer(g.route);
    if (showBraking) g.braking.addTo(map); else map.removeLayer(g.braking);
    if (showImpacts) g.impacts.addTo(map); else map.removeLayer(g.impacts);
    if (showZones) g.zones.addTo(map); else map.removeLayer(g.zones);
  }, [showRoute, showBraking, showImpacts, showZones]);

  // Move playback marker
  useEffect(() => {
    const marker = playbackMarkerRef.current;
    if (!marker || !validPoints.length) return;
    const pt = validPoints[Math.min(playbackIdx, validPoints.length - 1)];
    marker.setLatLng([pt.lat, pt.lon]);
  }, [playbackIdx, validPoints]);

  // Pan to selectedEvent
  useEffect(() => {
    if (!selectedEvent || !mapInstanceRef.current || !validPoints.length) return;
    const match = matchEventToGps(selectedEvent, validPoints);
    if (match) {
      mapInstanceRef.current.panTo([match.lat, match.lon], { animate: true });
    }
  }, [selectedEvent?.id, validPoints]);

  if (!validPoints.length) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '4rem 1rem', color: 'var(--text-muted)' }}>
        <MapPin size={48} style={{ margin: '0 auto 1rem', opacity: 0.4 }} />
        <h3 style={{ fontFamily: 'var(--font-display)', color: 'var(--text-main)', marginBottom: '0.5rem' }}>
          GPS Spatial Telemetry Not Present
        </h3>
        <p style={{ fontSize: '0.875rem', maxWidth: '480px', margin: '0 auto' }}>
          This dataset does not contain valid Latitude and Longitude coordinates. Risk zones and route mapping are disabled rather than fabricating locations.
        </p>
      </div>
    );
  }

  const currentPt = validPoints[Math.min(playbackIdx, validPoints.length - 1)];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      {/* Stats & Layer Toggle Bar */}
      <div className="card" style={{ padding: '1rem 1.25rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Navigation size={18} color="var(--accent-cyan)" />
              <div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Route Distance</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '1.05rem', color: 'var(--text-main)' }}>
                  {distanceKm.toFixed(2)} km
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Compass size={18} color="var(--accent-purple)" />
              <div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>GPS Fixes</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '1.05rem', color: 'var(--text-main)' }}>
                  {validPoints.length.toLocaleString()}
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <AlertTriangle size={18} color="var(--accent-amber)" />
              <div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>DBSCAN Risk Zones</div>
                <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '1.05rem', color: 'var(--text-main)' }}>
                  {riskZonesState.zones.length}
                </div>
              </div>
            </div>
          </div>

          {/* Layer Toggles */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
            <Layers size={15} color="var(--text-muted)" />
            <button className={`btn btn-sm ${showRoute ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setShowRoute(!showRoute)} style={{ fontSize: '0.75rem' }}>Route</button>
            <button className={`btn btn-sm ${showBraking ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowBraking(!showBraking)} style={{ fontSize: '0.75rem' }}>Braking</button>
            <button className={`btn btn-sm ${showImpacts ? 'btn-danger' : 'btn-ghost'}`} onClick={() => setShowImpacts(!showImpacts)} style={{ fontSize: '0.75rem' }}>Impacts</button>
            <button className={`btn btn-sm ${showZones ? 'btn-secondary' : 'btn-ghost'}`} onClick={() => setShowZones(!showZones)} style={{ fontSize: '0.75rem' }}>Risk Zones</button>
          </div>
        </div>

        {/* Legend */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap', marginTop: '0.75rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}><span style={{ width: 10, height: 4, borderRadius: 2, background: '#10b981' }} /> Low Risk Segment</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}><span style={{ width: 10, height: 4, borderRadius: 2, background: '#06b6d4' }} /> Moderate</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}><span style={{ width: 10, height: 4, borderRadius: 2, background: '#f59e0b' }} /> Elevated / Braking</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}><span style={{ width: 10, height: 4, borderRadius: 2, background: '#ef4444' }} /> High / Impact</span>
          {riskZonesState.message && (
            <span style={{ marginLeft: 'auto', color: 'var(--text-muted)' }}>{riskZonesState.message}</span>
          )}
        </div>
      </div>

      {/* Trip Playback Controls */}
      <div className="card" style={{ padding: '0.8rem 1.25rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem', flexWrap: 'wrap' }}>
          <button
            className="btn btn-primary btn-sm"
            onClick={() => setIsPlaying(prev => !prev)}
            style={{ minWidth: '88px' }}
          >
            {isPlaying ? <><Pause size={14} /> Pause</> : <><Play size={14} /> Play</>}
          </button>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => { setIsPlaying(false); setPlaybackIdx(0); }}
            title="Restart playback"
          >
            <RotateCcw size={14} />
          </button>

          <select
            className="form-select"
            value={playSpeed}
            onChange={(e) => setPlaySpeed(Number(e.target.value))}
            style={{ width: 'auto', padding: '0.25rem 0.5rem', fontSize: '0.78rem' }}
          >
            <option value={1}>1x</option>
            <option value={2}>2x</option>
            <option value={4}>4x</option>
          </select>

          <input
            type="range"
            min={0}
            max={Math.max(0, validPoints.length - 1)}
            value={playbackIdx}
            onChange={(e) => { setIsPlaying(false); setPlaybackIdx(Number(e.target.value)); }}
            style={{ flex: 1, minWidth: '160px', accentColor: '#22d3ee' }}
          />

          <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
            {currentPt?.timestamp ? currentPt.timestamp.split(/[T ]/)[1]?.slice(0, 8) : `Row #${currentPt?.row_index ?? 0}`}
            {' '}({currentPt?.lat.toFixed(4)}, {currentPt?.lon.toFixed(4)})
          </span>
        </div>
      </div>

      {/* Leaflet Map */}
      <div className="card" style={{ padding: '0.75rem' }}>
        <div ref={mapContainerRef} className="map-container" id="riderguard-leaflet-map" />
      </div>
    </div>
  );
}
