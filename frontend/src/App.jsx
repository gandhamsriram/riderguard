import React, { useState, useEffect } from 'react';
import Header from './components/Header';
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
import { checkHealth, getHistory, getAnalysis, loadPresetScenario, getSettings } from './api';
import { 
  AlertTriangle, 
  Activity, 
  MapPin, 
  Cpu
} from 'lucide-react';

export default function App() {
  const [activeTab, setActiveTab] = useState('analysis');
  const [backendOnline, setBackendOnline] = useState(false);
  const [currentAnalysis, setCurrentAnalysis] = useState(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [emergencyOpen, setEmergencyOpen] = useState(false);
  const [selectedEventForEmergency, setSelectedEventForEmergency] = useState(null);
  const [selectedEvent, setSelectedEvent] = useState(null);
  const [settings, setSettings] = useState(null);

  // Initialize app: ping health, fetch settings, load initial trip
  useEffect(() => {
    async function init() {
      try {
        const health = await checkHealth();
        if (health.status === 'ok') {
          setBackendOnline(true);
        }
      } catch {
        setBackendOnline(false);
      }

      try {
        const s = await getSettings();
        setSettings(s);
      } catch {
        // Optional settings fetch; UI falls back to defaults
      }

      try {
        const hist = await getHistory();
        if (hist.analyses && hist.analyses.length > 0) {
          const first = await getAnalysis(hist.analyses[0].id);
          setCurrentAnalysis(first);
        } else {
          // If fresh database with no past analyses, auto-load preset mixed scenario
          const preset = await loadPresetScenario('mixed', 2.0);
          setCurrentAnalysis(preset);
        }
      } catch (e) {
        console.warn('Initial data load warning:', e);
      }
    }

    init();
  }, []);

  const handleAnalysisComplete = (newAnalysis) => {
    setCurrentAnalysis(newAnalysis);
    setSelectedEvent(null);
    setActiveTab('analysis');
  };

  const handleTriggerEmergency = (event = null) => {
    setSelectedEventForEmergency(event);
    setEmergencyOpen(true);
  };

  return (
    <div className="app-wrapper">
      {/* Top Navigation */}
      <Header 
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        backendOnline={backendOnline}
        currentAnalysis={currentAnalysis}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {/* Main Content Area */}
      <main className="main-content">
        {/* TAB 1: TELEMETRY & SCORING */}
        {activeTab === 'analysis' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '2rem' }}>
            {/* Upload & Ingestion Accordion/Section */}
            <UploadSection 
              onAnalysisComplete={handleAnalysisComplete}
              isAnalyzing={isAnalyzing}
              setIsAnalyzing={setIsAnalyzing}
            />

            {/* If Analysis exists, show the full Dashboard & Event Table */}
            {currentAnalysis && (
              <>
                <OverviewDashboard 
                  analysis={currentAnalysis}
                  onOpenEmergency={() => handleTriggerEmergency()}
                />

                <EventTable 
                  events={currentAnalysis.events || []}
                  onTriggerEmergency={handleTriggerEmergency}
                  selectedEvent={selectedEvent}
                  onSelectEvent={setSelectedEvent}
                />
              </>
            )}
          </div>
        )}

        {/* TAB 2: WAVEFORM STUDIO */}
        {activeTab === 'sensor-studio' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            <div className="card" style={{ padding: '1rem 1.5rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
                <div>
                  <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.2rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <Cpu size={20} color="var(--accent-cyan)" />
                    <span>Multi-Channel Sensor Waveform Studio</span>
                  </h3>
                  <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                    High-resolution synchronized accelerometer, gyroscope, and speed curves for <strong>{currentAnalysis?.filename || 'Active Session'}</strong>.
                  </p>
                </div>

                <button 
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
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            <div className="card" style={{ padding: '1rem 1.5rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
                <div>
                  <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.2rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <MapPin size={20} color="var(--accent-purple)" />
                    <span>Geospatial GPS Route & Collision Mapping</span>
                  </h3>
                  <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                    Spatial trajectory, origin/destination pins, and geo-located high-G force flags for <strong>{currentAnalysis?.filename || 'Active Session'}</strong>.
                  </p>
                </div>

                <button 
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
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            <div className="card" style={{ 
              background: 'linear-gradient(135deg, hsla(0, 84%, 60%, 0.15), hsla(222, 47%, 12%, 0.9))',
              border: '1px solid hsla(0, 84%, 60%, 0.35)' 
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1.25rem' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.25rem' }}>
                    <AlertTriangle size={22} color="var(--accent-rose)" />
                    <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.35rem', fontWeight: 800, color: '#ffffff' }}>
                      Emergency Response Simulation Center
                    </h3>
                  </div>
                  <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', maxWidth: '640px' }}>
                    Simulate how connected IoT helmets and on-bike telematics automatically detect severe accidents, start a 10-second false-alarm countdown, and dispatch location packets.
                  </p>
                </div>

                <button 
                  className="btn btn-danger"
                  onClick={() => handleTriggerEmergency()}
                  disabled={!currentAnalysis}
                  style={{ padding: '0.75rem 1.5rem', fontSize: '0.95rem' }}
                  id="btn-launch-emergency-simulator"
                >
                  <span>Launch Interactive Simulator</span>
                </button>
              </div>
            </div>

            {/* If crash events exist */}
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
          />
        )}

        {/* TAB 8: RIDER INTELLIGENCE */}
        {activeTab === 'intelligence' && (
          <RiderIntelligence currentAnalysisId={currentAnalysis?.id} />
        )}
      </main>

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

      {/* Footer */}
      <footer style={{ 
        borderTop: '1px solid var(--border-subtle)', 
        padding: '1.75rem 2rem', 
        background: 'hsla(224, 71%, 5%, 0.9)',
        marginTop: 'auto'
      }}>
        <div style={{ 
          maxWidth: '1600px', 
          margin: '0 auto', 
          display: 'flex', 
          alignItems: 'center', 
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '1rem',
          fontSize: '0.8rem',
          color: 'var(--text-muted)'
        }}>
          <div>
            <strong style={{ color: 'var(--text-secondary)' }}>RIDERGUARD v0.1.0</strong> — Smart Rider Safety & Behavior Monitoring Research System
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '1.5rem' }}>
            <span>Publication-grade reproducible analytical pipeline</span>
            <span>•</span>
            <span>FastAPI + Vite React</span>
            <span>•</span>
            <span style={{ color: 'var(--accent-cyan)' }}>Research Demonstration</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
