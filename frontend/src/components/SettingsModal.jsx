import React, { useState, useEffect } from 'react';
import { Save, RotateCcw, X, AlertCircle, CheckCircle2, Sliders, Shield, Scale } from 'lucide-react';
import { getSettings, updateSettings } from '../api';

const DEFAULT_WEIGHTS = {
  weight_braking: 0.15,
  weight_accel_anomaly: 0.20,
  weight_impact: 0.20,
  weight_rotation: 0.15,
  weight_stability: 0.15,
  weight_speed: 0.10,
  weight_data_quality: 0.05,
};

const DEFAULT_THRESHOLDS = {
  harsh_braking_threshold_g: 0.6,
  high_accel_magnitude_g: 3.0,
  abrupt_rotation_threshold_dps: 200.0,
  suspected_impact_g: 5.0,
  crash_threshold_g: 8.0,
  sudden_speed_drop_kmh: 30.0,
};

export default function SettingsModal({ isOpen, onClose, onSettingsUpdated }) {
  const [formData, setFormData] = useState({
    ...DEFAULT_THRESHOLDS,
    ...DEFAULT_WEIGHTS,
    emergency_contact_name: '',
    emergency_contact_phone: '',
    emergency_simulation_enabled: true,
  });
  const [loading, setLoading] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (isOpen) {
      loadCurrentSettings();
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  const loadCurrentSettings = async () => {
    try {
      const data = await getSettings();
      setFormData(prev => ({
        ...prev,
        ...data,
      }));
    } catch {
      // fallback to defaults
    }
  };

  if (!isOpen) return null;

  const currentWeightSum = (
    Number(formData.weight_braking || 0) +
    Number(formData.weight_accel_anomaly || 0) +
    Number(formData.weight_impact || 0) +
    Number(formData.weight_rotation || 0) +
    Number(formData.weight_stability || 0) +
    Number(formData.weight_speed || 0) +
    Number(formData.weight_data_quality || 0)
  );

  const isWeightSumValid = Math.abs(currentWeightSum - 1.0) < 0.005;

  const handleWeightChange = (key, val) => {
    setFormData({ ...formData, [key]: parseFloat(val) || 0 });
    setSaveSuccess(false);
  };

  const handleThresholdChange = (key, val) => {
    setFormData({ ...formData, [key]: parseFloat(val) || 0 });
    setSaveSuccess(false);
  };

  const handleSave = async () => {
    if (!isWeightSumValid) {
      setErrorMsg(`Weights must sum to exactly 1.00 (current sum: ${currentWeightSum.toFixed(2)})`);
      return;
    }
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await updateSettings(formData);
      setSaveSuccess(true);
      if (onSettingsUpdated) onSettingsUpdated(res);
      setTimeout(() => setSaveSuccess(false), 2500);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to persist settings.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetDefaults = () => {
    setFormData(prev => ({
      ...prev,
      ...DEFAULT_THRESHOLDS,
      ...DEFAULT_WEIGHTS,
    }));
    setSaveSuccess(false);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-box" role="dialog" aria-modal="true" aria-label="RiderGuard Settings" style={{ maxWidth: '720px' }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <Sliders size={20} color="var(--accent-cyan)" />
            <div className="modal-title">Algorithm Calibration & Weights</div>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="modal-body">
          {errorMsg && (
            <div className="alert alert-danger" style={{ fontSize: '0.825rem', marginBottom: '1rem' }}>
              <AlertCircle size={16} />
              <span>{errorMsg}</span>
            </div>
          )}

          {saveSuccess && (
            <div className="alert alert-success" style={{ fontSize: '0.825rem', marginBottom: '1rem' }}>
              <CheckCircle2 size={16} />
              <span>Algorithm parameters updated successfully.</span>
            </div>
          )}

          {/* Thresholds Section */}
          <div style={{ marginBottom: '1.5rem' }}>
            <h4 style={{ fontFamily: 'var(--font-display)', fontSize: '0.95rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.4rem', marginBottom: '0.85rem' }}>
              <Shield size={16} color="var(--accent-cyan)" />
              <span>Kinematic Event Thresholds</span>
            </h4>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div className="form-group">
                <label className="form-label">Harsh Braking Threshold (g/s)</label>
                <input 
                  type="number" 
                  step="0.05"
                  className="form-control"
                  value={formData.harsh_braking_threshold_g}
                  onChange={(e) => handleThresholdChange('harsh_braking_threshold_g', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Baseline: 0.60g deceleration</span>
              </div>

              <div className="form-group">
                <label className="form-label">High Acceleration Mag (g)</label>
                <input 
                  type="number" 
                  step="0.1"
                  className="form-control"
                  value={formData.high_accel_magnitude_g}
                  onChange={(e) => handleThresholdChange('high_accel_magnitude_g', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Includes ~1g gravity (default 3.0g)</span>
              </div>

              <div className="form-group">
                <label className="form-label">Abrupt Rotation Rate (deg/s)</label>
                <input 
                  type="number" 
                  step="10"
                  className="form-control"
                  value={formData.abrupt_rotation_threshold_dps}
                  onChange={(e) => handleThresholdChange('abrupt_rotation_threshold_dps', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Yaw/Roll excursion (default 200°/s)</span>
              </div>

              <div className="form-group">
                <label className="form-label">Suspected Impact (g)</label>
                <input 
                  type="number" 
                  step="0.5"
                  className="form-control"
                  value={formData.suspected_impact_g}
                  onChange={(e) => handleThresholdChange('suspected_impact_g', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Combined shock load (default 5.0g)</span>
              </div>

              <div className="form-group">
                <label className="form-label">Severe Crash Threshold (g)</label>
                <input 
                  type="number" 
                  step="0.5"
                  className="form-control"
                  value={formData.crash_threshold_g}
                  onChange={(e) => handleThresholdChange('crash_threshold_g', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Catastrophic impact (default 8.0g)</span>
              </div>

              <div className="form-group">
                <label className="form-label">Sudden Speed Drop (km/h/s)</label>
                <input 
                  type="number" 
                  step="5"
                  className="form-control"
                  value={formData.sudden_speed_drop_kmh}
                  onChange={(e) => handleThresholdChange('sudden_speed_drop_kmh', e.target.value)}
                />
                <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)' }}>Rapid loss of velocity (default 30 km/h)</span>
              </div>
            </div>
          </div>

          {/* Scoring Weights Section */}
          <div style={{ marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.85rem' }}>
              <h4 style={{ fontFamily: 'var(--font-display)', fontSize: '0.95rem', fontWeight: 700, color: '#ffffff', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <Scale size={16} color="var(--accent-purple)" />
                <span>Sub-Score Weighting Matrix (Must sum to 1.00)</span>
              </h4>

              <div style={{ 
                fontFamily: 'var(--font-mono)', 
                fontSize: '0.85rem', 
                fontWeight: 700,
                color: isWeightSumValid ? 'var(--status-safe)' : 'var(--status-critical)'
              }}>
                Sum: {currentWeightSum.toFixed(2)} / 1.00
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '0.85rem' }}>
              <div>
                <label className="form-label">Braking Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_braking} 
                  onChange={(e) => handleWeightChange('weight_braking', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Acceleration Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_accel_anomaly} 
                  onChange={(e) => handleWeightChange('weight_accel_anomaly', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Impact Shock Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_impact} 
                  onChange={(e) => handleWeightChange('weight_impact', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Rotation Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_rotation} 
                  onChange={(e) => handleWeightChange('weight_rotation', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Stability Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_stability} 
                  onChange={(e) => handleWeightChange('weight_stability', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Speed Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_speed} 
                  onChange={(e) => handleWeightChange('weight_speed', e.target.value)} 
                />
              </div>

              <div>
                <label className="form-label">Data Quality Weight</label>
                <input 
                  type="number" 
                  step="0.05" 
                  min="0" 
                  max="1" 
                  className="form-control" 
                  value={formData.weight_data_quality} 
                  onChange={(e) => handleWeightChange('weight_data_quality', e.target.value)} 
                />
              </div>
            </div>
          </div>

          {/* Emergency Default Contacts */}
          <div>
            <h4 style={{ fontFamily: 'var(--font-display)', fontSize: '0.95rem', fontWeight: 700, color: '#ffffff', marginBottom: '0.85rem' }}>
              Default Emergency Protocol Contacts
            </h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div className="form-group">
                <label className="form-label">Default Emergency Contact</label>
                <input 
                  type="text" 
                  className="form-control"
                  value={formData.emergency_contact_name}
                  onChange={(e) => setFormData({ ...formData, emergency_contact_name: e.target.value })}
                  placeholder="e.g. Safety Operations Center"
                />
              </div>

              <div className="form-group">
                <label className="form-label">Default Phone / Dispatch ID</label>
                <input 
                  type="text" 
                  className="form-control"
                  value={formData.emergency_contact_phone}
                  onChange={(e) => setFormData({ ...formData, emergency_contact_phone: e.target.value })}
                  placeholder="e.g. +1 (555) 019-2834"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={handleResetDefaults}>
            <RotateCcw size={15} />
            <span>Reset Defaults</span>
          </button>

          <button 
            className="btn btn-primary"
            onClick={handleSave}
            disabled={loading || !isWeightSumValid}
            id="btn-save-settings"
          >
            <Save size={15} />
            <span>{loading ? 'Saving...' : 'Save Settings'}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
