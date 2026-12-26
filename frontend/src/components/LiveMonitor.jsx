import React, { useState, useEffect, useRef, useMemo } from 'react';
import { Line } from 'react-chartjs-2';
import L from 'leaflet';
import {
  Radio,
  Play,
  Pause,
  Square,
  AlertTriangle,
  ShieldCheck,
  Activity,
  Gauge,
  Cpu,
  MapPin,
  Wifi,
  WifiOff,
  CheckCircle2,
  Flame,
  Smartphone,
} from 'lucide-react';
import { getLiveStatus } from '../api';

const DEFAULT_SCENARIOS = [
  { id: 'normal_riding', label: 'Normal Riding' },
  { id: 'safe_commuting', label: 'Safe Commuting' },
  { id: 'aggressive_riding', label: 'Aggressive Riding' },
  { id: 'sudden_braking', label: 'Sudden Braking' },
  { id: 'abrupt_turning', label: 'Abrupt Turning' },
  { id: 'pothole_impact', label: 'Pothole Impact' },
  { id: 'suspected_crash', label: 'Suspected Crash' },
];

export default function LiveMonitor({ onTriggerEmergency, onSessionSaved }) {
  const [wsConnected, setWsConnected] = useState(false);
  const [sessionId, setSessionId] = useState('');
  const [simState, setSimState] = useState('idle'); // idle | running | paused
  const [scenario, setScenario] = useState('safe_commuting');
  const [simSpeed, setSimSpeed] = useState(1);
  const [windowLen, setWindowLen] = useState(80);
  const [scenarios, setScenarios] = useState(DEFAULT_SCENARIOS);

  const [lastPacket, setLastPacket] = useState(null);
  const [packetCount, setPacketCount] = useState(0);
  const [safetyScore, setSafetyScore] = useState(100);
  const [deductions, setDeductions] = useState([]);
  const [anomalyCount, setAnomalyCount] = useState(0);
  const [mlState, setMlState] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [waveform, setWaveform] = useState([]);
  const [savedNotice, setSavedNotice] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [reconnectToken, setReconnectToken] = useState(0);
  const [connectedDevices, setConnectedDevices] = useState([]);

  // Poll connected telemetry clients & active sessions
  useEffect(() => {
    let active = true;
    const poll = () => {
      getLiveStatus()
        .then(res => {
          if (active) setConnectedDevices(res.connected_devices || []);
        })
        .catch(() => {});
    };
    poll();
    const id = setInterval(poll, 4000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const wsRef = useRef(null);
  const mapContainerRef = useRef(null);
  const mapRef = useRef(null);
  const polylineRef = useRef(null);
  const dotRef = useRef(null);
  const gpsTrailRef = useRef([]);
  const onTriggerEmergencyRef = useRef(onTriggerEmergency);
  const onSessionSavedRef = useRef(onSessionSaved);

  useEffect(() => {
    onTriggerEmergencyRef.current = onTriggerEmergency;
    onSessionSavedRef.current = onSessionSaved;
  }, [onTriggerEmergency, onSessionSaved]);

  // Connect WebSocket
  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/api/ws/live`;
    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setWsConnected(true);
      setErrorMsg('');
    };
    ws.onclose = () => {
      setWsConnected(false);
      setSimState('idle');
    };
    ws.onerror = () => {
      setErrorMsg('WebSocket connection error. Ensure backend is running on port 8000.');
    };
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === 'connected') {
          setSessionId(msg.session_id || '');
          if (msg.scenarios?.length) setScenarios(msg.scenarios);
        } else if (msg.type === 'state') {
          if (msg.state) setSimState(msg.state);
          if (msg.scenario) setScenario(msg.scenario);
          if (msg.session_id) setSessionId(msg.session_id);
        } else if (msg.type === 'telemetry_update') {
          const pkt = msg.packet;
          setLastPacket(pkt);
          setPacketCount(msg.packet_count || 0);
          setSafetyScore(msg.safety_score ?? 100);
          setDeductions(msg.recent_deductions || []);
          setAnomalyCount(msg.anomaly_count || 0);
          setMlState(msg.ml || null);

          setWaveform(prev => {
            const next = [...prev, pkt];
            return next.length > 200 ? next.slice(next.length - 200) : next;
          });

          if (pkt.gps_lat != null && pkt.gps_lon != null) {
            gpsTrailRef.current.push([pkt.gps_lat, pkt.gps_lon]);
            if (gpsTrailRef.current.length > 250) {
              gpsTrailRef.current = gpsTrailRef.current.slice(-250);
            }
            if (polylineRef.current && dotRef.current && mapRef.current) {
              polylineRef.current.setLatLngs(gpsTrailRef.current);
              dotRef.current.setLatLng([pkt.gps_lat, pkt.gps_lon]);
              mapRef.current.panTo([pkt.gps_lat, pkt.gps_lon], { animate: false });
            }
          }

          if (msg.alerts?.length) {
            setAlerts(prev => [...msg.alerts, ...prev].slice(0, 25));
            const critical = msg.alerts.find(a => a.trigger_emergency);
            if (critical && onTriggerEmergencyRef.current) {
              onTriggerEmergencyRef.current({
                id: critical.id,
                row_index: critical.row_index,
                category: critical.category,
                severity: 'critical',
                magnitude: critical.magnitude,
                description: critical.message,
                supporting_data: {
                  gps_lat: critical.gps_lat,
                  gps_lon: critical.gps_lon,
                },
              });
            }
          }
        } else if (msg.type === 'stopped') {
          setSimState('idle');
          if (msg.saved_session) {
            setSavedNotice(msg.saved_session);
            if (onSessionSavedRef.current) onSessionSavedRef.current(msg.saved_session);
          }
        } else if (msg.type === 'error') {
          setErrorMsg(msg.detail || 'Live stream error');
        }
      } catch {
        // ignore malformed frame
      }
    };

    return () => {
      try { ws.close(); } catch {}
    };
  }, [reconnectToken]);

  // Initialize live Leaflet map once
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;
    const map = L.map(mapContainerRef.current, { zoomControl: true, attributionControl: false }).setView([12.9716, 77.5946], 15);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19 }).addTo(map);
    polylineRef.current = L.polyline([], { color: '#06b6d4', weight: 4, opacity: 0.9 }).addTo(map);
    const dotIcon = L.divIcon({
      className: 'live-rider-dot',
      html: `<div style="background:#22d3ee;width:14px;height:14px;border-radius:50%;border:3px solid #fff;box-shadow:0 0 12px #22d3ee;"></div>`,
      iconSize: [14, 14],
      iconAnchor: [7, 7],
    });
    dotRef.current = L.marker([12.9716, 77.5946], { icon: dotIcon }).addTo(map);
    mapRef.current = map;

    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, []);

  const send = (payload) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(payload));
    }
  };

  const handleStart = () => {
    setAlerts([]);
    setWaveform([]);
    setDeductions([]);
    setSavedNotice(null);
    setErrorMsg('');
    gpsTrailRef.current = [];
    if (polylineRef.current) polylineRef.current.setLatLngs([]);
    send({ action: 'start', scenario, speed: simSpeed });
  };

  const visibleWave = useMemo(() => waveform.slice(-windowLen), [waveform, windowLen]);
  const labels = useMemo(
    () => visibleWave.map(p => (p.timestamp ? p.timestamp.split(/[T ]/)[1]?.slice(0, 8) : `#${p.row_index}`)),
    [visibleWave]
  );

  const accelData = useMemo(() => ({
    labels,
    datasets: [
      { label: 'Accel Mag (g)', data: visibleWave.map(p => p.accel_magnitude), borderColor: '#f43f5e', borderWidth: 2, pointRadius: 0 },
      { label: 'Accel X', data: visibleWave.map(p => p.accel_x), borderColor: '#06b6d4', borderWidth: 1.2, pointRadius: 0 },
      { label: 'Accel Y', data: visibleWave.map(p => p.accel_y), borderColor: '#a855f7', borderWidth: 1.2, pointRadius: 0 },
    ],
  }), [labels, visibleWave]);

  const speedGyroData = useMemo(() => ({
    labels,
    datasets: [
      { label: 'Speed (km/h)', data: visibleWave.map(p => p.speed ?? null), borderColor: '#10b981', borderWidth: 2, pointRadius: 0, fill: true, backgroundColor: 'rgba(16,185,129,0.12)' },
      { label: 'Gyro Mag (deg/s)', data: visibleWave.map(p => p.gyro_magnitude), borderColor: '#f59e0b', borderWidth: 1.4, pointRadius: 0 },
    ],
  }), [labels, visibleWave]);

  const chartOpts = useMemo(() => ({
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } },
    scales: {
      x: { ticks: { color: '#64748b', maxTicksLimit: 8, font: { size: 10 } }, grid: { color: 'rgba(148,163,184,0.06)' } },
      y: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(148,163,184,0.1)' } },
    },
  }), []);

  const scoreColor = safetyScore >= 80 ? 'var(--status-safe)' : safetyScore >= 55 ? 'var(--accent-cyan)' : safetyScore >= 35 ? 'var(--accent-amber)' : 'var(--accent-rose)';

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Control & Connection Bar */}
      <div className="card" style={{ borderColor: wsConnected ? 'var(--border-accent)' : 'rgba(239, 68, 68, 0.35)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.25rem' }}>
              <Radio size={19} color="var(--accent-cyan)" />
              <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.18rem', fontWeight: 700, color: '#fff' }}>
                Live Telemetry Monitor
              </h2>
              <span className={`badge ${wsConnected ? 'badge-low' : 'badge-critical'}`} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
                {wsConnected ? <><Wifi size={12} /> WS Connected</> : <><WifiOff size={12} /> Disconnected</>}
              </span>
              <span className="badge badge-medium" style={{ fontSize: '0.68rem' }}>SIMULATED TELEMETRY</span>
            </div>
            <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              Session: {sessionId ? sessionId.slice(0, 8) : '—'} • Packets: {packetCount} • State: {simState.toUpperCase()}
              {lastPacket?.timestamp ? ` • Last: ${lastPacket.timestamp.split(/[T ]/)[1]?.slice(0, 8)}` : ''}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <select
              className="form-select"
              aria-label="Simulation scenario"
              value={scenario}
              onChange={(e) => {
                setScenario(e.target.value);
                if (simState !== 'idle') send({ action: 'scenario', scenario: e.target.value });
              }}
              style={{ width: 'auto', fontSize: '0.82rem' }}
            >
              {scenarios.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>

            <select
              className="form-select"
              aria-label="Simulation speed"
              value={simSpeed}
              onChange={(e) => {
                const sp = Number(e.target.value);
                setSimSpeed(sp);
                send({ action: 'speed', speed: sp });
              }}
              style={{ width: 'auto', fontSize: '0.82rem' }}
            >
              <option value={1}>1x (10 Hz)</option>
              <option value={2}>2x</option>
              <option value={4}>4x</option>
            </select>

            {simState === 'idle' && (
              <button className="btn btn-primary btn-sm" onClick={handleStart} disabled={!wsConnected} id="btn-live-start">
                <Play size={14} /> Start
              </button>
            )}
            {simState === 'running' && (
              <button className="btn btn-secondary btn-sm" onClick={() => send({ action: 'pause' })}>
                <Pause size={14} /> Pause
              </button>
            )}
            {simState === 'paused' && (
              <button className="btn btn-primary btn-sm" onClick={() => send({ action: 'resume' })}>
                <Play size={14} /> Resume
              </button>
            )}
            {simState !== 'idle' && (
              <button className="btn btn-danger btn-sm" onClick={() => send({ action: 'stop', save: true })} id="btn-live-stop">
                <Square size={14} /> Stop &amp; Save
              </button>
            )}
            {!wsConnected && (
              <button className="btn btn-secondary btn-sm" onClick={() => setReconnectToken(t => t + 1)} id="btn-live-reconnect">
                <Wifi size={14} /> Reconnect
              </button>
            )}
          </div>
        </div>

        {errorMsg && <div className="alert alert-danger" style={{ marginTop: '0.85rem', fontSize: '0.82rem' }}>{errorMsg}</div>}
        {savedNotice && (
          <div className="alert alert-success" style={{ marginTop: '0.85rem', fontSize: '0.82rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <CheckCircle2 size={16} />
            <span>
              Live session saved to Trip History: <strong>{savedNotice.filename}</strong> (Score: {savedNotice.safety_score}, Events: {savedNotice.event_count}, Anomalies: {savedNotice.anomaly_count}).
            </span>
          </div>
        )}
      </div>

      {/* Live KPI Cards */}
      <div className="metrics-grid">
        <div className="metric-card">
          <div className="metric-icon-box"><Gauge size={22} /></div>
          <div className="metric-info">
            <div className="metric-label">Live Safety Score</div>
            <div className="metric-value" style={{ color: scoreColor }}>{Math.round(safetyScore)}</div>
            <div className="metric-meta">{deductions.length ? `Last: -${deductions[deductions.length - 1].amount} (${deductions[deductions.length - 1].reason})` : 'No deductions'}</div>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-box"><Activity size={22} /></div>
          <div className="metric-info">
            <div className="metric-label">Accel / Gyro</div>
            <div className="metric-value" style={{ fontSize: '1.2rem' }}>
              {lastPacket ? `${lastPacket.accel_magnitude.toFixed(2)} g` : '—'}
            </div>
            <div className="metric-meta">
              {lastPacket ? `Gyro: ${lastPacket.gyro_magnitude.toFixed(1)} deg/s` : 'Waiting for stream'}
            </div>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-box"><Cpu size={22} /></div>
          <div className="metric-info">
            <div className="metric-label">Speed &amp; Simulated GPS</div>
            <div className="metric-value" style={{ fontSize: '1.2rem' }}>
              {lastPacket?.speed != null ? `${lastPacket.speed.toFixed(1)} km/h` : '—'}
            </div>
            <div className="metric-meta">
              {lastPacket?.gps_lat != null ? `${lastPacket.gps_lat.toFixed(4)}, ${lastPacket.gps_lon.toFixed(4)} (sim)` : 'No GPS fix'}
            </div>
          </div>
        </div>

        <div className={`metric-card ${mlState?.is_anomaly ? 'warning' : 'success'}`}>
          <div className="metric-icon-box"><ShieldCheck size={22} /></div>
          <div className="metric-info">
            <div className="metric-label">Real-Time AI Classification</div>
            <div className="metric-value" style={{ fontSize: '1.05rem' }}>
              {mlState?.predicted_label || 'Normal Riding'}
            </div>
            <div className="metric-meta">
              {mlState?.ml_confidence != null ? `Conf: ${(mlState.ml_confidence * 100).toFixed(0)}% • ` : ''}
              Anomalies: {anomalyCount} • {mlState?.hybrid_label || 'Normal Riding'}
            </div>
          </div>
        </div>
      </div>

      {/* Live Waveforms */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title"><Activity size={17} color="var(--accent-cyan)" /> Live Acceleration Waveform (g)</div>
            <select className="form-select" value={windowLen} onChange={(e) => setWindowLen(Number(e.target.value))} style={{ width: 'auto', fontSize: '0.75rem', padding: '0.2rem 0.5rem' }}>
              <option value={50}>50 pts</option>
              <option value={80}>80 pts</option>
              <option value={150}>150 pts</option>
            </select>
          </div>
          <div style={{ height: '240px' }}><Line data={accelData} options={chartOpts} /></div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title"><Gauge size={17} color="var(--accent-emerald)" /> Live Speed &amp; Gyroscope</div>
          </div>
          <div style={{ height: '240px' }}><Line data={speedGyroData} options={chartOpts} /></div>
        </div>
      </div>

      {/* Live Alert Feed & Live GPS Map */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title"><AlertTriangle size={17} color="var(--accent-amber)" /> Live Alert Feed ({alerts.length})</div>
          </div>
          <div style={{ maxHeight: '300px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {alerts.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', textAlign: 'center', padding: '2rem' }}>
                No alerts emitted yet. Start a simulation scenario (e.g., Aggressive, Sudden Braking, or Suspected Crash).
              </div>
            ) : (
              alerts.map(a => (
                <div key={a.id} style={{
                  padding: '0.65rem 0.85rem',
                  borderRadius: 'var(--radius-sm)',
                  background: a.level === 'critical' ? 'hsla(0, 84%, 60%, 0.14)' : 'hsla(222, 47%, 9%, 0.75)',
                  border: `1px solid ${a.level === 'critical' ? 'hsla(0, 84%, 60%, 0.45)' : 'var(--border-subtle)'}`,
                  fontSize: '0.8rem',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.2rem' }}>
                    <strong style={{ color: a.level === 'critical' ? 'var(--accent-rose)' : 'var(--text-main)', display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
                      {a.level === 'critical' && <Flame size={14} />}
                      {a.title}
                    </strong>
                    <span className="badge badge-medium" style={{ fontSize: '0.65rem' }}>{a.level.toUpperCase()}</span>
                  </div>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '0.76rem' }}>{a.message}</div>
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.68rem', fontFamily: 'var(--font-mono)', marginTop: '0.2rem' }}>
                    {a.timestamp?.split(/[T ]/)[1]?.slice(0, 8)} • {a.evidence_type}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="card" style={{ padding: '0.75rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0.25rem 0.5rem 0.6rem', fontSize: '0.82rem' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', fontWeight: 600 }}>
              <MapPin size={16} color="var(--accent-purple)" /> Live Route Tracking
            </span>
            <span className="badge badge-medium" style={{ fontSize: '0.65rem' }}>SIMULATED GPS</span>
          </div>
          <div ref={mapContainerRef} style={{ height: '275px', borderRadius: 'var(--radius-sm)', overflow: 'hidden' }} />
        </div>
      </div>

      {/* Connected Telemetry Clients & Active Sessions */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Smartphone size={17} color="var(--accent-cyan)" />
            <span>Connected Devices &amp; Active Sessions ({connectedDevices.length})</span>
          </div>
          <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
            Real device telemetry and simulated sessions are explicitly distinguished
          </span>
        </div>
        {connectedDevices.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', fontSize: '0.84rem', textAlign: 'center', padding: '1rem' }}>
            No active telemetry clients or simulator sessions connected yet.
          </div>
        ) : (
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Device / Session</th>
                  <th>Data Origin</th>
                  <th>Packets</th>
                  <th>Safety Score</th>
                  <th>AI Behaviour</th>
                  <th>Anomalies</th>
                  <th>Last Seen</th>
                </tr>
              </thead>
              <tbody>
                {connectedDevices.map(dev => (
                  <tr key={dev.session_id}>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.78rem' }}>
                      <strong>{dev.device_id}</strong>
                      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>{dev.session_id.slice(0, 14)}</div>
                    </td>
                    <td>
                      <span className={`badge ${dev.is_simulated ? 'badge-medium' : 'badge-low'}`} style={{ fontSize: '0.65rem' }}>
                        {dev.is_simulated ? 'SIMULATED' : 'REAL DEVICE'}
                      </span>
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{dev.packet_count}</td>
                    <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 700 }}>{Math.round(dev.safety_score ?? 100)}</td>
                    <td>{dev.behavior || 'Normal Riding'}</td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{dev.anomaly_count ?? 0}</td>
                    <td style={{ fontSize: '0.74rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      {dev.last_seen ? dev.last_seen.split(/[T ]/)[1]?.slice(0, 8) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
