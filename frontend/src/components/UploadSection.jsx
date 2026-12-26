import React, { useState, useRef, useEffect } from 'react';
import { 
  UploadCloud, 
  FileSpreadsheet, 
  Sparkles, 
  AlertCircle, 
  CheckCircle2, 
  ArrowRight, 
  Download, 
  RefreshCw, 
  FileCheck,
  Layers
} from 'lucide-react';
import { uploadDataset, previewWorksheet, runAnalysis, loadPresetScenario, getDemoFileUrl, getRiders, getVehicles } from '../api';

const CANONICAL_FIELDS = [
  { key: 'timestamp', label: 'Timestamp', desc: 'Temporal sequencing & interval check', required: false },
  { key: 'accel_x', label: 'Accel X (Longitudinal)', desc: 'Forward/backward acceleration', required: true },
  { key: 'accel_y', label: 'Accel Y (Lateral)', desc: 'Left/right lean & swerving forces', required: true },
  { key: 'accel_z', label: 'Accel Z (Vertical)', desc: 'Vertical load (includes 1g gravity at rest)', required: true },
  { key: 'gyro_x', label: 'Gyro X (Roll Rate)', desc: 'Rotational roll dynamics', required: false },
  { key: 'gyro_y', label: 'Gyro Y (Pitch Rate)', desc: 'Rotational pitch dynamics', required: false },
  { key: 'gyro_z', label: 'Gyro Z (Yaw Rate)', desc: 'Turning & spin dynamics', required: false },
  { key: 'speed', label: 'Vehicle Speed', desc: 'Forward velocity & speed drops', required: false },
  { key: 'gps_lat', label: 'GPS Latitude', desc: 'Geospatial position', required: false },
  { key: 'gps_lon', label: 'GPS Longitude', desc: 'Geospatial position', required: false },
  { key: 'label', label: 'Event Label (Optional)', desc: 'Ground truth or synthetic marker', required: false },
];

export default function UploadSection({ onAnalysisComplete, isAnalyzing, setIsAnalyzing }) {
  const [dragOver, setDragOver] = useState(false);
  const [uploadData, setUploadData] = useState(null);
  const [selectedWorksheet, setSelectedWorksheet] = useState('');
  const [mapping, setMapping] = useState({});
  const [units, setUnits] = useState({
    accel: 'g',
    gyro: 'deg/s',
    speed: 'km/h',
  });
  const [validationWarnings, setValidationWarnings] = useState([]);
  const [errorMsg, setErrorMsg] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [presetLoading, setPresetLoading] = useState(false);
  const [riders, setRiders] = useState([]);
  const [vehicles, setVehicles] = useState([]);
  const [selectedRiderId, setSelectedRiderId] = useState('');
  const [selectedVehicleId, setSelectedVehicleId] = useState('');
  const fileInputRef = useRef(null);

  useEffect(() => {
    Promise.all([getRiders(), getVehicles()])
      .then(([r, v]) => {
        setRiders(r.riders || []);
        setVehicles(v.vehicles || []);
      })
      .catch(() => {});
  }, []);

  const handleFile = async (file, worksheet = null) => {
    setErrorMsg('');
    setIsUploading(true);
    try {
      const res = await uploadDataset(file, worksheet);
      setUploadData(res);
      setSelectedWorksheet(res.file_info.selected_worksheet || (res.file_info.worksheets[0] || ''));
      setMapping(res.auto_mapping || {});
      setValidationWarnings(res.data_quality?.warnings || []);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to parse file.');
    } finally {
      setIsUploading(false);
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFile(e.dataTransfer.files[0]);
    }
  };

  const handleWorksheetChange = async (ws) => {
    setSelectedWorksheet(ws);
    if (!uploadData?.upload_id) return;
    setErrorMsg('');
    setIsUploading(true);
    try {
      const preview = await previewWorksheet(uploadData.upload_id, ws);
      setUploadData(prev => ({
        ...prev,
        file_info: {
          ...prev.file_info,
          columns: preview.columns,
          row_count: preview.row_count,
          column_count: preview.columns.length,
          selected_worksheet: ws,
        },
        data_quality: preview.data_quality,
        preview_rows: preview.preview_rows,
        auto_mapping: preview.auto_mapping,
      }));
      setMapping(preview.auto_mapping || {});
      setValidationWarnings(preview.data_quality?.warnings || []);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to load selected worksheet.');
    } finally {
      setIsUploading(false);
    }
  };

  const handleMappingChange = (canonicalKey, spreadsheetCol) => {
    const updated = { ...mapping };
    if (!spreadsheetCol) {
      delete updated[canonicalKey];
    } else {
      updated[canonicalKey] = spreadsheetCol;
    }
    setMapping(updated);
  };

  const handleTriggerAnalysis = async () => {
    if (!uploadData) return;
    setIsAnalyzing(true);
    setErrorMsg('');
    try {
      const result = await runAnalysis(
        uploadData.upload_id,
        mapping,
        units,
        selectedWorksheet,
        selectedRiderId || null,
        selectedVehicleId || null
      );
      onAnalysisComplete(result);
    } catch (err) {
      setErrorMsg(err.message || 'Analysis pipeline encountered an error.');
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleQuickPreset = async (scenario) => {
    setPresetLoading(true);
    setIsAnalyzing(true);
    setErrorMsg('');
    try {
      const result = await loadPresetScenario(scenario, 3.0);
      onAnalysisComplete(result);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to generate and analyze preset scenario.');
    } finally {
      setPresetLoading(false);
      setIsAnalyzing(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      {/* Hero Quick Presets Bar */}
      <div className="card" style={{ 
        background: 'linear-gradient(135deg, hsla(222, 47%, 14%, 0.8), hsla(222, 47%, 10%, 0.9))',
        border: '1px solid hsla(186, 100%, 50%, 0.25)' 
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.25rem' }}>
              <Sparkles size={18} color="var(--accent-cyan)" />
              <span style={{ fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: '1rem', color: '#ffffff' }}>
                Instant Research Demonstration Benchmarks
              </span>
            </div>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
              No dataset file on hand? Evaluate the end-to-end analytical pipeline instantly with a single click.
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
            <button 
              className="btn btn-secondary btn-sm"
              onClick={() => handleQuickPreset('mixed')}
              disabled={presetLoading || isAnalyzing}
              id="preset-btn-mixed"
            >
              <span>🧪 Standard Mixed Trip</span>
            </button>
            <button 
              className="btn btn-secondary btn-sm"
              onClick={() => handleQuickPreset('safe')}
              disabled={presetLoading || isAnalyzing}
              id="preset-btn-safe"
            >
              <span>🟢 Safe Commuter</span>
            </button>
            <button 
              className="btn btn-secondary btn-sm"
              onClick={() => handleQuickPreset('aggressive')}
              disabled={presetLoading || isAnalyzing}
              id="preset-btn-aggressive"
            >
              <span>🟡 Aggressive Rider</span>
            </button>
            <button 
              className="btn btn-secondary btn-sm"
              onClick={() => handleQuickPreset('crash')}
              disabled={presetLoading || isAnalyzing}
              id="preset-btn-crash"
            >
              <span>🔴 Severe Impact Incident</span>
            </button>
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="alert alert-danger">
          <AlertCircle size={20} />
          <div>
            <strong>Error:</strong> {errorMsg}
          </div>
        </div>
      )}

      {/* Main Upload Dropzone */}
      <div 
        className="card" 
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        style={{
          border: dragOver ? '2px dashed var(--accent-cyan)' : '2px dashed var(--border-medium)',
          backgroundColor: dragOver ? 'hsla(186, 100%, 50%, 0.05)' : 'var(--bg-card)',
          textAlign: 'center',
          padding: '2.5rem 1.5rem',
          cursor: 'pointer',
          transition: 'all var(--transition-fast)'
        }}
        onClick={() => fileInputRef.current?.click()}
      >
        <input 
          ref={fileInputRef}
          type="file" 
          accept=".xlsx,.xls,.csv" 
          style={{ display: 'none' }}
          onChange={(e) => {
            if (e.target.files?.[0]) handleFile(e.target.files[0]);
          }}
          id="file-input-telemetry"
        />

        <div style={{ 
          width: '64px', 
          height: '64px', 
          margin: '0 auto 1.25rem', 
          borderRadius: '50%', 
          background: 'hsla(186, 100%, 50%, 0.1)', 
          display: 'flex', 
          alignItems: 'center', 
          justifyContent: 'center',
          color: 'var(--accent-cyan)'
        }}>
          {isUploading ? (
            <RefreshCw size={32} className="spin-animation" />
          ) : (
            <UploadCloud size={32} />
          )}
        </div>

        <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.25rem', fontWeight: 700, marginBottom: '0.4rem', color: '#ffffff' }}>
          {isUploading ? 'Parsing & Validating Telemetry File...' : 'Drop Telemetry Dataset (Excel or CSV)'}
        </h3>
        <p style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', maxWidth: '520px', margin: '0 auto 1.25rem' }}>
          Supports multi-sheet <strong>.xlsx</strong>, <strong>.xls</strong>, and <strong>.csv</strong> files up to 50MB. Macro-free, safe client validation.
        </p>

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <button 
            type="button" 
            className="btn btn-primary"
            onClick={(e) => { e.stopPropagation(); fileInputRef.current?.click(); }}
            id="btn-browse-file"
          >
            <FileSpreadsheet size={16} />
            <span>Select File from Disk</span>
          </button>

          <a 
            href={getDemoFileUrl('xlsx')}
            onClick={(e) => e.stopPropagation()}
            download="riderguard_synthetic_demo.xlsx"
            className="btn btn-secondary"
            title="Download formatted synthetic demo spreadsheet"
            id="btn-download-demo-xlsx"
          >
            <Download size={16} />
            <span>Download Sample Excel</span>
          </a>
        </div>
      </div>

      {/* Upload Inspection & Mapping Section */}
      {uploadData && (
        <div className="card" style={{ animation: 'modalEnter 0.3s ease' }}>
          <div className="card-header">
            <div>
              <div className="card-title">
                <FileCheck size={20} color="var(--accent-emerald)" />
                <span>Dataset Ingestion & Sensor Mapping</span>
              </div>
              <div className="card-subtitle">
                File: <strong>{uploadData.file_info.filename}</strong> ({(uploadData.file_info.file_size / 1024).toFixed(1)} KB) • {uploadData.file_info.row_count.toLocaleString()} rows • {uploadData.file_info.column_count} columns
              </div>
            </div>

            {uploadData.file_info.worksheets?.length > 1 && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <Layers size={16} color="var(--text-muted)" />
                <label style={{ fontSize: '0.825rem', color: 'var(--text-secondary)' }}>Worksheet:</label>
                <select 
                  className="form-select" 
                  value={selectedWorksheet}
                  onChange={(e) => handleWorksheetChange(e.target.value)}
                  disabled={isUploading}
                  style={{ width: 'auto', padding: '0.35rem 0.65rem' }}
                >
                  {uploadData.file_info.worksheets.map(ws => (
                    <option key={ws} value={ws}>{ws}</option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Validation Warnings if any */}
          {validationWarnings.length > 0 && (
            <div className="alert alert-warning" style={{ marginBottom: '1.25rem' }}>
              <AlertCircle size={18} />
              <div>
                <strong>Data Quality Notices:</strong>
                <ul style={{ paddingLeft: '1.25rem', marginTop: '0.35rem', fontSize: '0.825rem' }}>
                  {validationWarnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {/* Unit configuration */}
          <div style={{ 
            display: 'flex', 
            gap: '1.5rem', 
            padding: '1rem 1.25rem', 
            background: 'var(--bg-glass)', 
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--border-subtle)',
            marginBottom: '1.5rem',
            flexWrap: 'wrap'
          }}>
            <div>
              <label className="form-label">Acceleration Unit</label>
              <select 
                className="form-select" 
                value={units.accel}
                onChange={(e) => setUnits({ ...units, accel: e.target.value })}
              >
                <option value="g">Standard G (g, ~9.81 m/s²)</option>
                <option value="m/s2">Meters/sec² (m/s²)</option>
              </select>
            </div>

            <div>
              <label className="form-label">Gyroscope Unit</label>
              <select 
                className="form-select" 
                value={units.gyro}
                onChange={(e) => setUnits({ ...units, gyro: e.target.value })}
              >
                <option value="deg/s">Degrees/second (deg/s)</option>
                <option value="rad/s">Radians/second (rad/s)</option>
              </select>
            </div>

            <div>
              <label className="form-label">Speed Unit</label>
              <select 
                className="form-select" 
                value={units.speed}
                onChange={(e) => setUnits({ ...units, speed: e.target.value })}
              >
                <option value="km/h">Kilometers/hour (km/h)</option>
                <option value="m/s">Meters/second (m/s)</option>
              </select>
            </div>

            <div>
              <label className="form-label">Rider Profile (Optional)</label>
              <select
                className="form-select"
                value={selectedRiderId}
                onChange={(e) => setSelectedRiderId(e.target.value)}
              >
                <option value="">-- Unassigned --</option>
                {riders.map(r => (
                  <option key={r.id} value={r.id}>{r.display_name}</option>
                ))}
              </select>
            </div>

            <div>
              <label className="form-label">Vehicle Profile (Optional)</label>
              <select
                className="form-select"
                value={selectedVehicleId}
                onChange={(e) => setSelectedVehicleId(e.target.value)}
              >
                <option value="">-- Unassigned --</option>
                {vehicles.map(v => (
                  <option key={v.id} value={v.id}>{v.name}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Canonical Mapping Table */}
          <div style={{ marginBottom: '1.5rem' }}>
            <h4 style={{ fontFamily: 'var(--font-display)', fontSize: '0.95rem', fontWeight: 600, marginBottom: '0.75rem', color: 'var(--text-main)' }}>
              Confirm Canonical Signal Channels
            </h4>
            
            <div className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Canonical Signal</th>
                    <th>Description</th>
                    <th>Spreadsheet Column</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {CANONICAL_FIELDS.map(field => {
                    const mappedCol = mapping[field.key] || '';
                    const isMapped = Boolean(mappedCol);
                    return (
                      <tr key={field.key}>
                        <td>
                          <div style={{ fontWeight: 600, color: '#ffffff' }}>
                            {field.label}
                            {field.required && <span style={{ color: 'var(--accent-rose)', marginLeft: '0.25rem' }}>*</span>}
                          </div>
                          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.725rem', color: 'var(--text-muted)' }}>
                            {field.key}
                          </div>
                        </td>
                        <td style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>
                          {field.desc}
                        </td>
                        <td>
                          <select 
                            className="form-select"
                            value={mappedCol}
                            onChange={(e) => handleMappingChange(field.key, e.target.value)}
                            style={{ minWidth: '180px' }}
                          >
                            <option value="">-- Not Mapped --</option>
                            {uploadData.file_info.columns.map(col => (
                              <option key={col} value={col}>{col}</option>
                            ))}
                          </select>
                        </td>
                        <td>
                          {isMapped ? (
                            <span className="badge badge-low">
                              <CheckCircle2 size={12} /> Mapped
                            </span>
                          ) : field.required ? (
                            <span className="badge badge-critical">
                              Required
                            </span>
                          ) : (
                            <span className="badge badge-medium" style={{ opacity: 0.65 }}>
                              Optional
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Action Footer */}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
            <div style={{ fontSize: '0.825rem', color: 'var(--text-muted)' }}>
              Ready to process {uploadData.file_info.row_count.toLocaleString()} samples through the 7-stage analytical pipeline.
            </div>

            <button 
              className="btn btn-primary"
              onClick={handleTriggerAnalysis}
              disabled={isAnalyzing}
              style={{ padding: '0.75rem 1.75rem', fontSize: '0.95rem' }}
              id="btn-run-analysis"
            >
              {isAnalyzing ? (
                <>
                  <RefreshCw size={18} className="spin-animation" />
                  <span>Executing Pipeline...</span>
                </>
              ) : (
                <>
                  <span>Run Safety & Behavior Pipeline</span>
                  <ArrowRight size={18} />
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
