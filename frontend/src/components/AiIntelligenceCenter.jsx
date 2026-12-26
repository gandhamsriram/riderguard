import React, { useState, useEffect } from 'react';
import { Line, Bar } from 'react-chartjs-2';
import {
  BrainCircuit,
  AlertTriangle,
  TrendingUp,
  Activity,
  RefreshCw,
  ShieldAlert,
  BarChart3,
} from 'lucide-react';
import { getPredictiveOverview, runPredictiveScan, getCrashPatterns } from '../api';

export default function AiIntelligenceCenter({ trips = [], initialAnalysisId = '' }) {
  const [section, setSection] = useState('overview');
  const [data, setData] = useState(null);
  const [crashTripId, setCrashTripId] = useState(initialAnalysisId || '');
  const [crashReport, setCrashReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const load = async () => {
    setBusy(true);
    setErr('');
    try {
      const res = await getPredictiveOverview();
      setData(res);
    } catch (e) {
      setErr(e.message || 'Failed to load AI Intelligence Center.');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    const id = crashTripId || trips[0]?.id;
    if (!id) return;
    getCrashPatterns(id).then(setCrashReport).catch(() => setCrashReport(null));
  }, [crashTripId, trips]);

  const lvlBadge = (lvl) => {
    if (lvl === 'CRITICAL' || lvl === 'critical') return 'badge-critical';
    if (lvl === 'HIGH' || lvl === 'high') return 'badge-high';
    if (lvl === 'MODERATE' || lvl === 'warning') return 'badge-medium';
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

  const pred = data?.latest_prediction;
  const trends = data?.trends;
  const baseline = data?.baseline;
  const warnings = data?.recent_warnings || [];
  const evalRep = data?.model_evaluation;
  const rfEval = evalRep?.synthetic_evaluation?.random_forest;
  const ifEval = evalRep?.synthetic_evaluation?.isolation_forest;

  const SECTIONS = [
    { id: 'overview', label: 'Overview' },
    { id: 'prediction', label: 'Risk Prediction' },
    { id: 'warnings', label: `Early Warnings (${warnings.length})` },
    { id: 'baseline', label: 'Behaviour Learning' },
    { id: 'crash', label: 'Crash Patterns' },
    { id: 'models', label: 'Model Performance' },
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <div className="card" style={{ padding: '0.9rem 1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.75rem' }}>
          <div className="card-title"><BrainCircuit size={19} color="var(--accent-cyan)" /> AI Intelligence Center (Phase 8)</div>
          <button className="btn btn-primary btn-sm" disabled={busy} onClick={async () => { await runPredictiveScan(); await load(); }}>
            <RefreshCw size={14} className={busy ? 'spin-animation' : ''} /> Recompute Risk
          </button>
        </div>
        <div className="sub-tabs" role="tablist" aria-label="AI Intelligence Center Sections">
          {SECTIONS.map(s => {
            const active = section === s.id;
            return (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={active}
                className={`sub-tab-btn ${active ? 'active' : ''}`}
                onClick={() => setSection(s.id)}
              >
                {s.label}
              </button>
            );
          })}
        </div>
      </div>

      {err && <div className="alert alert-danger" style={{ fontSize: '0.82rem' }}>{err}</div>}

      {section === 'overview' && (
        <>
          <div className="metrics-grid">
            <div className="metric-card">
              <div className="metric-info">
                <div className="metric-label">Predicted Risk Score</div>
                <div className="metric-value">{pred?.risk_score ?? '—'}</div>
                <div className="metric-meta">Uncertainty: {pred?.uncertainty || 'N/A'}</div>
              </div>
            </div>
            <div className="metric-card warning">
              <div className="metric-info">
                <div className="metric-label">Risk Classification</div>
                <div style={{ marginTop: '0.25rem' }}><span className={`badge ${lvlBadge(pred?.risk_level)}`}>{pred?.risk_level || 'N/A'}</span></div>
                <div className="metric-meta">Not a guaranteed crash</div>
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-info">
                <div className="metric-label">Temporal Risk Trend</div>
                <div className="metric-value" style={{ fontSize: '1.1rem', textTransform: 'capitalize' }}>{trends?.trend || 'insufficient_data'}</div>
                <div className="metric-meta">Based on real stored trips</div>
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-info">
                <div className="metric-label">Early Warnings</div>
                <div className="metric-value">{warnings.length}</div>
                <div className="metric-meta">Deduplicated alerts</div>
              </div>
            </div>
          </div>

          {pred && (
            <div className="card">
              <div className="card-header"><div className="card-title"><Activity size={17} color="var(--accent-cyan)" /> Explainable Risk Insight</div></div>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', lineHeight: 1.55 }}>{pred.explanation}</p>
            </div>
          )}
        </>
      )}

      {section === 'prediction' && (
        <div className="grid-2">
          <div className="card">
            <div className="card-header"><div className="card-title"><BarChart3 size={17} color="var(--accent-cyan)" /> Risk Factor Breakdown</div></div>
            {pred?.contributing_factors?.length ? (
              <div style={{ height: '240px' }}>
                <Bar
                  data={{
                    labels: pred.contributing_factors.map(f => f.factor),
                    datasets: [{ label: 'Risk Points', data: pred.contributing_factors.map(f => f.contribution), backgroundColor: '#06b6d4' }],
                  }}
                  options={chartOpts}
                />
              </div>
            ) : <div style={{ color: 'var(--text-muted)', padding: '2rem' }}>No prediction data.</div>}
          </div>

          <div className="card">
            <div className="card-header"><div className="card-title"><TrendingUp size={17} color="var(--accent-emerald)" /> Historical Risk Trend</div></div>
            {trends?.series?.length ? (
              <div style={{ height: '240px' }}>
                <Line
                  data={{
                    labels: trends.series.map(s => (s.timestamp || '').slice(5, 16).replace('T', ' ')),
                    datasets: [{ label: 'Risk Score (0-100)', data: trends.series.map(s => s.risk_score), borderColor: '#f59e0b', backgroundColor: 'rgba(245,158,11,0.16)', fill: true, tension: 0.25 }],
                  }}
                  options={chartOpts}
                />
              </div>
            ) : <div style={{ color: 'var(--text-muted)', padding: '2rem' }}>Insufficient historical predictions.</div>}
          </div>
        </div>
      )}

      {section === 'warnings' && (
        <div className="card">
          <div className="card-header"><div className="card-title"><AlertTriangle size={17} color="var(--accent-amber)" /> Early Warning History ({warnings.length})</div></div>
          {warnings.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', padding: '1.5rem', textAlign: 'center' }}>No early warnings triggered from stored trips.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {warnings.map(w => (
                <div key={w.id} style={{ padding: '0.75rem 1rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222,47%,9%,0.75)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>{w.title}</strong>
                    <span className={`badge ${lvlBadge(w.severity)}`} style={{ fontSize: '0.65rem' }}>{w.severity.toUpperCase()}</span>
                  </div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>{w.message}</div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--accent-cyan)', fontFamily: 'var(--font-mono)', marginTop: '0.2rem' }}>{w.evidence}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {section === 'baseline' && (
        <div className="card">
          <div className="card-header"><div className="card-title">Personalized Rider Baseline</div></div>
          {!baseline?.sufficient_data ? (
            <div className="alert alert-warning" style={{ fontSize: '0.84rem' }}>
              {baseline?.message || 'Insufficient rider history to establish a personalized baseline.'}
            </div>
          ) : (
            <div className="metrics-grid">
              <div className="metric-card"><div className="metric-info"><div className="metric-label">Avg Safety Score</div><div className="metric-value">{baseline.baseline.avg_safety_score}</div><div className="metric-meta">{baseline.trip_count} trips</div></div></div>
              <div className="metric-card"><div className="metric-info"><div className="metric-label">Avg Events / Trip</div><div className="metric-value">{baseline.baseline.avg_events_per_trip}</div></div></div>
              <div className="metric-card"><div className="metric-info"><div className="metric-label">Avg Braking / Trip</div><div className="metric-value">{baseline.baseline.avg_braking_per_trip}</div></div></div>
              <div className="metric-card"><div className="metric-info"><div className="metric-label">Latest Status</div><div className="metric-value" style={{ fontSize: '1.05rem', textTransform: 'capitalize' }}>{baseline.latest_comparison?.status?.replace(/_/g, ' ')}</div></div></div>
            </div>
          )}
        </div>
      )}

      {section === 'crash' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title"><ShieldAlert size={17} color="var(--accent-rose)" /> Crash Pattern Evidence Analysis</div>
            <select className="form-select" value={crashTripId || trips[0]?.id || ''} onChange={(e) => setCrashTripId(e.target.value)} style={{ width: 'auto', fontSize: '0.8rem' }}>
              {trips.map(t => <option key={t.id} value={t.id}>{t.filename}</option>)}
            </select>
          </div>
          {crashReport && (
            <>
              <div style={{ marginBottom: '0.75rem' }}>
                <span className={`badge ${crashReport.pattern_status === 'no_crash_pattern' ? 'badge-low' : 'badge-critical'}`}>
                  {crashReport.pattern_status.replace(/_/g, ' ').toUpperCase()}
                </span>
                <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginLeft: '0.6rem' }}>
                  Confirmed Accident: <strong>NO (requires physical verification)</strong>
                </span>
              </div>
              <ul style={{ paddingLeft: '1.2rem', fontSize: '0.83rem', color: 'var(--text-secondary)', lineHeight: 1.55 }}>
                {(crashReport.evidence || []).map((ev, i) => <li key={i}>{ev}</li>)}
              </ul>
              {crashReport.missing_sensors?.length > 0 && (
                <div className="alert alert-warning" style={{ marginTop: '0.8rem', fontSize: '0.78rem' }}>
                  <strong>Missing Sensors:</strong> {crashReport.missing_sensors.join(', ')}
                </div>
              )}
              <div style={{ fontSize: '0.73rem', color: 'var(--text-muted)', marginTop: '0.65rem' }}>{crashReport.disclaimer}</div>
            </>
          )}
        </div>
      )}

      {section === 'models' && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">Model Evaluation Center — {evalRep?.model_version || 'N/A'}</div>
            <span className="badge badge-medium">SYNTHETIC EXPERIMENTAL ONLY</span>
          </div>
          <div className="alert alert-warning" style={{ marginBottom: '1rem', fontSize: '0.8rem' }}>
            {evalRep?.real_world_evaluation?.message || 'Real-world evaluation is not yet available.'}
          </div>
          <div className="grid-2">
            <div style={{ padding: '0.85rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222,47%,9%,0.7)', border: '1px solid var(--border-subtle)', fontSize: '0.82rem' }}>
              <strong style={{ color: 'var(--accent-cyan)' }}>Random Forest (Held-Out Synthetic)</strong>
              <div style={{ marginTop: '0.4rem', fontFamily: 'var(--font-mono)' }}>
                Precision: {rfEval?.precision_macro ?? 'N/A'} | Recall: {rfEval?.recall_macro ?? 'N/A'}<br />
                Macro-F1: {rfEval?.f1_macro ?? 'N/A'} | FNR: {rfEval?.false_negative_rate ?? 'N/A'}<br />
                Train/Test: {evalRep?.train_size ?? '—'} / {evalRep?.test_size ?? '—'} windows
              </div>
            </div>
            <div style={{ padding: '0.85rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222,47%,9%,0.7)', border: '1px solid var(--border-subtle)', fontSize: '0.82rem' }}>
              <strong style={{ color: 'var(--accent-emerald)' }}>Isolation Forest (Held-Out Synthetic)</strong>
              <div style={{ marginTop: '0.4rem', fontFamily: 'var(--font-mono)' }}>
                Precision: {ifEval?.precision ?? 'N/A'} | Recall: {ifEval?.recall ?? 'N/A'}<br />
                F1-Score: {ifEval?.f1_score ?? 'N/A'}<br />
                FP Rate: {ifEval?.false_positive_rate ?? 'N/A'} | FN Rate: {ifEval?.false_negative_rate ?? 'N/A'}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
