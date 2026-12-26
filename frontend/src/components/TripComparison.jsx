import React, { useState, useEffect, useMemo } from 'react';
import {
  Chart as ChartJS,
  RadialLinearScale,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import { Radar, Bar, Line } from 'react-chartjs-2';
import {
  GitCompare,
  TrendingUp,
  TrendingDown,
  Minus,
  RefreshCw,
  FileDown,
  AlertCircle,
  Award,
} from 'lucide-react';
import { getHistory, compareTrips, getReportDownloadUrl } from '../api';

ChartJS.register(
  RadialLinearScale,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Tooltip,
  Legend,
  Filler
);

const PALETTE = [
  { border: '#06b6d4', bg: 'rgba(6, 182, 212, 0.22)' },
  { border: '#a855f7', bg: 'rgba(168, 85, 247, 0.22)' },
  { border: '#10b981', bg: 'rgba(16, 185, 129, 0.22)' },
  { border: '#f59e0b', bg: 'rgba(245, 158, 11, 0.22)' },
  { border: '#ef4444', bg: 'rgba(239, 68, 68, 0.22)' },
];

export default function TripComparison() {
  const [history, setHistory] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    async function load() {
      try {
        const res = await getHistory();
        const list = res.analyses || [];
        setHistory(list);
        if (list.length >= 2) {
          setSelectedIds([list[0].id, list[1].id]);
        }
      } catch (err) {
        setErrorMsg(err.message || 'Failed to load trip history.');
      }
    }
    load();
  }, []);

  const runCompare = async (ids = selectedIds) => {
    if (ids.length < 2) {
      setErrorMsg('Please select at least 2 historical trips to compare.');
      return;
    }
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await compareTrips(ids);
      setComparison(res);
    } catch (err) {
      setErrorMsg(err.message || 'Comparison failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedIds.length >= 2 && !comparison && !loading) {
      runCompare(selectedIds);
    }
  }, [selectedIds.length]);

  const toggleTrip = (id) => {
    setSelectedIds(prev => {
      if (prev.includes(id)) return prev.filter(x => x !== id);
      if (prev.length >= 5) return prev;
      return [...prev, id];
    });
  };

  const trips = useMemo(() => comparison?.trips || [], [comparison]);
  const summary = comparison?.summary || null;

  const radarData = useMemo(() => {
    if (!trips.length) return null;
    const allCats = Array.from(
      new Set(trips.flatMap(t => Object.keys(t.category_scores || {})))
    );
    if (!allCats.length) return null;
    return {
      labels: allCats,
      datasets: trips.map((t, i) => ({
        label: `${t.filename.slice(0, 22)} (${t.safety_score})`,
        data: allCats.map(c => t.category_scores?.[c] ?? 0),
        borderColor: PALETTE[i % PALETTE.length].border,
        backgroundColor: PALETTE[i % PALETTE.length].bg,
        borderWidth: 2,
      })),
    };
  }, [trips]);

  const barData = useMemo(() => {
    if (!trips.length) return null;
    const cats = [
      { key: 'sudden_braking', label: 'Braking' },
      { key: 'high_acceleration', label: 'High Accel' },
      { key: 'abrupt_rotation', label: 'Rotation' },
      { key: 'suspected_impact', label: 'Impact' },
      { key: 'possible_crash', label: 'Crash' },
      { key: 'speed_anomaly', label: 'Speed Drop' },
      { key: 'instability', label: 'Instability' },
    ];
    return {
      labels: cats.map(c => c.label),
      datasets: trips.map((t, i) => ({
        label: t.filename.slice(0, 22),
        data: cats.map(c => t.category_counts?.[c.key] ?? 0),
        backgroundColor: PALETTE[i % PALETTE.length].border,
      })),
    };
  }, [trips]);

  const trendData = useMemo(() => {
    if (!trips.length) return null;
    return {
      labels: trips.map(t => `${t.created_at.slice(5, 10)} ${t.filename.slice(0, 12)}`),
      datasets: [
        {
          label: 'Safety Score (0-100)',
          data: trips.map(t => t.safety_score),
          borderColor: '#10b981',
          backgroundColor: 'rgba(16, 185, 129, 0.15)',
          fill: true,
          tension: 0.25,
        },
        {
          label: 'Events / km',
          data: trips.map(t => t.events_per_km ?? null),
          borderColor: '#f59e0b',
          borderDash: [5, 4],
          tension: 0.25,
        },
      ],
    };
  }, [trips]);

  const renderTrendBadge = (trend, delta) => {
    if (trend === 'improved') {
      return (
        <span className="badge badge-low" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
          <TrendingUp size={13} /> +{delta} pts IMPROVED
        </span>
      );
    }
    if (trend === 'deteriorated') {
      return (
        <span className="badge badge-critical" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
          <TrendingDown size={13} /> {delta} pts DETERIORATED
        </span>
      );
    }
    return (
      <span className="badge badge-medium" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
        <Minus size={13} /> {delta >= 0 ? `+${delta}` : delta} pts STABLE
      </span>
    );
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { labels: { color: '#cbd5e1', font: { family: 'Inter', size: 11 } } },
    },
    scales: {
      x: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8', font: { size: 10 } } },
      y: { grid: { color: 'rgba(255,255,255,0.08)' }, ticks: { color: '#94a3b8', font: { size: 10 } } },
    },
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Trip Selector Card */}
      <div className="card">
        <div className="card-header">
          <div>
            <div className="card-title">
              <GitCompare size={19} color="var(--accent-cyan)" />
              <span>Multi-Trip Safety &amp; Performance Comparison</span>
            </div>
            <div className="card-subtitle">
              Select 2 to 5 historical trips to compare safety scores, event density, speeds, and category trends.
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            {trips.length >= 2 && (
              <a
                href={getReportDownloadUrl(trips[trips.length - 1].id, trips.map(t => t.id))}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary btn-sm"
              >
                <FileDown size={14} /> Export Comparison PDF
              </a>
            )}
            <button
              className="btn btn-primary btn-sm"
              onClick={() => runCompare()}
              disabled={loading || selectedIds.length < 2}
            >
              {loading ? <RefreshCw size={14} className="spin-animation" /> : <GitCompare size={14} />}
              <span>Compare ({selectedIds.length})</span>
            </button>
          </div>
        </div>

        {errorMsg && (
          <div className="alert alert-danger" style={{ marginBottom: '1rem', fontSize: '0.825rem' }}>
            <AlertCircle size={16} />
            <span>{errorMsg}</span>
          </div>
        )}

        {history.length < 2 ? (
          <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)', fontSize: '0.875rem' }}>
            At least 2 saved analyses are needed for comparison. Run another preset or upload a second dataset.
          </div>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
            {history.map(item => {
              const checked = selectedIds.includes(item.id);
              return (
                <button
                  key={item.id}
                  onClick={() => toggleTrip(item.id)}
                  className={`btn btn-sm ${checked ? 'btn-primary' : 'btn-secondary'}`}
                  style={{ fontSize: '0.78rem', gap: '0.4rem' }}
                >
                  <span>{item.filename.slice(0, 26)}</span>
                  <span style={{ opacity: 0.85, fontFamily: 'var(--font-mono)' }}>
                    ({item.safety_score != null ? Math.round(item.safety_score) : '—'})
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Summary KPI Cards */}
      {summary && (
        <>
          <div className="metrics-grid">
          <div className={`metric-card ${summary.overall_trend === 'improved' ? 'success' : summary.overall_trend === 'deteriorated' ? 'danger' : 'warning'}`}>
            <div className="metric-info">
              <div className="metric-label">Overall Score Trend</div>
              <div style={{ marginTop: '0.35rem' }}>
                {renderTrendBadge(summary.overall_trend, summary.score_delta)}
              </div>
              <div className="metric-meta">Baseline → Latest selected trip</div>
            </div>
          </div>

          <div className="metric-card success">
            <div className="metric-info">
              <div className="metric-label">Best Safety Score</div>
              <div className="metric-value">{summary.best_trip_score}</div>
              <div className="metric-meta" style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                <Award size={12} /> Peak across {summary.compared_count} trips
              </div>
            </div>
          </div>

          <div className="metric-card warning">
            <div className="metric-info">
              <div className="metric-label">Event Count Delta</div>
              <div className="metric-value">
                {summary.events_delta > 0 ? `+${summary.events_delta}` : summary.events_delta}
              </div>
              <div className="metric-meta">
                {summary.events_per_km_delta != null ? `${summary.events_per_km_delta > 0 ? '+' : ''}${summary.events_per_km_delta} events/km` : 'GPS distance unavailable'}
              </div>
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-info">
              <div className="metric-label">Average Safety Score</div>
              <div className="metric-value">{summary.avg_safety_score}</div>
              <div className="metric-meta">Mean across selected trips</div>
            </div>
          </div>
        </div>

        {summary.comparison_explanation && (
          <div className="card" style={{ padding: '0.9rem 1.25rem', border: '1px solid hsla(186, 100%, 50%, 0.25)' }}>
            <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--accent-cyan)', textTransform: 'uppercase', marginBottom: '0.25rem' }}>
              Intelligent Comparison Summary (Deterministic Metric Analysis)
            </div>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
              {summary.comparison_explanation}
            </div>
          </div>
        )}
        </>
      )}

      {/* Charts Grid */}
      {trips.length >= 2 && (
        <>
          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <div className="card-title">Safety Category Radar</div>
              </div>
              <div style={{ height: '300px' }}>
                {radarData ? (
                  <Radar
                    data={radarData}
                    options={{
                      responsive: true,
                      maintainAspectRatio: false,
                      scales: {
                        r: {
                          min: 0,
                          max: 100,
                          grid: { color: 'rgba(255,255,255,0.1)' },
                          angleLines: { color: 'rgba(255,255,255,0.1)' },
                          pointLabels: { color: '#cbd5e1', font: { size: 11 } },
                          ticks: { color: '#64748b', backdropColor: 'transparent' },
                        },
                      },
                      plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } },
                    }}
                  />
                ) : (
                  <div style={{ color: 'var(--text-muted)', textAlign: 'center', paddingTop: '5rem' }}>No category scores available.</div>
                )}
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">Event Counts by Category</div>
              </div>
              <div style={{ height: '300px' }}>
                {barData && <Bar data={barData} options={chartOptions} />}
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div className="card-title">Chronological Trend (Safety Score &amp; Events/km)</div>
            </div>
            <div style={{ height: '240px' }}>
              {trendData && <Line data={trendData} options={chartOptions} />}
            </div>
          </div>

          {/* Full Side-by-Side Table */}
          <div className="card">
            <div className="card-header">
              <div className="card-title">Detailed Telemetry Comparison Table</div>
            </div>
            <div className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Metric</th>
                    {trips.map(t => (
                      <th key={t.id}>{t.filename.slice(0, 22)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  <tr><td><strong>Safety Score</strong></td>{trips.map(t => <td key={t.id} style={{ fontFamily: 'var(--font-mono)', fontWeight: 700 }}>{t.safety_score}</td>)}</tr>
                  <tr><td><strong>Risk Tier</strong></td>{trips.map(t => <td key={t.id}>{t.risk_classification.replace(/_/g, ' ').toUpperCase()}</td>)}</tr>
                  <tr><td>Sudden Braking</td>{trips.map(t => <td key={t.id}>{t.category_counts.sudden_braking}</td>)}</tr>
                  <tr><td>High Acceleration</td>{trips.map(t => <td key={t.id}>{t.category_counts.high_acceleration}</td>)}</tr>
                  <tr><td>Abrupt Rotations</td>{trips.map(t => <td key={t.id}>{t.category_counts.abrupt_rotation}</td>)}</tr>
                  <tr><td>Suspected Impacts</td>{trips.map(t => <td key={t.id}>{t.category_counts.suspected_impact}</td>)}</tr>
                  <tr><td>Possible Crashes</td>{trips.map(t => <td key={t.id}>{t.category_counts.possible_crash}</td>)}</tr>
                  <tr><td>Events / km</td>{trips.map(t => <td key={t.id}>{t.events_per_km != null ? t.events_per_km : 'N/A'}</td>)}</tr>
                  <tr><td>Avg / Max Speed (km/h)</td>{trips.map(t => <td key={t.id}>{t.speed_avg_kmh != null ? `${t.speed_avg_kmh} / ${t.speed_max_kmh}` : 'N/A'}</td>)}</tr>
                  <tr><td>Accel Mean / P95 / Max (g)</td>{trips.map(t => <td key={t.id}>{t.accel_mean_g != null ? `${t.accel_mean_g} / ${t.accel_p95_g} / ${t.accel_max_g}` : 'N/A'}</td>)}</tr>
                  <tr><td>Distance (km)</td>{trips.map(t => <td key={t.id}>{t.distance_km.toFixed(2)}</td>)}</tr>
                  <tr><td>Duration (min)</td>{trips.map(t => <td key={t.id}>{t.duration_seconds > 0 ? (t.duration_seconds / 60).toFixed(1) : 'N/A'}</td>)}</tr>
                  <tr><td>ML Behavior Profile</td>{trips.map(t => <td key={t.id}>{t.ml_overall_behavior || 'Rule-based only'}</td>)}</tr>
                  <tr><td>ML Hybrid Assessment</td>{trips.map(t => <td key={t.id}>{t.ml_hybrid_label || 'N/A'}</td>)}</tr>
                  <tr><td>Anomaly Windows (IF)</td>{trips.map(t => <td key={t.id}>{t.ml_anomaly_count != null ? t.ml_anomaly_count : 'N/A'}</td>)}</tr>
                  <tr><td>Avg ML Confidence</td>{trips.map(t => <td key={t.id}>{t.ml_avg_confidence != null ? `${(t.ml_avg_confidence * 100).toFixed(1)}%` : 'N/A'}</td>)}</tr>
                  <tr><td>Model Version</td>{trips.map(t => <td key={t.id} style={{ fontFamily: 'var(--font-mono)', fontSize: '0.72rem' }}>{t.model_version || 'rule_based'}</td>)}</tr>
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
