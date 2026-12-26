import React, { useState, useEffect, useRef } from 'react';
import { Line, Bar } from 'react-chartjs-2';
import L from 'leaflet';
import {
  BrainCircuit,
  Lightbulb,
  TrendingUp,
  AlertTriangle,
  MapPin,
  Wrench,
  Users,
  RefreshCw,
  Plus,
  Trash2,
  ShieldCheck,
  Clock,
  Sparkles,
} from 'lucide-react';
import AiIntelligenceCenter from './AiIntelligenceCenter';
import {
  getHistory,
  getIntelligenceOverview,
  refreshRecommendations,
  updateRecommendationStatus,
  getSafetyHistory,
  getAccidentTimeline,
  getGeofences,
  createGeofence,
  deleteGeofence,
  getGeofenceEvents,
  evaluateTripGeofences,
  scanVehicleHealth,
  updateVehicleHealthStatus,
  getRiders,
  createRider,
  deleteRider,
  getVehicles,
  createVehicle,
  deleteVehicle,
} from '../api';

const SUB_TABS = [
  { id: 'overview', label: 'Overview', icon: BrainCircuit },
  { id: 'ai-center', label: 'AI Intelligence Center', icon: Sparkles },
  { id: 'recommendations', label: 'Recommendations', icon: Lightbulb },
  { id: 'history', label: 'Safety History', icon: TrendingUp },
  { id: 'timeline', label: 'Accident Timeline', icon: Clock },
  { id: 'geofences', label: 'Geofences', icon: MapPin },
  { id: 'health', label: 'Vehicle Health', icon: Wrench },
  { id: 'profiles', label: 'Profiles', icon: Users },
];

export default function RiderIntelligence({ currentAnalysisId = null }) {
  const [subTab, setSubTab] = useState('overview');
  const [overview, setOverview] = useState(null);
  const [trips, setTrips] = useState([]);
  const [recs, setRecs] = useState([]);
  const [historyData, setHistoryData] = useState(null);
  const [historyPeriod, setHistoryPeriod] = useState('daily');
  const [timelineTripId, setTimelineTripId] = useState(currentAnalysisId || '');
  const [timelineFilter, setTimelineFilter] = useState('ALL');
  const [timeline, setTimeline] = useState(null);

  const [geofences, setGeofences] = useState([]);
  const [geoEvents, setGeoEvents] = useState([]);
  const [geoForm, setGeoForm] = useState({ name: '', center_lat: 12.9716, center_lon: 77.5946, radius_meters: 250, zone_type: 'safety_zone' });
  const [evalTripId, setEvalTripId] = useState(currentAnalysisId || '');

  const [healthIndicators, setHealthIndicators] = useState([]);
  const [riders, setRiders] = useState([]);
  const [vehicles, setVehicles] = useState([]);
  const [riderForm, setRiderForm] = useState({ display_name: '', age_range: '', experience_category: 'Intermediate' });
  const [vehicleForm, setVehicleForm] = useState({ name: '', manufacturer: '', model: '', vehicle_type: 'Motorcycle', registration_id: '' });

  const [errorMsg, setErrorMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const mapContainerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);

  const loadCore = async () => {
    setBusy(true);
    setErrorMsg('');
    try {
      const [ov, hist, g, ge, r, v] = await Promise.all([
        getIntelligenceOverview(),
        getHistory(),
        getGeofences(),
        getGeofenceEvents(),
        getRiders(),
        getVehicles(),
      ]);
      setOverview(ov);
      setRecs(ov.top_recommendations || []);
      setHealthIndicators(ov.vehicle_health_alerts || []);
      const tripList = hist.analyses || [];
      setTrips(tripList);
      if (!timelineTripId && tripList[0]?.id) setTimelineTripId(tripList[0].id);
      if (!evalTripId && tripList[0]?.id) setEvalTripId(tripList[0].id);
      setGeofences(g.geofences || []);
      setGeoEvents(ge.events || []);
      setRiders(r.riders || []);
      setVehicles(v.vehicles || []);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to load Rider Intelligence data.');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    loadCore();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    getSafetyHistory(historyPeriod).then(setHistoryData).catch(() => {});
  }, [historyPeriod]);

  useEffect(() => {
    if (!timelineTripId) return;
    getAccidentTimeline(timelineTripId, timelineFilter).then(setTimeline).catch(() => setTimeline(null));
  }, [timelineTripId, timelineFilter]);

  // Geofence interactive map (click to set center)
  useEffect(() => {
    if (subTab !== 'geofences' || !mapContainerRef.current) return;
    if (!mapRef.current) {
      const map = L.map(mapContainerRef.current, { zoomControl: true, attributionControl: false }).setView([geoForm.center_lat, geoForm.center_lon], 13);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19 }).addTo(map);
      map.on('click', (e) => {
        setGeoForm(prev => ({ ...prev, center_lat: Number(e.latlng.lat.toFixed(6)), center_lon: Number(e.latlng.lng.toFixed(6)) }));
      });
      layerGroupRef.current = L.layerGroup().addTo(map);
      mapRef.current = map;
    }

    const grp = layerGroupRef.current;
    grp.clearLayers();
    for (const z of geofences) {
      L.circle([z.center_lat, z.center_lon], {
        radius: z.radius_meters,
        color: '#06b6d4',
        fillColor: '#06b6d4',
        fillOpacity: 0.18,
      }).bindPopup(`<strong>${z.name}</strong><br/>${z.radius_meters} m (${z.zone_type})`).addTo(grp);
    }
    L.circleMarker([geoForm.center_lat, geoForm.center_lon], {
      radius: 7,
      color: '#22d3ee',
      fillColor: '#22d3ee',
      fillOpacity: 0.9,
    }).addTo(grp);
  }, [subTab, geofences, geoForm.center_lat, geoForm.center_lon]);

  useEffect(() => {
    if (subTab !== 'geofences' && mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    }
  }, [subTab]);

  const priBadge = (p) => {
    if (p === 'critical') return 'badge-critical';
    if (p === 'high') return 'badge-high';
    if (p === 'medium') return 'badge-medium';
    return 'badge-low';
  };

  const chartOpts = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } },
    scales: {
      x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(255,255,255,0.05)' } },
      y: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(255,255,255,0.08)' } },
    },
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Header & Sub-Tabs */}
      <div className="card" style={{ padding: '1rem 1.25rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.85rem' }}>
          <div>
            <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.3rem', fontWeight: 700, color: '#fff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <BrainCircuit size={22} color="var(--accent-cyan)" />
              <span>Rider Safety Intelligence Center</span>
            </h3>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
              Personalized recommendations, safety history, accident evidence timelines, geofencing, preliminary vehicle health &amp; profiles.
            </p>
          </div>
          <button className="btn btn-secondary btn-sm" onClick={loadCore} disabled={busy}>
            <RefreshCw size={14} className={busy ? 'spin-animation' : ''} /> Refresh
          </button>
        </div>

        <div className="sub-tabs" role="tablist" aria-label="Rider Intelligence Sections">
          {SUB_TABS.map(t => {
            const Icon = t.icon;
            const active = subTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setSubTab(t.id)}
                className={`sub-tab-btn ${active ? 'active' : ''}`}
              >
                <Icon size={14} /> {t.label}
              </button>
            );
          })}
        </div>
      </div>

      {errorMsg && <div className="alert alert-danger" style={{ fontSize: '0.82rem' }}>{errorMsg}</div>}

      {/* OVERVIEW */}
      {subTab === 'overview' && overview && (
        <>
          <div className="metrics-grid">
            <div className="metric-card success">
              <div className="metric-info">
                <div className="metric-label">Overall Avg Safety Score</div>
                <div className="metric-value">{overview.current_safety_score ?? '—'}</div>
                <div className="metric-meta">Trend: {overview.trend || 'stable'}</div>
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-info">
                <div className="metric-label">Analyzed Trips</div>
                <div className="metric-value">{overview.total_trips}</div>
                <div className="metric-meta">Stored in SQLite</div>
              </div>
            </div>
            <div className="metric-card warning">
              <div className="metric-info">
                <div className="metric-label">High / Critical Events</div>
                <div className="metric-value">{overview.total_risky_events}</div>
                <div className="metric-meta">{overview.recent_suspected_crashes?.length || 0} suspected crash(es)</div>
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-info">
                <div className="metric-label">Safety Improvement</div>
                <div className="metric-value">{overview.improvement_pct != null ? `${overview.improvement_pct > 0 ? '+' : ''}${overview.improvement_pct}%` : 'N/A'}</div>
                <div className="metric-meta">Period-over-period delta</div>
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="card-header"><div className="card-title"><Lightbulb size={17} color="var(--accent-cyan)" /> Top Recommendations</div></div>
              {recs.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>No recommendations generated yet.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                  {recs.slice(0, 4).map(r => (
                    <div key={r.id} style={{ padding: '0.7rem', background: 'hsla(222,47%,9%,0.75)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem' }}>
                        <strong style={{ fontSize: '0.84rem' }}>{r.title}</strong>
                        <span className={`badge ${priBadge(r.priority)}`} style={{ fontSize: '0.65rem' }}>{r.priority.toUpperCase()}</span>
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>{r.evidence}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-header"><div className="card-title"><Wrench size={17} color="var(--accent-amber)" /> Vehicle Health Indicators</div></div>
              {healthIndicators.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>No preliminary maintenance indicators flagged.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                  {healthIndicators.map(h => (
                    <div key={h.id} style={{ padding: '0.7rem', background: 'hsla(222,47%,9%,0.75)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <strong style={{ fontSize: '0.84rem' }}>{h.title}</strong>
                        <span className={`badge ${priBadge(h.severity)}`} style={{ fontSize: '0.65rem' }}>{h.severity.toUpperCase()}</span>
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>{h.evidence}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{overview.disclaimer}</div>
        </>
      )}

      {/* AI INTELLIGENCE CENTER (Phase 8) */}
      {subTab === 'ai-center' && (
        <AiIntelligenceCenter trips={trips} initialAnalysisId={currentAnalysisId || ''} />
      )}

      {/* RECOMMENDATIONS */}
      {subTab === 'recommendations' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title"><Lightbulb size={18} color="var(--accent-cyan)" /> Personalized Riding Recommendations</div>
            <button className="btn btn-primary btn-sm" onClick={async () => { const r = await refreshRecommendations(); setRecs(r.recommendations || []); }}>
              <RefreshCw size={14} /> Regenerate from Trips
            </button>
          </div>
          {recs.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>No recommendations available yet.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {recs.map(r => (
                <div key={r.id} style={{ padding: '0.9rem 1rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222,47%,9%,0.75)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                      <strong>{r.title}</strong>
                      <span className={`badge ${priBadge(r.priority)}`} style={{ fontSize: '0.65rem' }}>{r.priority.toUpperCase()}</span>
                      <span className="badge badge-medium" style={{ fontSize: '0.65rem' }}>{r.source_type === 'ml_insight' ? 'ML INSIGHT' : 'RULE-BASED'}</span>
                    </div>
                    <select
                      className="form-select"
                      value={r.status}
                      onChange={async (e) => {
                        const st = e.target.value;
                        await updateRecommendationStatus(r.id, st);
                        setRecs(prev => prev.map(x => x.id === r.id ? { ...x, status: st } : x));
                      }}
                      style={{ width: 'auto', fontSize: '0.75rem', padding: '0.2rem 0.5rem' }}
                    >
                      <option value="new">New</option>
                      <option value="in_progress">In Progress</option>
                      <option value="completed">Completed</option>
                    </select>
                  </div>
                  <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.4rem' }}>{r.description}</div>
                  <div style={{ fontSize: '0.74rem', color: 'var(--accent-cyan)', marginTop: '0.3rem', fontFamily: 'var(--font-mono)' }}>Evidence: {r.evidence}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* SAFETY HISTORY */}
      {subTab === 'history' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title"><TrendingUp size={18} color="var(--accent-emerald)" /> Historical Safety Score Tracking</div>
            <div style={{ display: 'flex', gap: '0.4rem' }}>
              {['daily', 'weekly', 'monthly'].map(p => (
                <button key={p} className={`btn btn-sm ${historyPeriod === p ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setHistoryPeriod(p)} style={{ textTransform: 'capitalize' }}>{p}</button>
              ))}
            </div>
          </div>
          {!historyData || !historyData.buckets?.length ? (
            <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>{historyData?.message || 'Insufficient historical records.'}</div>
          ) : (
            <div className="grid-2">
              <div style={{ height: '260px' }}>
                <Line
                  data={{
                    labels: historyData.buckets.map(b => b.label),
                    datasets: [{
                      label: 'Average Safety Score',
                      data: historyData.buckets.map(b => b.avg_score),
                      borderColor: '#10b981',
                      backgroundColor: 'rgba(16,185,129,0.16)',
                      fill: true,
                      tension: 0.25,
                    }],
                  }}
                  options={chartOpts}
                />
              </div>
              <div style={{ height: '260px' }}>
                <Bar
                  data={{
                    labels: Object.keys(historyData.risk_distribution || {}).map(k => k.replace(/_/g, ' ')),
                    datasets: [{
                      label: 'Trip Count by Risk Tier',
                      data: Object.values(historyData.risk_distribution || {}),
                      backgroundColor: '#06b6d4',
                    }],
                  }}
                  options={chartOpts}
                />
              </div>
            </div>
          )}
        </div>
      )}

      {/* ACCIDENT TIMELINE */}
      {subTab === 'timeline' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title"><AlertTriangle size={18} color="var(--accent-rose)" /> Accident Detection Evidence Timeline</div>
            <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
              <select className="form-select" value={timelineTripId} onChange={(e) => setTimelineTripId(e.target.value)} style={{ width: 'auto', fontSize: '0.8rem' }}>
                {trips.map(t => <option key={t.id} value={t.id}>{t.filename}</option>)}
              </select>
              <select className="form-select" value={timelineFilter} onChange={(e) => setTimelineFilter(e.target.value)} style={{ width: 'auto', fontSize: '0.8rem' }}>
                <option value="ALL">All Stages</option>
                <option value="pre_impact_behavior">Pre-Impact</option>
                <option value="sudden_accel_decel">Sudden Accel/Decel</option>
                <option value="impact_event">Impact Event</option>
                <option value="post_impact_movement">Post-Impact</option>
                <option value="hybrid_assessment">Hybrid Assessment</option>
                <option value="gps_location">GPS Summary</option>
              </select>
            </div>
          </div>
          {timeline?.unavailable_evidence?.length > 0 && (
            <div className="alert alert-warning" style={{ marginBottom: '1rem', fontSize: '0.78rem' }}>
              <strong>Unavailable Evidence:</strong> {timeline.unavailable_evidence.join(' • ')}
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
            {(timeline?.timeline || []).map((s, idx) => (
              <div key={idx} style={{ padding: '0.75rem 1rem', borderLeft: `3px solid ${s.confirmed_observation ? '#10b981' : '#f59e0b'}`, background: 'hsla(222,47%,9%,0.7)', borderRadius: '0 var(--radius-sm) var(--radius-sm) 0' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem' }}>
                  <strong>{s.title}</strong>
                  <span className={`badge ${s.confirmed_observation ? 'badge-low' : 'badge-medium'}`} style={{ fontSize: '0.65rem' }}>
                    {s.confirmed_observation ? 'SENSOR OBSERVATION' : 'ESTIMATED / SUSPECTED'}
                  </span>
                </div>
                <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>{s.details}</div>
              </div>
            ))}
          </div>
          {timeline?.disclaimer && <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', marginTop: '0.85rem' }}>{timeline.disclaimer}</div>}
        </div>
      )}

      {/* GEOFENCES */}
      {subTab === 'geofences' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="grid-2">
            <div className="card">
              <div className="card-header"><div className="card-title"><MapPin size={18} color="var(--accent-cyan)" /> Create Safety Geofence (Click Map)</div></div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.65rem', marginBottom: '0.85rem' }}>
                <input className="form-control" placeholder="Zone name" value={geoForm.name} onChange={(e) => setGeoForm({ ...geoForm, name: e.target.value })} />
                <input className="form-control" type="number" min={25} max={50000} value={geoForm.radius_meters} onChange={(e) => setGeoForm({ ...geoForm, radius_meters: Number(e.target.value) })} placeholder="Radius (m)" />
                <input className="form-control" type="number" step="0.0001" value={geoForm.center_lat} onChange={(e) => setGeoForm({ ...geoForm, center_lat: Number(e.target.value) })} />
                <input className="form-control" type="number" step="0.0001" value={geoForm.center_lon} onChange={(e) => setGeoForm({ ...geoForm, center_lon: Number(e.target.value) })} />
              </div>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <button className="btn btn-primary btn-sm" onClick={async () => {
                  if (!geoForm.name.trim()) return;
                  const created = await createGeofence(geoForm);
                  setGeofences(prev => [created, ...prev]);
                  setGeoForm(prev => ({ ...prev, name: '' }));
                }}><Plus size={14} /> Save Geofence</button>

                <select className="form-select" value={evalTripId} onChange={(e) => setEvalTripId(e.target.value)} style={{ width: 'auto', fontSize: '0.78rem' }}>
                  {trips.map(t => <option key={t.id} value={t.id}>{t.filename}</option>)}
                </select>
                <button className="btn btn-secondary btn-sm" onClick={async () => {
                  if (!evalTripId) return;
                  await evaluateTripGeofences(evalTripId);
                  const ge = await getGeofenceEvents();
                  setGeoEvents(ge.events || []);
                }}>Evaluate Trip</button>
              </div>
              <div style={{ marginTop: '0.85rem', display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                {geofences.map(z => (
                  <div key={z.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.8rem', padding: '0.45rem 0.65rem', background: 'hsla(222,47%,9%,0.7)', borderRadius: 'var(--radius-sm)' }}>
                    <span><strong>{z.name}</strong> ({z.radius_meters}m)</span>
                    <button className="btn btn-ghost btn-sm" onClick={async () => { await deleteGeofence(z.id); setGeofences(prev => prev.filter(x => x.id !== z.id)); }}><Trash2 size={14} color="var(--accent-rose)" /></button>
                  </div>
                ))}
              </div>
            </div>

            <div className="card" style={{ padding: '0.6rem' }}>
              <div ref={mapContainerRef} style={{ height: '300px', borderRadius: 'var(--radius-sm)' }} />
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.45rem' }}>
                Geofencing depends on GPS availability and permission. Simulated and real GPS events are strictly separated.
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header"><div className="card-title">Geofence Entry/Exit Event Log ({geoEvents.length})</div></div>
            {geoEvents.length === 0 ? <div style={{ color: 'var(--text-muted)', fontSize: '0.84rem' }}>No geofence transitions recorded yet.</div> : (
              <div className="table-wrapper">
                <table className="data-table">
                  <thead><tr><th>Zone</th><th>Event</th><th>GPS Source</th><th>Distance (m)</th><th>Coords</th></tr></thead>
                  <tbody>
                    {geoEvents.map(e => (
                      <tr key={e.id}>
                        <td>{e.geofence_name}</td>
                        <td><span className={`badge ${e.event_type === 'enter' ? 'badge-low' : 'badge-medium'}`}>{e.event_type.toUpperCase()}</span></td>
                        <td>{e.gps_source.toUpperCase()}</td>
                        <td>{e.distance_meters}</td>
                        <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem' }}>{e.gps_lat}, {e.gps_lon}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* VEHICLE HEALTH */}
      {subTab === 'health' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title"><Wrench size={18} color="var(--accent-amber)" /> Preliminary Vehicle Health Indicators</div>
            <button className="btn btn-primary btn-sm" onClick={async () => { const r = await scanVehicleHealth(); setHealthIndicators(r.indicators || []); }}>
              <RefreshCw size={14} /> Run Health Scan
            </button>
          </div>
          <div className="alert alert-warning" style={{ marginBottom: '0.85rem', fontSize: '0.78rem' }}>
            These are preliminary sensor-based maintenance indicators, NOT certified mechanical diagnostics.
          </div>
          {healthIndicators.length === 0 ? <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '1.5rem' }}>No indicators flagged.</div> : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.7rem' }}>
              {healthIndicators.map(h => (
                <div key={h.id} style={{ padding: '0.85rem 1rem', background: 'hsla(222,47%,9%,0.75)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                    <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                      <strong>{h.title}</strong>
                      <span className={`badge ${priBadge(h.severity)}`} style={{ fontSize: '0.65rem' }}>{h.severity.toUpperCase()}</span>
                    </div>
                    <select className="form-select" value={h.status} style={{ width: 'auto', fontSize: '0.75rem', padding: '0.2rem 0.5rem' }} onChange={async (e) => {
                      const st = e.target.value;
                      await updateVehicleHealthStatus(h.id, st);
                      setHealthIndicators(prev => prev.map(x => x.id === h.id ? { ...x, status: st } : x));
                    }}>
                      <option value="open">Open</option>
                      <option value="inspected">Inspected</option>
                      <option value="dismissed">Dismissed</option>
                    </select>
                  </div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.35rem' }}>{h.evidence}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* PROFILES */}
      {subTab === 'profiles' && (
        <div className="grid-2">
          <div className="card">
            <div className="card-header"><div className="card-title"><Users size={18} color="var(--accent-cyan)" /> Rider Profiles</div></div>
            <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.75rem', flexWrap: 'wrap' }}>
              <input className="form-control" placeholder="Display name" value={riderForm.display_name} onChange={(e) => setRiderForm({ ...riderForm, display_name: e.target.value })} style={{ flex: 1 }} />
              <select className="form-select" value={riderForm.experience_category} onChange={(e) => setRiderForm({ ...riderForm, experience_category: e.target.value })} style={{ width: 'auto' }}>
                <option value="Beginner">Beginner</option>
                <option value="Intermediate">Intermediate</option>
                <option value="Experienced">Experienced</option>
              </select>
              <button className="btn btn-primary btn-sm" onClick={async () => {
                if (!riderForm.display_name.trim()) return;
                const r = await createRider(riderForm);
                setRiders(prev => [r, ...prev]);
                setRiderForm({ display_name: '', age_range: '', experience_category: 'Intermediate' });
              }}><Plus size={14} /> Add</button>
            </div>
            {riders.map(r => (
              <div key={r.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0.5rem 0.7rem', marginBottom: '0.4rem', background: 'hsla(222,47%,9%,0.7)', borderRadius: 'var(--radius-sm)', fontSize: '0.82rem' }}>
                <span><strong>{r.display_name}</strong> • {r.experience_category}</span>
                <button className="btn btn-ghost btn-sm" onClick={async () => { await deleteRider(r.id); setRiders(prev => prev.filter(x => x.id !== r.id)); }}><Trash2 size={14} color="var(--accent-rose)" /></button>
              </div>
            ))}
          </div>

          <div className="card">
            <div className="card-header"><div className="card-title"><ShieldCheck size={18} color="var(--accent-emerald)" /> Vehicle Profiles</div></div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem', marginBottom: '0.75rem' }}>
              <input className="form-control" placeholder="Vehicle name" value={vehicleForm.name} onChange={(e) => setVehicleForm({ ...vehicleForm, name: e.target.value })} />
              <input className="form-control" placeholder="Manufacturer" value={vehicleForm.manufacturer} onChange={(e) => setVehicleForm({ ...vehicleForm, manufacturer: e.target.value })} />
              <input className="form-control" placeholder="Model" value={vehicleForm.model} onChange={(e) => setVehicleForm({ ...vehicleForm, model: e.target.value })} />
              <button className="btn btn-primary btn-sm" onClick={async () => {
                if (!vehicleForm.name.trim()) return;
                const v = await createVehicle(vehicleForm);
                setVehicles(prev => [v, ...prev]);
                setVehicleForm({ name: '', manufacturer: '', model: '', vehicle_type: 'Motorcycle', registration_id: '' });
              }}><Plus size={14} /> Add Vehicle</button>
            </div>
            {vehicles.map(v => (
              <div key={v.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0.5rem 0.7rem', marginBottom: '0.4rem', background: 'hsla(222,47%,9%,0.7)', borderRadius: 'var(--radius-sm)', fontSize: '0.82rem' }}>
                <span><strong>{v.name}</strong> {v.manufacturer ? `• ${v.manufacturer} ${v.model || ''}` : ''}</span>
                <button className="btn btn-ghost btn-sm" onClick={async () => { await deleteVehicle(v.id); setVehicles(prev => prev.filter(x => x.id !== v.id)); }}><Trash2 size={14} color="var(--accent-rose)" /></button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
