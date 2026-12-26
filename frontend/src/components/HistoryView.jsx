import React, { useState, useEffect } from 'react';
import { 
  Clock, 
  Trash2, 
  FileDown, 
  ArrowUpRight, 
  RefreshCw, 
  Flame
} from 'lucide-react';
import { getHistory, deleteAnalysis, getAnalysis, getReportDownloadUrl } from '../api';

export default function HistoryView({ onLoadAnalysis, currentAnalysisId }) {
  const [historyList, setHistoryList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const [deletingId, setDeletingId] = useState(null);

  const fetchHistory = async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await getHistory();
      setHistoryList(res.analyses || []);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to load analysis history');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHistory();
  }, []);

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    if (!window.confirm('Delete this analysis record from database?')) return;
    setDeletingId(id);
    try {
      await deleteAnalysis(id);
      setHistoryList(prev => prev.filter(item => item.id !== id));
    } catch (err) {
      alert(err.message || 'Failed to delete record');
    } finally {
      setDeletingId(null);
    }
  };

  const handleSelect = async (id) => {
    setLoading(true);
    try {
      const fullAnalysis = await getAnalysis(id);
      onLoadAnalysis(fullAnalysis);
    } catch (err) {
      alert(err.message || 'Failed to load analysis');
    } finally {
      setLoading(false);
    }
  };

  const getScoreColor = (score) => {
    if (score == null) return 'var(--text-muted)';
    if (score >= 80) return 'var(--status-safe)';
    if (score >= 60) return 'var(--accent-cyan)';
    if (score >= 40) return 'var(--status-elevated)';
    return 'var(--status-critical)';
  };

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title">
            <Clock size={18} color="var(--accent-cyan)" />
            <span>Analysis Archive & Historical Benchmarks</span>
          </div>
          <div className="card-subtitle">
            Reproducible records stored in local research database
          </div>
        </div>

        <button 
          className="btn btn-secondary btn-sm"
          onClick={fetchHistory}
          disabled={loading}
          id="btn-refresh-history"
        >
          <RefreshCw size={14} className={loading ? 'spin-animation' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      {errorMsg && (
        <div className="alert alert-danger" style={{ marginBottom: '1rem' }}>
          {errorMsg}
        </div>
      )}

      {loading && historyList.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '3rem 1rem', color: 'var(--text-muted)' }}>
          <RefreshCw size={32} className="spin-animation" style={{ margin: '0 auto 1rem', opacity: 0.5 }} />
          <div>Retrieving archived sessions...</div>
        </div>
      ) : historyList.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '3.5rem 1rem', color: 'var(--text-muted)' }}>
          <Clock size={48} style={{ margin: '0 auto 1rem', opacity: 0.3 }} />
          <h4 style={{ fontFamily: 'var(--font-display)', color: 'var(--text-main)', marginBottom: '0.4rem' }}>
            No Analysis Records Found
          </h4>
          <p style={{ fontSize: '0.85rem' }}>
            Run an analysis from an Excel file or load a preset demonstration trip to save records here.
          </p>
        </div>
      ) : (
        <div className="table-wrapper">
          <table className="data-table">
            <thead>
              <tr>
                <th>Dataset & Timestamp</th>
                <th>Safety Score</th>
                <th>Classification</th>
                <th>Harsh Maneuvers</th>
                <th>Accident Flag</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {historyList.map((item) => {
                const isActive = item.id === currentAnalysisId;
                const score = item.safety_score != null ? Math.round(item.safety_score) : null;
                const scoreColor = getScoreColor(score);
                const hasCrash = item.crash_event_count > 0;

                return (
                  <tr 
                    key={item.id} 
                    style={{ 
                      cursor: 'pointer',
                      background: isActive ? 'hsla(186, 100%, 50%, 0.08)' : 'transparent' 
                    }}
                    onClick={() => handleSelect(item.id)}
                  >
                    <td>
                      <div style={{ fontWeight: 600, color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                        <span>{item.filename}</span>
                        {isActive && (
                          <span className="badge badge-low" style={{ fontSize: '0.7rem' }}>
                            ACTIVE
                          </span>
                        )}
                        {item.is_synthetic && (
                          <span className="badge badge-medium" style={{ fontSize: '0.7rem', opacity: 0.75 }}>
                            SYNTHETIC
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                        {new Date(item.created_at).toLocaleString()}
                      </div>
                    </td>

                    <td>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '1.25rem', fontWeight: 800, color: scoreColor }}>
                        {score != null ? score : '—'}
                      </div>
                    </td>

                    <td>
                      <span className="badge" style={{ 
                        background: scoreColor ? `${scoreColor}22` : 'transparent',
                        color: scoreColor,
                        border: `1px solid ${scoreColor}44`,
                        textTransform: 'uppercase'
                      }}>
                        {item.risk_classification ? item.risk_classification.replace(/_/g, ' ') : 'PENDING'}
                      </span>
                      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: '0.2rem', fontFamily: 'var(--font-mono)' }}>
                        {item.analysis_method || 'rule_based'}
                      </div>
                    </td>

                    <td style={{ fontFamily: 'var(--font-mono)' }}>
                      {item.event_count} events
                    </td>

                    <td>
                      {hasCrash ? (
                        <span className="badge badge-critical" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
                          <Flame size={12} /> {item.crash_event_count} IMPACT
                        </span>
                      ) : (
                        <span className="badge badge-low" style={{ opacity: 0.75 }}>
                          CLEAR
                        </span>
                      )}
                    </td>

                    <td style={{ textAlign: 'right' }} onClick={(e) => e.stopPropagation()}>
                      <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}>
                        <button 
                          className="btn btn-secondary btn-sm"
                          onClick={() => handleSelect(item.id)}
                          title="Open analysis session"
                        >
                          <ArrowUpRight size={14} />
                          <span>Open</span>
                        </button>

                        <a 
                          href={getReportDownloadUrl(item.id)}
                          target="_blank"
                          rel="noreferrer"
                          className="btn btn-ghost btn-sm"
                          title="Download PDF Report"
                        >
                          <FileDown size={14} />
                        </a>

                        <button 
                          className="btn btn-ghost btn-sm"
                          onClick={(e) => handleDelete(item.id, e)}
                          disabled={deletingId === item.id}
                          title="Delete from database"
                          style={{ color: 'var(--accent-rose)' }}
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
