import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  AlertTriangle,
  ShieldAlert,
  PhoneCall,
  CheckCircle2,
  X,
  Send,
  User,
  FileText,
  RotateCcw,
  Radio,
  Volume2,
  VolumeX
} from 'lucide-react';
import { simulateEmergency } from '../api';

const DEFAULT_NOTES = 'Severe impact telemetry signature detected during research prototype road test.';

export default function EmergencyModal({
  isOpen,
  onClose,
  analysis,
  selectedEvent = null,
  settings = {}
}) {
  const [countdown, setCountdown] = useState(10);
  const [timerActive, setTimerActive] = useState(false);
  const [contactName, setContactName] = useState('');
  const [contactPhone, setContactPhone] = useState('');
  const [notes, setNotes] = useState(DEFAULT_NOTES);
  const [dispatchResult, setDispatchResult] = useState(null);
  const [isSending, setIsSending] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [soundEnabled, setSoundEnabled] = useState(true);

  const audioCtxRef = useRef(null);
  const dispatchedRef = useRef(false);

  const playAlertBeep = useCallback((urgent = false) => {
    if (!soundEnabled) return;
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      if (!audioCtxRef.current) {
        audioCtxRef.current = new AudioCtx();
      }
      const ctx = audioCtxRef.current;
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = urgent ? 'sawtooth' : 'sine';
      osc.frequency.setValueAtTime(urgent ? 880 : 660, ctx.currentTime);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + (urgent ? 0.28 : 0.16));
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + (urgent ? 0.28 : 0.16));
    } catch {
      // Silently ignore browsers that block audio playback
    }
  }, [soundEnabled]);

  const eventToUse = selectedEvent ||
    (analysis?.crash_events && analysis.crash_events[0]) ||
    (analysis?.events && analysis.events.find(e => e.severity === 'critical' || e.severity === 'high'));

  // Reset modal state every time it opens
  useEffect(() => {
    if (isOpen) {
      setCountdown(10);
      setTimerActive(true);
      setDispatchResult(null);
      setErrorMsg('');
      setIsSending(false);
      setNotes(DEFAULT_NOTES);
      setContactName(settings?.emergency_contact_name || '');
      setContactPhone(settings?.emergency_contact_phone || '');
      dispatchedRef.current = false;
    } else {
      setTimerActive(false);
    }
  }, [isOpen, analysis?.id, selectedEvent?.id]);

  // Synchronize contact defaults whenever settings change while modal is open & untouched
  useEffect(() => {
    if (isOpen && !dispatchResult) {
      setContactName(prev => prev || settings?.emergency_contact_name || '');
      setContactPhone(prev => prev || settings?.emergency_contact_phone || '');
    }
  }, [isOpen, settings?.emergency_contact_name, settings?.emergency_contact_phone, dispatchResult]);

  const handleTriggerDispatch = useCallback(async () => {
    if (!analysis || dispatchedRef.current) return;
    dispatchedRef.current = true;
    setIsSending(true);
    setErrorMsg('');
    try {
      const res = await simulateEmergency(
        analysis.id,
        eventToUse?.id || null,
        contactName.trim() || null,
        contactPhone.trim() || null,
        notes
      );
      setDispatchResult(res);
      setTimerActive(false);
    } catch (err) {
      dispatchedRef.current = false;
      setErrorMsg(err.message || 'Simulation dispatch failed');
    } finally {
      setIsSending(false);
    }
  }, [analysis, eventToUse?.id, contactName, contactPhone, notes]);

  // 10-second cancellation countdown with optional audio cue
  useEffect(() => {
    if (!isOpen || !timerActive || dispatchResult) return;

    if (countdown <= 0) {
      setTimerActive(false);
      handleTriggerDispatch();
      return;
    }

    const interval = setInterval(() => {
      setCountdown(prev => {
        const next = prev - 1;
        if (next > 0) {
          playAlertBeep(next <= 3);
        } else {
          playAlertBeep(true);
        }
        return next;
      });
    }, 1000);

    return () => clearInterval(interval);
  }, [isOpen, timerActive, countdown, dispatchResult, handleTriggerDispatch, playAlertBeep]);

  // Clean up audio context on unmount
  useEffect(() => {
    return () => {
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        audioCtxRef.current.close().catch(() => {});
      }
    };
  }, []);

  if (!isOpen || !analysis) return null;

  const handleCancelCountdown = () => {
    setTimerActive(false);
    setCountdown(0);
  };

  const handleReset = () => {
    dispatchedRef.current = false;
    setDispatchResult(null);
    setErrorMsg('');
    setCountdown(10);
    setTimerActive(true);
  };

  const formatGps = (lat, lon) => {
    if (lat != null && lon != null && !isNaN(lat) && !isNaN(lon)) {
      return `${Number(lat).toFixed(6)}, ${Number(lon).toFixed(6)}`;
    }
    return 'Unavailable (no GPS fix for this event)';
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-box" role="dialog" aria-modal="true" aria-label="Emergency Alert Simulation" style={{ maxWidth: '680px' }} onClick={(e) => e.stopPropagation()}>
        {/* Modal Header */}
        <div className="modal-header" style={{ background: 'hsla(0, 84%, 60%, 0.12)', borderBottom: '1px solid hsla(0, 84%, 60%, 0.3)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <div style={{
              width: '32px',
              height: '32px',
              borderRadius: '50%',
              background: 'hsla(0, 84%, 60%, 0.25)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--accent-rose)'
            }}>
              <ShieldAlert size={18} />
            </div>
            <div>
              <div className="modal-title" style={{ fontSize: '1.1rem', color: '#ffffff' }}>
                Emergency Response Workflow Simulation
              </div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                Automated Fall & Collision Protocol Test
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
            <button
              className="btn btn-ghost btn-sm"
              onClick={() => setSoundEnabled(prev => !prev)}
              title={soundEnabled ? 'Mute alert tone' : 'Enable alert tone'}
              style={{ padding: '0.25rem 0.45rem' }}
              id="btn-toggle-emergency-audio"
            >
              {soundEnabled ? <Volume2 size={16} /> : <VolumeX size={16} />}
            </button>
            <button className="btn btn-ghost btn-sm" onClick={onClose} style={{ padding: '0.25rem' }}>
              <X size={18} />
            </button>
          </div>
        </div>

        <div className="modal-body">
          {/* Research Disclaimer Alert */}
          <div className="alert alert-warning" style={{ fontSize: '0.8rem', padding: '0.75rem 1rem', marginBottom: '1.25rem' }}>
            <AlertTriangle size={18} style={{ flexShrink: 0 }} />
            <div>
              <strong>SIMULATION ONLY:</strong> This module simulates how an IoT edge device would dispatch emergency coordinates following an accident. <em>No real-world emergency services or cellular transmitters are contacted.</em>
            </div>
          </div>

          {!dispatchResult ? (
            <div>
              {/* Automated countdown banner */}
              {timerActive && countdown > 0 && (
                <div style={{
                  background: 'linear-gradient(135deg, hsla(0, 84%, 60%, 0.2), hsla(38, 92%, 50%, 0.15))',
                  border: '1px solid hsla(0, 84%, 60%, 0.4)',
                  borderRadius: 'var(--radius-md)',
                  padding: '1rem',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: '1.25rem'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <div style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '1.75rem',
                      fontWeight: 800,
                      color: 'var(--accent-rose)',
                      lineHeight: 1
                    }}>
                      {countdown}s
                    </div>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: '0.9rem', color: '#ffffff' }}>
                        False-Alarm Cancellation Window
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                        Simulated auto-dispatch triggers when countdown reaches zero.
                      </div>
                    </div>
                  </div>

                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={handleCancelCountdown}
                    id="btn-cancel-countdown"
                  >
                    Cancel False Alarm
                  </button>
                </div>
              )}

              {/* Incident Telemetry Summary */}
              <div style={{
                background: 'var(--bg-glass)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-md)',
                padding: '1rem',
                marginBottom: '1.25rem'
              }}>
                <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-secondary)', textTransform: 'uppercase', marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                  <Radio size={14} color="var(--accent-cyan)" />
                  <span>Detected Incident Telemetry Evidence</span>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: '0.75rem', fontSize: '0.825rem' }}>
                  <div>
                    <span style={{ color: 'var(--text-muted)' }}>Maneuver:</span>
                    <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>
                      {eventToUse ? eventToUse.category.replace(/_/g, ' ').toUpperCase() : 'IMPACT ANOMALY'}
                    </div>
                  </div>

                  <div>
                    <span style={{ color: 'var(--text-muted)' }}>Peak Force:</span>
                    <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: 'var(--accent-rose)' }}>
                      {eventToUse?.magnitude != null ? `${eventToUse.magnitude} g` : 'N/A'}
                    </div>
                  </div>

                  <div>
                    <span style={{ color: 'var(--text-muted)' }}>Severity Level:</span>
                    <div style={{ fontWeight: 700, color: 'var(--accent-rose)' }}>
                      {eventToUse?.severity ? eventToUse.severity.toUpperCase() : 'UNKNOWN'}
                    </div>
                  </div>

                  <div>
                    <span style={{ color: 'var(--text-muted)' }}>Sample / Row:</span>
                    <div style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-main)' }}>
                      #{eventToUse?.row_index ?? '—'}
                    </div>
                  </div>
                </div>

                {eventToUse?.description && (
                  <div style={{ marginTop: '0.6rem', fontSize: '0.8rem', color: 'var(--text-secondary)', fontStyle: 'italic' }}>
                    "{eventToUse.description}"
                  </div>
                )}

                {analysis?.ml_analysis?.hybrid_assessment && (
                  <div style={{
                    marginTop: '0.75rem',
                    paddingTop: '0.65rem',
                    borderTop: '1px solid var(--border-subtle)',
                    fontSize: '0.775rem',
                    color: 'var(--text-secondary)',
                  }}>
                    <div style={{ fontWeight: 700, color: 'var(--accent-cyan)', marginBottom: '0.25rem' }}>
                      Hybrid Assessment: {analysis.ml_analysis.hybrid_assessment.assessment_label}
                      {analysis.ml_analysis.hybrid_assessment.post_impact_inactivity ? ' • Post-Impact Stillness Verified' : ''}
                    </div>
                    <ul style={{ paddingLeft: '1.1rem', margin: 0, display: 'flex', flexDirection: 'column', gap: '0.15rem' }}>
                      {(analysis.ml_analysis.hybrid_assessment.reasons || []).slice(0, 3).map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              {/* Dispatch Payload Fields */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1rem' }}>
                <div className="form-group">
                  <label className="form-label">
                    <User size={13} style={{ display: 'inline', marginRight: '4px' }} />
                    Emergency Contact Name
                  </label>
                  <input
                    type="text"
                    className="form-control"
                    placeholder="Configure in Settings or enter name"
                    value={contactName}
                    onChange={(e) => setContactName(e.target.value)}
                  />
                </div>

                <div className="form-group">
                  <label className="form-label">
                    <PhoneCall size={13} style={{ display: 'inline', marginRight: '4px' }} />
                    Emergency Contact Phone / SMS
                  </label>
                  <input
                    type="text"
                    className="form-control"
                    placeholder="Configure in Settings or enter phone"
                    value={contactPhone}
                    onChange={(e) => setContactPhone(e.target.value)}
                  />
                </div>
              </div>

              <div className="form-group">
                <label className="form-label">
                  <FileText size={13} style={{ display: 'inline', marginRight: '4px' }} />
                  Telemetry Dispatch Notes
                </label>
                <textarea
                  className="form-control"
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </div>

              {errorMsg && (
                <div className="alert alert-danger" style={{ fontSize: '0.825rem' }}>
                  {errorMsg}
                </div>
              )}
            </div>
          ) : (
            /* Dispatch Receipt */
            <div style={{ textAlign: 'center', padding: '1rem 0' }}>
              <div style={{
                width: '64px',
                height: '64px',
                margin: '0 auto 1rem',
                borderRadius: '50%',
                background: 'hsla(158, 64%, 48%, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--accent-emerald)',
                boxShadow: '0 0 20px hsla(158, 64%, 48%, 0.3)'
              }}>
                <CheckCircle2 size={36} />
              </div>

              <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.35rem', fontWeight: 700, color: '#ffffff', marginBottom: '0.4rem' }}>
                Simulated Emergency Alert Generated
              </h3>
              <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', maxWidth: '480px', margin: '0 auto 1.5rem' }}>
                Simulated dispatch packet successfully formatted and logged to prototype database.
              </p>

              <div style={{
                background: 'var(--bg-deep)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-md)',
                padding: '1.25rem',
                textAlign: 'left',
                fontSize: '0.825rem',
                fontFamily: 'var(--font-mono)',
                color: 'var(--text-secondary)',
                marginBottom: '1.5rem'
              }}>
                <div style={{ color: 'var(--accent-cyan)', fontWeight: 700, marginBottom: '0.5rem' }}>
                  [SIMULATED DISPATCH PACKET]
                </div>
                <div>Alert ID: {dispatchResult.id}</div>
                <div>Timestamp: {new Date(dispatchResult.created_at).toISOString()}</div>
                <div>Contact Target: {dispatchResult.contact_name} ({dispatchResult.contact_phone})</div>
                <div>Status: {dispatchResult.status.toUpperCase()}</div>
                <div>GPS Fix: {formatGps(dispatchResult.gps_lat, dispatchResult.gps_lon)}</div>
                <div style={{ marginTop: '0.5rem', color: 'var(--text-muted)' }}>
                  Payload: "RiderGuard Crash Alert! High-G impact ({eventToUse?.magnitude ?? 'N/A'}g) detected. GPS: {formatGps(dispatchResult.gps_lat, dispatchResult.gps_lon)}"
                </div>
              </div>

              <button
                className="btn btn-secondary btn-sm"
                onClick={handleReset}
              >
                <RotateCcw size={14} />
                <span>Simulate Another Alert</span>
              </button>
            </div>
          )}
        </div>

        <div className="modal-footer">
          {!dispatchResult ? (
            <>
              <button className="btn btn-ghost" onClick={onClose}>
                Dismiss
              </button>
              <button
                className="btn btn-danger"
                onClick={handleTriggerDispatch}
                disabled={isSending}
                id="btn-confirm-emergency-dispatch"
              >
                <Send size={15} />
                <span>{isSending ? 'Simulating Dispatch...' : 'Trigger Simulation Dispatch Now'}</span>
              </button>
            </>
          ) : (
            <button className="btn btn-primary" onClick={onClose}>
              Done
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
