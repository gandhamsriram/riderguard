import React, { useState } from 'react';
import { 
  AlertTriangle, 
  Flame, 
  ArrowDownCircle, 
  RotateCw, 
  Zap, 
  ChevronDown, 
  ChevronUp, 
  Search, 
  Download 
} from 'lucide-react';

export default function EventTable({ events = [], onTriggerEmergency, selectedEvent = null, onSelectEvent = null }) {
  const [searchTerm, setSearchTerm] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [expandedId, setExpandedId] = useState(null);

  const getCategoryIcon = (category) => {
    switch (category) {
      case 'sudden_braking':
        return <ArrowDownCircle size={15} color="var(--accent-amber)" />;
      case 'high_acceleration':
        return <Zap size={15} color="var(--accent-cyan)" />;
      case 'abrupt_rotation':
        return <RotateCw size={15} color="var(--accent-purple)" />;
      case 'suspected_impact':
      case 'possible_crash':
        return <Flame size={15} color="var(--accent-rose)" />;
      default:
        return <AlertTriangle size={15} color="var(--text-secondary)" />;
    }
  };

  const getSeverityBadge = (severity) => {
    switch (severity) {
      case 'low': return <span className="badge badge-low">LOW</span>;
      case 'medium': return <span className="badge badge-medium">MEDIUM</span>;
      case 'high': return <span className="badge badge-high">HIGH</span>;
      case 'critical': return <span className="badge badge-critical">CRITICAL</span>;
      default: return <span className="badge">{severity}</span>;
    }
  };

  const filteredEvents = events.filter(e => {
    if (categoryFilter !== 'ALL' && e.category !== categoryFilter) return false;
    if (severityFilter !== 'ALL' && e.severity !== severityFilter) return false;
    if (searchTerm) {
      const term = searchTerm.toLowerCase();
      const desc = (e.description || '').toLowerCase();
      const cat = (e.category || '').toLowerCase();
      return desc.includes(term) || cat.includes(term);
    }
    return true;
  });

  const handleExportCSV = () => {
    if (!events.length) return;
    const headers = ['id', 'timestamp', 'row_index', 'category', 'severity', 'magnitude', 'description', 'detection_method'];
    const rows = filteredEvents.map(e => [
      e.id,
      e.timestamp || '',
      e.row_index,
      e.category,
      e.severity,
      e.magnitude ?? '',
      `"${(e.description || '').replace(/"/g, '""')}"`,
      e.detection_method || ''
    ]);
    const csvContent = [headers.join(','), ...rows.map(r => r.join(','))].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `riderguard_events_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title">
            <AlertTriangle size={18} color="var(--accent-amber)" />
            <span>Telemetry Anomalies & Detected Incidents</span>
          </div>
          <div className="card-subtitle">
            {events.length} total event signatures identified across the trip
          </div>
        </div>

        <button 
          className="btn btn-secondary btn-sm"
          onClick={handleExportCSV}
          disabled={!filteredEvents.length}
          id="btn-export-events-csv"
        >
          <Download size={14} />
          <span>Export CSV</span>
        </button>
      </div>

      {/* Filter and Search Bar */}
      <div style={{ display: 'flex', gap: '0.85rem', flexWrap: 'wrap', marginBottom: '1.25rem' }}>
        <div style={{ flex: 1, minWidth: '220px', position: 'relative' }}>
          <input 
            type="text"
            className="form-control"
            placeholder="Search anomalies by description or keyword..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            style={{ paddingLeft: '2.25rem' }}
          />
          <Search size={16} color="var(--text-muted)" style={{ position: 'absolute', left: '0.75rem', top: '50%', transform: 'translateY(-50%)' }} />
        </div>

        <select 
          className="form-select"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          style={{ width: 'auto', minWidth: '160px' }}
        >
          <option value="ALL">All Categories</option>
          <option value="sudden_braking">Sudden Braking</option>
          <option value="high_acceleration">High Acceleration</option>
          <option value="abrupt_rotation">Abrupt Rotation</option>
          <option value="suspected_impact">Suspected Impact</option>
          <option value="possible_crash">Possible Crash</option>
          <option value="speed_anomaly">Speed Drop / Anomaly</option>
          <option value="instability">Dynamic Instability</option>
        </select>

        <select 
          className="form-select"
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          style={{ width: 'auto', minWidth: '130px' }}
        >
          <option value="ALL">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
      </div>

      {/* Table */}
      {filteredEvents.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '3rem 1rem', color: 'var(--text-muted)' }}>
          <p style={{ fontSize: '0.95rem', marginBottom: '0.35rem' }}>No telemetry events match your criteria.</p>
          <p style={{ fontSize: '0.8rem' }}>Smooth riding patterns or filter combination yields zero anomalies.</p>
        </div>
      ) : (
        <div className="table-wrapper">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: '90px' }}>Severity</th>
                <th>Category</th>
                <th>Magnitude</th>
                <th>Timestamp / Row</th>
                <th>Description</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredEvents.map((evt) => {
                const isExpanded = expandedId === evt.id;
                const isSelected = selectedEvent?.id === evt.id;
                const isSevere = evt.severity === 'high' || evt.severity === 'critical';
                return (
                  <React.Fragment key={evt.id}>
                    <tr
                      onClick={() => onSelectEvent && onSelectEvent(evt)}
                      style={{
                        cursor: onSelectEvent ? 'pointer' : 'default',
                        background: isSelected ? 'hsla(186, 100%, 50%, 0.12)' : undefined,
                        outline: isSelected ? '1px solid hsla(186, 100%, 50%, 0.45)' : undefined,
                      }}
                    >
                      <td>{getSeverityBadge(evt.severity)}</td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', fontWeight: 600, color: 'var(--text-main)' }}>
                          {getCategoryIcon(evt.category)}
                          <span>{evt.category.replace(/_/g, ' ')}</span>
                        </div>
                        <div style={{ fontSize: '0.725rem', color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
                          {evt.detection_method}
                        </div>
                        {evt.supporting_data?.ml_explain && (
                          <div style={{ marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.35rem', flexWrap: 'wrap' }}>
                            <span className="badge badge-medium" style={{ fontSize: '0.65rem', padding: '0.1rem 0.4rem' }}>
                              ML: {evt.supporting_data.ml_explain.predicted_label}
                              {evt.supporting_data.ml_explain.ml_confidence != null
                                ? ` (${Math.round(evt.supporting_data.ml_explain.ml_confidence * 100)}%)`
                                : ''}
                            </span>
                            {evt.supporting_data.ml_explain.is_anomaly && (
                              <span className="badge badge-high" style={{ fontSize: '0.65rem', padding: '0.1rem 0.4rem' }}>ANOMALY</span>
                            )}
                          </div>
                        )}
                      </td>
                      <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 600, color: 'var(--accent-cyan)' }}>
                        {evt.magnitude != null ? evt.magnitude : '—'}
                      </td>
                      <td>
                        <div style={{ fontSize: '0.825rem', color: 'var(--text-main)', fontFamily: 'var(--font-mono)' }}>
                          {evt.timestamp ? new Date(evt.timestamp).toLocaleTimeString() : `Row #${evt.row_index}`}
                        </div>
                        {evt.timestamp && (
                          <div style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>
                            Sample #{evt.row_index}
                          </div>
                        )}
                      </td>
                      <td style={{ fontSize: '0.825rem', color: 'var(--text-secondary)', maxWidth: '350px' }}>
                        {evt.description}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}>
                          {isSevere && onTriggerEmergency && (
                            <button 
                              className="btn btn-danger btn-sm"
                              onClick={() => onTriggerEmergency(evt)}
                              title="Simulate emergency alert for this incident"
                              style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem' }}
                            >
                              Dispatch
                            </button>
                          )}
                          <button 
                            className="btn btn-ghost btn-sm"
                            onClick={() => setExpandedId(isExpanded ? null : evt.id)}
                            title="Inspect sensor telemetry values"
                            style={{ padding: '0.25rem 0.45rem' }}
                          >
                            {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                          </button>
                        </div>
                      </td>
                    </tr>
                    {isExpanded && (
                      <tr style={{ background: 'hsla(222, 47%, 9%, 0.9)' }}>
                        <td colSpan={6} style={{ padding: '1rem 1.25rem' }}>
                          {evt.supporting_data?.ml_explain && (
                            <div style={{
                              marginBottom: '0.85rem',
                              padding: '0.75rem 1rem',
                              borderRadius: 'var(--radius-sm)',
                              border: '1px solid hsla(186, 100%, 50%, 0.3)',
                              background: 'hsla(186, 100%, 50%, 0.06)',
                            }}>
                              <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--accent-cyan)', marginBottom: '0.35rem' }}>
                                Explainable AI Breakdown — {evt.supporting_data.ml_explain.predicted_label}
                              </div>
                              <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
                                {evt.supporting_data.ml_explain.explanation}
                              </div>
                              {evt.supporting_data.ml_explain.top_features?.length > 0 && (
                                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                                  {evt.supporting_data.ml_explain.top_features.map((f, idx) => (
                                    <span key={idx} className="badge badge-low" style={{ fontSize: '0.68rem', fontFamily: 'var(--font-mono)' }}>
                                      {f.label}: {f.observed_value} (imp {(f.importance * 100).toFixed(1)}%)
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          )}
                          <div style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--accent-cyan)', marginBottom: '0.4rem' }}>
                            Supporting Sensor Telemetry & Threshold Parameters:
                          </div>
                          <pre style={{ 
                            fontFamily: 'var(--font-mono)', 
                            fontSize: '0.75rem', 
                            background: 'var(--bg-deep)', 
                            padding: '0.75rem 1rem', 
                            borderRadius: 'var(--radius-sm)',
                            border: '1px solid var(--border-subtle)',
                            overflowX: 'auto',
                            color: 'var(--text-secondary)'
                          }}>
                            {JSON.stringify(evt.supporting_data || {}, null, 2)}
                          </pre>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
