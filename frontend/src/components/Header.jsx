import React from 'react';
import { 
  ShieldCheck, 
  Activity, 
  MapPin, 
  AlertTriangle, 
  Clock, 
  Settings, 
  FileDown, 
  Cpu, 
  GitCompare,
  Radio,
  BrainCircuit
} from 'lucide-react';
import { getReportDownloadUrl } from '../api';

export default function Header({ 
  activeTab, 
  setActiveTab, 
  backendOnline, 
  currentAnalysis, 
  onOpenSettings
}) {
  return (
    <header className="top-nav">
      <div className="brand-section">
        <div className="brand-icon-wrapper">
          <ShieldCheck size={24} color="#ffffff" />
        </div>
        <div>
          <div className="brand-title">
            RIDERGUARD
            <span className="badge-research">Research Prototype</span>
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <span>Smart Rider Safety & Telemetry Analytics</span>
            <span>•</span>
            <span style={{ 
              display: 'inline-flex', 
              alignItems: 'center', 
              gap: '0.3rem', 
              color: backendOnline ? 'var(--status-safe)' : 'var(--status-critical)' 
            }}>
              <span style={{ 
                width: '6px', 
                height: '6px', 
                borderRadius: '50%', 
                backgroundColor: backendOnline ? 'var(--status-safe)' : 'var(--status-critical)',
                boxShadow: backendOnline ? '0 0 6px var(--status-safe)' : '0 0 6px var(--status-critical)'
              }} />
              {backendOnline ? 'API Connected (v0.1)' : 'Connecting to API...'}
            </span>
          </div>
        </div>
      </div>

      <nav className="nav-tabs" aria-label="Main Navigation">
        <button 
          className={`nav-tab-btn ${activeTab === 'analysis' ? 'active' : ''}`}
          onClick={() => setActiveTab('analysis')}
          id="tab-btn-analysis"
        >
          <Activity size={16} />
          <span>Telemetry & Scoring</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'intelligence' ? 'active' : ''}`}
          onClick={() => setActiveTab('intelligence')}
          id="tab-btn-intelligence"
        >
          <BrainCircuit size={16} />
          <span>Rider Intelligence</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'live' ? 'active' : ''}`}
          onClick={() => setActiveTab('live')}
          id="tab-btn-live"
        >
          <Radio size={16} />
          <span>Live Monitor</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'sensor-studio' ? 'active' : ''}`}
          onClick={() => setActiveTab('sensor-studio')}
          id="tab-btn-sensor"
        >
          <Cpu size={16} />
          <span>Waveform Studio</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'gps-map' ? 'active' : ''}`}
          onClick={() => setActiveTab('gps-map')}
          id="tab-btn-map"
        >
          <MapPin size={16} />
          <span>GPS Route</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'emergency' ? 'active' : ''}`}
          onClick={() => setActiveTab('emergency')}
          id="tab-btn-emergency"
        >
          <AlertTriangle size={16} />
          <span>Emergency Center</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'history' ? 'active' : ''}`}
          onClick={() => setActiveTab('history')}
          id="tab-btn-history"
        >
          <Clock size={16} />
          <span>Trip History</span>
        </button>

        <button 
          className={`nav-tab-btn ${activeTab === 'compare' ? 'active' : ''}`}
          onClick={() => setActiveTab('compare')}
          id="tab-btn-compare"
        >
          <GitCompare size={16} />
          <span>Compare</span>
        </button>
      </nav>

      <div className="top-actions">
        {currentAnalysis && (
          <a 
            href={getReportDownloadUrl(currentAnalysis.id)} 
            target="_blank" 
            rel="noreferrer" 
            className="btn btn-secondary btn-sm"
            title="Download Publication Quality PDF Report"
            id="btn-export-pdf"
          >
            <FileDown size={15} />
            <span>Export PDF</span>
          </a>
        )}

        <button 
          className="btn btn-ghost btn-sm" 
          onClick={onOpenSettings}
          title="Configure Algorithm Parameters & Weights"
          id="btn-open-settings"
        >
          <Settings size={18} />
        </button>
      </div>
    </header>
  );
}
