import React, { useMemo } from 'react';
import {
  ShieldCheck,
  AlertTriangle,
  Activity,
  CheckCircle,
  XCircle,
  Cpu,
  Gauge,
  Flame,
  Radio,
  FileText,
  Clock,
  ArrowRight,
  Layers,
  Sparkles,
} from 'lucide-react';

export default function OverviewDashboard({
  analysis,
  historyList = [],
  predictiveSummary = null,
  onOpenEmergency,
  onSelectTrip,
  onNavigate,
}) {
  const platformStats = useMemo(() => {
    const list = Array.isArray(historyList) ? historyList : [];
    const totalTrips = list.length;
    const totalEvents = list.reduce((sum, item) => sum + (Number(item.event_count) || 0), 0);
    const scored = list.filter(item => item.safety_score != null);
    const avgScore = scored.length
      ? Math.round(scored.reduce((sum, item) => sum + Number(item.safety_score), 0) / scored.length)
      : null;

    const buckets = { lower: 0, moderate: 0, elevated: 0, high: 0 };
    for (const item of list) {
      const cls = (item.risk_classification || '').toLowerCase();
      if (cls.includes('lower') || cls === 'low') buckets.lower += 1;
      else if (cls.includes('moderate')) buckets.moderate += 1;
      else if (cls.includes('elevated')) buckets.elevated += 1;
      else if (cls.includes('high') || cls.includes('critical')) buckets.high += 1;
    }

    return {
      totalTrips,
      totalEvents,
      avgScore,
      buckets,
      recentTrips: list.slice(0, 4),
    };
  }, [historyList]);

  if (!analysis) return null;

  const score = Math.round(analysis.safety_score);
  const radius = 64;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (score / 100) * circumference;

  const getScoreColor = (val) => {
    if (val >= 80) return 'var(--status-safe)';
    if (val >= 60) return 'var(--accent-cyan)';
    if (val >= 40) return 'var(--status-elevated)';
    return 'var(--status-critical)';
  };

  const getRiskBadgeClass = (risk) => {
    switch (risk) {
      case 'lower_risk': return 'badge-low';
      case 'moderate_risk': return 'badge-medium';
      case 'elevated_risk': return 'badge-high';
      case 'high_risk': return 'badge-critical';
      default: return 'badge-medium';
    }
  };

  const scoreColor = getScoreColor(score);
  const crashDetected = analysis.accident_detection?.detected;
  const eventCount = analysis.events?.length || 0;
  const totalRows = analysis.data_quality?.total_rows || 0;
  const recentWarnings = predictiveSummary?.recent_warnings || [];
  const riskPred = predictiveSummary?.latest_prediction || null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Platform Overview Strip (real SQLite-backed metrics) */}
      {platformStats.totalTrips > 0 && (
        <div className="card" style={{ padding: '1rem 1.25rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.9rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Layers size={16} color="var(--accent-cyan)" />
              <span style={{ fontFamily: 'var(--font-display)', fontSize: '0.92rem', fontWeight: 700, color: 'var(--text-main)' }}>
                Platform Summary
              </span>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Live totals across stored analyses
              </span>
            </div>
            {onNavigate && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('history')}>
                  Trip History <ArrowRight size={13} />
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('intelligence')}>
                  Rider Intelligence <ArrowRight size={13} />
                </button>
              </div>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.85rem', alignItems: 'center' }}>
            <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'var(--bg-input)', border: '1px solid var(--border-subtle)' }}>
              <div className="metric-label">Total Analyses / Trips</div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.25rem', fontWeight: 700, marginTop: '0.12rem' }}>{platformStats.totalTrips}</div>
            </div>
            <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'var(--bg-input)', border: '1px solid var(--border-subtle)' }}>
              <div className="metric-label">Monitored Events</div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.25rem', fontWeight: 700, marginTop: '0.12rem' }}>{platformStats.totalEvents}</div>
            </div>
            <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'var(--bg-input)', border: '1px solid var(--border-subtle)' }}>
              <div className="metric-label">Average Safety Score</div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.25rem', fontWeight: 700, color: platformStats.avgScore != null ? getScoreColor(platformStats.avgScore) : 'var(--text-muted)', marginTop: '0.12rem' }}>
                {platformStats.avgScore != null ? `${platformStats.avgScore} / 100` : '—'}
              </div>
            </div>
            <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'var(--bg-input)', border: '1px solid var(--border-subtle)' }}>
              <div className="metric-label" style={{ marginBottom: '0.35rem' }}>Risk Distribution</div>
              <div className="risk-bar-track" role="img" aria-label={`Lower ${platformStats.buckets.lower}, Moderate ${platformStats.buckets.moderate}, Elevated ${platformStats.buckets.elevated}, High ${platformStats.buckets.high}`}>
                {platformStats.buckets.lower > 0 && <div style={{ width: `${(platformStats.buckets.lower / platformStats.totalTrips) * 100}%`, background: 'var(--status-safe)' }} title={`Lower risk: ${platformStats.buckets.lower}`} />}
                {platformStats.buckets.moderate > 0 && <div style={{ width: `${(platformStats.buckets.moderate / platformStats.totalTrips) * 100}%`, background: 'var(--status-mod)' }} title={`Moderate risk: ${platformStats.buckets.moderate}`} />}
                {platformStats.buckets.elevated > 0 && <div style={{ width: `${(platformStats.buckets.elevated / platformStats.totalTrips) * 100}%`, background: 'var(--status-elevated)' }} title={`Elevated risk: ${platformStats.buckets.elevated}`} />}
                {platformStats.buckets.high > 0 && <div style={{ width: `${(platformStats.buckets.high / platformStats.totalTrips) * 100}%`, background: 'var(--status-critical)' }} title={`High risk: ${platformStats.buckets.high}`} />}
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.66rem', color: 'var(--text-muted)', marginTop: '0.28rem', fontFamily: 'var(--font-mono)' }}>
                <span style={{ color: '#34d399' }}>L:{platformStats.buckets.lower}</span>
                <span style={{ color: '#38bdf8' }}>M:{platformStats.buckets.moderate}</span>
                <span style={{ color: '#fbbf24' }}>E:{platformStats.buckets.elevated}</span>
                <span style={{ color: '#f87171' }}>H:{platformStats.buckets.high}</span>
              </div>
            </div>
          </div>

          {(platformStats.recentTrips.length > 0 || riskPred || recentWarnings.length > 0) && (
            <div className="grid-2" style={{ marginTop: '0.9rem', gap: '0.85rem' }}>
              <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'rgba(7, 11, 20, 0.4)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '0.35rem', marginBottom: '0.45rem' }}>
                  <Clock size={13} color="var(--accent-cyan)" /> Recent Trips
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.32rem' }}>
                  {platformStats.recentTrips.map((t) => {
                    const active = t.id === analysis.id;
                    return (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => onSelectTrip && onSelectTrip(t.id)}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: '0.6rem',
                          width: '100%',
                          padding: '0.35rem 0.55rem',
                          borderRadius: 'var(--radius-sm)',
                          border: `1px solid ${active ? 'var(--border-accent)' : 'transparent'}`,
                          background: active ? 'var(--accent-cyan-soft)' : 'transparent',
                          color: 'var(--text-main)',
                          fontSize: '0.77rem',
                          cursor: 'pointer',
                          textAlign: 'left',
                        }}
                      >
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.filename}</span>
                        <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: t.safety_score != null ? getScoreColor(t.safety_score) : 'var(--text-muted)', flexShrink: 0 }}>
                          {t.safety_score != null ? Math.round(t.safety_score) : '—'}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div style={{ padding: '0.65rem 0.85rem', borderRadius: 'var(--radius-sm)', background: 'rgba(7, 11, 20, 0.4)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', gap: '0.35rem', marginBottom: '0.45rem' }}>
                  <Sparkles size={13} color="var(--accent-amber)" /> Predictive Risk &amp; Alerts
                </div>
                {riskPred ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', fontSize: '0.78rem' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                      <span style={{ color: 'var(--text-secondary)' }}>Latest Risk Score:</span>
                      <span className={`badge ${riskPred.risk_level === 'CRITICAL' ? 'badge-critical' : riskPred.risk_level === 'HIGH' ? 'badge-high' : riskPred.risk_level === 'MODERATE' ? 'badge-medium' : 'badge-low'}`}>
                        {riskPred.risk_score} • {riskPred.risk_level}
                      </span>
                    </div>
                    <div style={{ color: 'var(--text-muted)', fontSize: '0.74rem', lineHeight: 1.4 }}>
                      {recentWarnings.length > 0
                        ? `${recentWarnings.length} early warning(s) recorded. Latest: ${recentWarnings[0].title || recentWarnings[0].message || 'Review in AI Intelligence Center.'}`
                        : 'No active early warnings flagged across stored trips.'}
                    </div>
                  </div>
                ) : (
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.76rem' }}>
                    Open Rider Intelligence to compute predictive risk assessments and early warnings.
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Hero Score Gauge & Verdict Banner */}
      <div className="score-hero-container">
        <div className="score-gauge-box">
          <svg className="score-gauge-svg" viewBox="0 0 160 160">
            <circle
              className="score-gauge-bg"
              cx="80"
              cy="80"
              r={radius}
            />
            <circle
              className="score-gauge-bar"
              cx="80"
              cy="80"
              r={radius}
              style={{
                strokeDasharray: circumference,
                strokeDashoffset: strokeDashoffset,
                stroke: scoreColor,
              }}
            />
          </svg>
          <div className="score-gauge-center">
            <div className="score-gauge-number" style={{ color: scoreColor }}>
              {score}
            </div>
            <div className="score-gauge-max">/ 100</div>
          </div>
        </div>

        <div className="score-details">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
            <span className={`badge ${getRiskBadgeClass(analysis.risk_classification)}`} style={{ fontSize: '0.825rem', padding: '0.35rem 0.85rem' }}>
              {analysis.risk_classification.replace('_', ' ').toUpperCase()}
            </span>
            {analysis.is_synthetic && (
              <span className="badge badge-medium" style={{ background: 'hsla(265, 89%, 66%, 0.15)', color: 'var(--accent-purple)', border: '1px solid hsla(265, 89%, 66%, 0.3)' }}>
                Synthetic Research Dataset
              </span>
            )}
            <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
              Completed {new Date(analysis.completed_at).toLocaleTimeString()}
            </span>
          </div>

          <h2 className="score-verdict">{analysis.verdict}</h2>
          <p className="score-explanation">{analysis.verdict_explanation}</p>
        </div>

        {crashDetected && (
          <div style={{ 
            background: 'hsla(0, 84%, 60%, 0.15)', 
            border: '1px solid hsla(0, 84%, 60%, 0.4)', 
            borderRadius: 'var(--radius-md)', 
            padding: '1.25rem',
            textAlign: 'center',
            maxWidth: '260px',
            flexShrink: 0
          }}>
            <div style={{ color: 'var(--accent-rose)', fontWeight: 700, fontSize: '0.95rem', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.4rem', marginBottom: '0.4rem' }}>
              <AlertTriangle size={18} />
              <span>Severe Incident Flagged</span>
            </div>
            <p style={{ fontSize: '0.775rem', color: 'var(--text-secondary)', marginBottom: '0.85rem' }}>
              Potential crash or high-energy impact signature detected in telemetry.
            </p>
            <button 
              className="btn btn-danger btn-sm"
              onClick={onOpenEmergency}
              style={{ width: '100%' }}
              id="btn-hero-emergency-dispatch"
            >
              Simulate Emergency Alert
            </button>
          </div>
        )}
      </div>

      {/* KPI Metrics Grid */}
      <div className="metrics-grid">
        <div className={`metric-card ${score >= 70 ? 'success' : score >= 45 ? 'warning' : 'danger'}`}>
          <div className="metric-icon-box">
            <Gauge size={22} />
          </div>
          <div className="metric-info">
            <div className="metric-label">Composite Safety Score</div>
            <div className="metric-value">{score} <span style={{ fontSize: '0.9rem', color: 'var(--text-muted)' }}>/ 100</span></div>
            <div className="metric-meta">Weighted multi-axis score</div>
          </div>
        </div>

        <div className={`metric-card ${eventCount === 0 ? 'success' : eventCount < 5 ? 'warning' : 'danger'}`}>
          <div className="metric-icon-box">
            <Activity size={22} />
          </div>
          <div className="metric-info">
            <div className="metric-label">Harsh Maneuvers</div>
            <div className="metric-value">{eventCount}</div>
            <div className="metric-meta">{analysis.crash_events?.length || 0} critical events</div>
          </div>
        </div>

        <div className={`metric-card ${crashDetected ? 'danger' : 'success'}`}>
          <div className="metric-icon-box">
            <Flame size={22} />
          </div>
          <div className="metric-info">
            <div className="metric-label">Impact Detection</div>
            <div className="metric-value" style={{ fontSize: '1.35rem' }}>
              {crashDetected ? 'SUSPECTED' : 'CLEAR'}
            </div>
            <div className="metric-meta">
              {crashDetected ? 'Kinematic criteria met' : 'No collision signatures'}
            </div>
          </div>
        </div>

        <div className="metric-card success">
          <div className="metric-icon-box">
            <Cpu size={22} />
          </div>
          <div className="metric-info">
            <div className="metric-label">Data Points Processed</div>
            <div className="metric-value">{totalRows.toLocaleString()}</div>
            <div className="metric-meta">
              {analysis.available_signals?.length > 0
                ? `${analysis.available_signals.length} sensor channels active`
                : 'Legacy record (channel list not saved)'}
            </div>
          </div>
        </div>
      </div>

      {/* Phase 3: AI Intelligence Summary & Rider Behavior Report */}
      {analysis.ml_analysis && (() => {
        const ml = analysis.ml_analysis;
        const ms = ml.model_status || {};
        const hy = ml.hybrid_assessment || {};
        const br = ml.behavior_report || {};
        const confPct = ml.avg_ml_confidence != null ? `${(ml.avg_ml_confidence * 100).toFixed(1)}%` : 'N/A';

        return (
          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <div>
                  <div className="card-title">
                    <Cpu size={18} color="var(--accent-cyan)" />
                    <span>AI Intelligence Summary</span>
                  </div>
                  <div className="card-subtitle">
                    Hybrid rule-based + Random Forest + Isolation Forest assessment
                  </div>
                </div>
                <span className={`badge ${ms.status === 'ready' ? 'badge-low' : 'badge-medium'}`}>
                  {ms.status === 'ready' ? 'ML READY' : 'FALLBACK'}
                </span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.85rem', marginBottom: '1rem' }}>
                <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222, 47%, 9%, 0.7)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Model Version</div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.85rem', fontWeight: 700, color: 'var(--accent-cyan)' }}>
                    {ms.model_version || 'rule_based'}
                  </div>
                  {ms.experimental && (
                    <div style={{ fontSize: '0.68rem', color: 'var(--accent-amber)', marginTop: '0.15rem' }}>
                      Experimental ({ms.dataset_type})
                    </div>
                  )}
                </div>

                <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222, 47%, 9%, 0.7)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Hybrid Assessment</div>
                  <div style={{ fontSize: '0.9rem', fontWeight: 700, color: hy.emergency_recommended ? 'var(--accent-rose)' : 'var(--status-safe)' }}>
                    {hy.assessment_label || 'Normal Riding'}
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                    {hy.post_impact_inactivity ? 'Post-impact stillness detected' : 'Motion continuity checked'}
                  </div>
                </div>

                <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222, 47%, 9%, 0.7)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Anomalous Windows (IF)</div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.1rem', fontWeight: 800, color: ml.anomaly_count > 0 ? 'var(--accent-amber)' : 'var(--status-safe)' }}>
                    {ml.anomaly_count ?? 0}
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Anomaly ≠ accident</div>
                </div>

                <div style={{ padding: '0.75rem', borderRadius: 'var(--radius-sm)', background: 'hsla(222, 47%, 9%, 0.7)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Avg Classifier Confidence</div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.1rem', fontWeight: 800, color: 'var(--text-main)' }}>
                    {confPct}
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>Not crash probability</div>
                </div>
              </div>

              {hy.reasons?.length > 0 && (
                <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                  <strong style={{ color: 'var(--text-main)' }}>Evidence:</strong>
                  <ul style={{ paddingLeft: '1.15rem', marginTop: '0.3rem', display: 'flex', flexDirection: 'column', gap: '0.2rem' }}>
                    {hy.reasons.map((r, i) => <li key={i}>{r}</li>)}
                  </ul>
                </div>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <div className="card-title">
                    <ShieldCheck size={18} color="var(--accent-emerald)" />
                    <span>Rider Behaviour Intelligence Report</span>
                  </div>
                  <div className="card-subtitle">
                    Derived from detected events, ML behavior segments, and score factors
                  </div>
                </div>
                <span className={`badge ${br.overall_behavior === 'Normal' ? 'badge-low' : br.overall_behavior === 'Suspected Crash' ? 'badge-critical' : 'badge-high'}`}>
                  {br.overall_behavior || 'Normal'}
                </span>
              </div>

              <div style={{ display: 'flex', gap: '1rem', marginBottom: '0.9rem', fontSize: '0.82rem', flexWrap: 'wrap' }}>
                <div><span style={{ color: 'var(--text-muted)' }}>Normal Riding:</span> <strong style={{ color: 'var(--status-safe)', fontFamily: 'var(--font-mono)' }}>{br.normal_riding_pct ?? 0}%</strong></div>
                <div><span style={{ color: 'var(--text-muted)' }}>Aggressive Segments:</span> <strong style={{ color: 'var(--accent-amber)', fontFamily: 'var(--font-mono)' }}>{br.aggressive_riding_pct ?? 0}%</strong></div>
                <div><span style={{ color: 'var(--text-muted)' }}>Harsh Braking:</span> <strong style={{ fontFamily: 'var(--font-mono)' }}>{br.harsh_braking_events ?? 0}</strong></div>
                <div><span style={{ color: 'var(--text-muted)' }}>Crash Events:</span> <strong style={{ color: 'var(--accent-rose)', fontFamily: 'var(--font-mono)' }}>{br.suspected_crash_events ?? 0}</strong></div>
              </div>

              {br.contributing_factors?.length > 0 && (
                <div style={{ marginBottom: '0.85rem' }}>
                  <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '0.35rem' }}>
                    Main Safety-Score Factors:
                  </div>
                  <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                    {br.contributing_factors.map((cf, i) => (
                      <span key={i} className={`badge ${cf.impact === 'high' ? 'badge-critical' : cf.impact === 'moderate' ? 'badge-high' : 'badge-low'}`} style={{ fontSize: '0.7rem' }}>
                        {cf.category}: {cf.score}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div>
                <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--accent-cyan)', marginBottom: '0.35rem' }}>
                  Recommendations for Safer Riding:
                </div>
                <ul style={{ paddingLeft: '1.15rem', fontSize: '0.79rem', color: 'var(--text-secondary)', display: 'flex', flexDirection: 'column', gap: '0.3rem', lineHeight: 1.45 }}>
                  {(br.recommendations || []).map((rec, i) => <li key={i}>{rec}</li>)}
                </ul>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Category Score Breakdown & Methodology */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">
                <Activity size={18} color="var(--accent-cyan)" />
                <span>Riding Behavior Sub-Scores</span>
              </div>
              <div className="card-subtitle">
                Normalized performance across standard riding safety dimensions (0-100)
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.15rem' }}>
            {analysis.score_breakdown.map((item, idx) => (
              <div key={idx}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.35rem', fontSize: '0.85rem' }}>
                  <div style={{ fontWeight: 600, color: item.available ? 'var(--text-main)' : 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <span>{item.category}</span>
                    <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                      (weight {(item.weight * 100).toFixed(0)}%)
                    </span>
                  </div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: item.available ? getScoreColor(item.score) : 'var(--text-muted)' }}>
                    {item.available ? `${Math.round(item.score)}%` : 'N/A'}
                  </div>
                </div>

                <div style={{ 
                  height: '8px', 
                  backgroundColor: 'hsla(220, 30%, 20%, 0.7)', 
                  borderRadius: 'var(--radius-full)', 
                  overflow: 'hidden' 
                }}>
                  <div style={{ 
                    height: '100%', 
                    width: `${item.available ? Math.max(3, item.score) : 0}%`, 
                    backgroundColor: item.available ? getScoreColor(item.score) : 'transparent',
                    borderRadius: 'var(--radius-full)',
                    transition: 'width 0.8s ease-out'
                  }} />
                </div>

                <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: '0.25rem' }}>
                  {item.description}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Sensor Channels & Limitations */}
        <div className="card">
          <div className="card-header">
            <div>
              <div className="card-title">
                <Radio size={18} color="var(--accent-purple)" />
                <span>Sensor Modalities & System Limits</span>
              </div>
              <div className="card-subtitle">
                Ingested telemetry channels & research prototype scope
              </div>
            </div>
          </div>

          <div style={{ marginBottom: '1.25rem' }}>
            <div style={{ fontSize: '0.825rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
              Active Sensor Signals:
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
              {analysis.available_signals.map(sig => (
                <span key={sig} className="badge badge-low">
                  <CheckCircle size={12} /> {sig.toUpperCase()}
                </span>
              ))}
              {analysis.missing_signals.map(sig => (
                <span key={sig} className="badge badge-medium" style={{ opacity: 0.5 }}>
                  <XCircle size={12} /> {sig.toUpperCase()} (unmapped)
                </span>
              ))}
            </div>
          </div>

          <div style={{ 
            background: 'hsla(222, 47%, 9%, 0.8)', 
            border: '1px solid var(--border-subtle)', 
            borderRadius: 'var(--radius-md)', 
            padding: '1rem',
            marginBottom: '1rem' 
          }}>
            <div style={{ fontSize: '0.825rem', fontWeight: 600, color: 'var(--accent-cyan)', marginBottom: '0.4rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <FileText size={15} />
              <span>Publication Methodology Note:</span>
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
              Safety scoring utilizes a weighted rule-based threshold algorithm calibrated for two-wheeled motorized vehicles. Acceleration magnitude includes gravitational 1g offset. Weights dynamically re-normalize when optional channels (gyro, GPS, speed) are absent.
            </p>
          </div>

          {analysis.limitations?.length > 0 && (
            <div>
              <div style={{ fontSize: '0.825rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '0.4rem' }}>
                Algorithmic Caveats & Limitations:
              </div>
              <ul style={{ paddingLeft: '1.25rem', fontSize: '0.775rem', color: 'var(--text-muted)', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
                {analysis.limitations.map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
