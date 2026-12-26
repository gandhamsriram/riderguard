import React, { useState, useEffect, useCallback } from 'react';
import Header, { Sidebar } from './components/Header';
import UploadSection from './components/UploadSection';
import OverviewDashboard from './components/OverviewDashboard';
import EventTable from './components/EventTable';
import SensorStudio from './components/SensorStudio';
import GpsMap from './components/GpsMap';
import EmergencyModal from './components/EmergencyModal';
import HistoryView from './components/HistoryView';
import TripComparison from './components/TripComparison';
import LiveMonitor from './components/LiveMonitor';
import RiderIntelligence from './components/RiderIntelligence';
import SettingsModal from './components/SettingsModal';
import {
  checkHealth,
  getHistory,
  getAnalysis,
  loadPresetScenario,
  getSettings,
  getPredictiveOverview,
} from './api';
import {
  AlertTriangle,
  Activity,
  MapPin,
  Cpu,
} from 'lucide-react';

export default function App() {
  const [activeTab, setActiveTab] = useState('analysis');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [backendOnline, setBackendOnline] = useState(false);
  const [currentAnalysis, setCurrentAnalysis] = useState(null);
  const [historyList, setHistoryList] = useState([]);
  const [predictiveSummary, setPredictiveSummary] = useState(null);
  const [loadingInit, setLoadingInit] = useState(true);
  const [initError, setInitError] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [emergencyOpen, setEmergencyOpen] = useState(false);
  const [selectedEventForEmergency, setSelectedEventForEmergency] = useState(null);
  const [selectedEvent, setSelectedEvent] = useState(null);
  const [settings, setSettings] = useState(null);

  const refreshPlatformSummary = useCallback(async () => {
    try {
      const hist = await getHistory();
      setHistoryList(hist.analyses || []);
    } catch {
      // Keep existing list on transient error
    }
    try {
      const pred = await getPredictiveOverview();
      setPredictiveSummary(pred);
    } catch {
      // Predictive overview is optional on initial load
    }
  }, []);

  // Initialize app: ping health, fetch settings, load initial trip and platform metrics
  useEffect(() => {
    async function init() {
      setLoadingInit(true);
      setInitError('');
      try {
        const health = await checkHealth();
        if (health.status === 'ok') {
          setBackendOnline(true);
        }
      } catch {
        setBackendOnline(false);
        setInitError('Unable to reach the RiderGuard FastAPI backend on port 8000.');
      }

      try {
        const s = await getSettings();
        setSettings(s);
      } catch {
        // Optional settings fetch; UI falls back to defaults
      }

      try {
        const hist = await getHistory();
        const analyses = hist.analyses || [];
        setHistoryList(analyses);
        if (analyses.length > 0) {
          const first = await getAnalysis(analyses[0].id);
          setCurrentAnalysis(first);
        } else {
          // Fresh DB with no past analyses: auto-load preset mixed scenario
          const preset = await loadPresetScenario('mixed', 2.0);
          setCurrentAnalysis(preset);
          setHistoryList(prev => [preset, ...prev]);
        }
      } catch (e) {
        console.warn('Initial data load warning:', e);
      }

      try {
        const pred = await getPredictiveOverview();
        setPredictiveSummary(pred);
      } catch {
        // Optional predictive summary
      } finally {
        setLoadingInit(false);
      }
    }

    init();
  }, []);

  const handleAnalysisComplete = (newAnalysis) => {
    setCurrentAnalysis(newAnalysis);
    setSelectedEvent(null);
    setActiveTab('analysis');
    refreshPlatformSummary();
  };

  const handleTriggerEmergency = (event = null) => {
    setSelectedEventForEmergency(event);
    setEmergencyOpen(true);
  };

  const handleQuickLoadTrip = async (id) => {
    try {
      const loaded = await getAnalysis(id);
      setCurrentAnalysis(loaded);
      setSelectedEvent(null);
    } catch (e) {
      console.warn('Failed to load trip:', e);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        backendOnline={backendOnline}
        collapsed={sidebarCollapsed}
        setCollapsed={setSidebarCollapsed}
        mobileOpen={mobileMenuOpen}
        setMobileOpen={setMobileMenuOpen}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <div className={`workspace-column ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
        <Header
          activeTab={activeTab}
          backendOnline={backendOnline}
          currentAnalysis={currentAnalysis}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="main-content">
          {initError && !backendOnline && (
            <div className="alert alert-danger" style={{ marginBottom: '1.25rem' }}>
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: '2px' }} />
              <div>
                <strong>Backend Connection Issue:</strong> {initError} Start the FastAPI server and refresh the page.
              </div>
            </div>
          )}

          {/* TAB 1: TELEMETRY & SCORING */}
          {activeTab === 'analysis' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
              <UploadSection
                onAnalysisComplete={handleAnalysisComplete}
                isAnalyzing={isAnalyzing}
                setIsAnalyzing={setIsAnalyzing}
              />

              {loadingInit && !currentAnalysis ? (
                <div className="card">
                  <div className="empty-state">
                    <Activity size={30} color="var(--accent-cyan)" className="spin-animation" />
                    <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>Loading telemetry workspace...</div>
                    <div style={{ fontSize: '0.8rem' }}>Fetching stored analyses and platform safety metrics.</div>
                  </div>
                </div>
              ) : currentAnalysis ? (
                <>
                  <OverviewDashboard
                    analysis={currentAnalysis}
                    historyList={historyList}
                    predictiveSummary={predictiveSummary}
                    onOpenEmergency={() => handleTriggerEmergency()}
                    onSelectTrip={handleQuickLoadTrip}
                    onNavigate={setActiveTab}
                  />

                  <EventTable
                    events={currentAnalysis.events || []}
                    onTriggerEmergency={handleTriggerEmergency}
                    selectedEvent={selectedEvent}
                    onSelectEvent={setSelectedEvent}
                  />
                </>
              ) : (
                <div className="card">
                  <div className="empty-state">
                    <Activity size={36} style={{ opacity: 0.4 }} />
                    <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>No active analysis loaded</div>
                    <div style={{ fontSize: '0.82rem' }}>
                      Upload a CSV/XLSX telemetry file above or load a synthetic research preset to inspect safety metrics.
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: WAVEFORM STUDIO */}
          {activeTab === 'sensor-studio' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
              <div className="card" style={{ padding: '1rem 1.35rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.85rem' }}>
                  <div>
                    <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.12rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                      <Cpu size={19} color="var(--accent-cyan)" />
                      <span>Multi-Channel Sensor Waveform Studio</span>
                    </h2>
                    <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.15rem' }}>
                      Synchronized accelerometer, gyroscope, and speed curves for <strong>{currentAnalysis?.filename || 'Active Session'}</strong>.
                    </p>
                  </div>

                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setActiveTab('analysis')}
                  >
                    <Activity size={14} />
                    <span>Return to Scoring</span>
                  </button>
                </div>
              </div>

              <SensorStudio
                timeSeries={currentAnalysis?.time_series || []}
                events={currentAnalysis?.events || []}
                config={currentAnalysis?.config_snapshot || {}}
                selectedEvent={selectedEvent}
                onSelectEvent={setSelectedEvent}
              />
            </div>
          )}

          {/* TAB 3: GPS ROUTE MAP */}
          {activeTab === 'gps-map' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
              <div className="card" style={{ padding: '1rem 1.35rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.85rem' }}>
                  <div>
                    <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.12rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                      <MapPin size={19} color="var(--accent-purple)" />
                      <span>Geospatial GPS Route & Collision Mapping</span>
                    </h2>
                    <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginTop: '0.15rem' }}>
                      Spatial trajectory, origin/destination pins, and geo-located high-G force flags for <strong>{currentAnalysis?.filename || 'Active Session'}</strong>.
                    </p>
                  </div>

                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setActiveTab('analysis')}
                  >
                    <Activity size={14} />
                    <span>Return to Scoring</span>
                  </button>
                </div>
              </div>

              <GpsMap
                gpsPoints={currentAnalysis?.gps_points || []}
                events={currentAnalysis?.events || []}
                selectedEvent={selectedEvent}
                onSelectEvent={setSelectedEvent}
              />
            </div>
          )}

          {/* TAB 4: EMERGENCY CENTER */}
          {activeTab === 'emergency' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
              <div
                className="card"
                style={{
                  background: 'linear-gradient(135deg, rgba(239, 68, 68, 0.11), #0e1626)',
                  border: '1px solid rgba(239, 68, 68, 0.3)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1.15rem' }}>
                  <div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.25rem' }}>
                      <AlertTriangle size={20} color="var(--accent-rose)" />
                      <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.2rem', fontWeight: 700, color: '#ffffff' }}>
                        Emergency Response Simulation Center
                      </h2>
                    </div>
                    <p style={{ fontSize: '0.84rem', color: 'var(--text-secondary)', maxWidth: '660px' }}>
                      Simulate how connected helmet and bike telematics detect severe impact patterns, trigger a 10-second cancellation countdown, and prepare location packets. No real emergency dispatch is performed.
                    </p>
                  </div>

                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => handleTriggerEmergency()}
                    disabled={!currentAnalysis}
                    id="btn-launch-emergency-simulator"
                  >
                    <span>Launch Interactive Simulator</span>
                  </button>
                </div>
              </div>

              {currentAnalysis && (
                <EventTable
                  events={(currentAnalysis.events || []).filter(e => e.severity === 'critical' || e.severity === 'high')}
                  onTriggerEmergency={handleTriggerEmergency}
                />
              )}
            </div>
          )}

          {/* TAB 5: TRIP HISTORY */}
          {activeTab === 'history' && (
            <HistoryView
              onLoadAnalysis={(loaded) => {
                setCurrentAnalysis(loaded);
                setSelectedEvent(null);
                setActiveTab('analysis');
                refreshPlatformSummary();
              }}
              currentAnalysisId={currentAnalysis?.id}
            />
          )}

          {/* TAB 6: TRIP COMPARISON */}
          {activeTab === 'compare' && (
            <TripComparison />
          )}

          {/* TAB 7: LIVE MONITOR */}
          {activeTab === 'live' && (
            <LiveMonitor
              onTriggerEmergency={handleTriggerEmergency}
              onSessionSaved={refreshPlatformSummary}
            />
          )}

          {/* TAB 8: RIDER INTELLIGENCE */}
          {activeTab === 'intelligence' && (
            <RiderIntelligence currentAnalysisId={currentAnalysis?.id} />
          )}
        </main>

        <footer className="app-footer">
          <div className="app-footer-inner">
            <div>
              <strong style={{ color: 'var(--text-secondary)' }}>RIDERGUARD</strong> — Smart Two-Wheeler Rider Safety & Behavior Monitoring System
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
              <span>FastAPI + React 19 + SQLite</span>
              <span>•</span>
              <span style={{ color: 'var(--accent-cyan)' }}>Research Demonstration</span>
            </div>
          </div>
        </footer>
      </div>

      {/* Global Modals */}
      <EmergencyModal
        isOpen={emergencyOpen}
        onClose={() => setEmergencyOpen(false)}
        analysis={currentAnalysis}
        selectedEvent={selectedEventForEmergency}
        settings={settings}
      />

      <SettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSettingsUpdated={(newSettings) => setSettings(newSettings)}
      />
    </div>
  );
}
