/**
 * RIDERGUARD API Client
 * Connects frontend UI to FastAPI backend endpoints.
 */

const API_BASE = '/api';

export async function checkHealth() {
  const res = await fetch(`${API_BASE}/health`);
  if (!res.ok) throw new Error('Backend offline');
  return res.json();
}

export async function uploadDataset(file, worksheet = null) {
  const formData = new FormData();
  formData.append('file', file);
  const query = worksheet ? `?worksheet=${encodeURIComponent(worksheet)}` : '';
  const url = `${API_BASE}/upload/file${query}`;
  
  const res = await fetch(url, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    let errorDetail = err.detail || 'Upload failed';
    if (typeof errorDetail === 'object') {
      errorDetail = JSON.stringify(errorDetail);
    }
    throw new Error(errorDetail);
  }
  return res.json();
}

export async function previewWorksheet(uploadId, worksheet) {
  const res = await fetch(`${API_BASE}/upload/preview/${encodeURIComponent(uploadId)}?worksheet=${encodeURIComponent(worksheet)}`, {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to preview worksheet' }));
    throw new Error(err.detail || 'Failed to preview worksheet');
  }
  return res.json();
}

export async function validateMapping(uploadId, mapping, units, worksheet = null) {
  const res = await fetch(`${API_BASE}/upload/validate-mapping`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      upload_id: uploadId,
      mapping,
      units,
      selected_worksheet: worksheet,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Validation failed' }));
    throw new Error(err.detail || 'Validation failed');
  }
  return res.json();
}

export async function runAnalysis(uploadId, columnMapping, units = {}, selectedWorksheet = null, riderId = null, vehicleId = null) {
  const res = await fetch(`${API_BASE}/analysis/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      upload_id: uploadId,
      column_mapping: columnMapping,
      units,
      selected_worksheet: selectedWorksheet,
      rider_id: riderId || null,
      vehicle_id: vehicleId || null,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Analysis failed' }));
    throw new Error(err.detail || 'Analysis failed');
  }
  return res.json();
}

export async function assignTripProfiles(analysisId, riderId = null, vehicleId = null) {
  const res = await fetch(`${API_BASE}/analysis/${analysisId}/profiles`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      rider_id: riderId || null,
      vehicle_id: vehicleId || null,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to assign profiles' }));
    throw new Error(err.detail || 'Failed to assign profiles');
  }
  return res.json();
}

export async function getAnalysis(analysisId) {
  const res = await fetch(`${API_BASE}/analysis/${analysisId}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to fetch analysis' }));
    throw new Error(err.detail || 'Failed to fetch analysis');
  }
  return res.json();
}

export async function loadPresetScenario(scenario = 'mixed', durationMinutes = 3.0) {
  const res = await fetch(`${API_BASE}/demo/load-preset?scenario=${encodeURIComponent(scenario)}&duration_minutes=${durationMinutes}`, {
    method: 'POST',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to load preset' }));
    throw new Error(err.detail || 'Failed to load preset');
  }
  return res.json();
}

export async function simulateEmergency(analysisId, eventId = null, contactName = null, contactPhone = null, notes = null) {
  const res = await fetch(`${API_BASE}/analysis/emergency-simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      analysis_id: analysisId,
      event_id: eventId,
      contact_name: contactName,
      contact_phone: contactPhone,
      notes: notes,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Emergency simulation failed' }));
    throw new Error(err.detail || 'Emergency simulation failed');
  }
  return res.json();
}

export async function getHistory() {
  const res = await fetch(`${API_BASE}/history/`);
  if (!res.ok) throw new Error('Failed to fetch history');
  return res.json();
}

export async function deleteAnalysis(analysisId) {
  const res = await fetch(`${API_BASE}/history/${analysisId}`, {
    method: 'DELETE',
  });
  if (!res.ok) throw new Error('Failed to delete analysis');
  return res.json();
}

export async function getSettings() {
  const res = await fetch(`${API_BASE}/settings/`);
  if (!res.ok) throw new Error('Failed to fetch settings');
  return res.json();
}

export async function updateSettings(settingsData) {
  const res = await fetch(`${API_BASE}/settings/`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(settingsData),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update settings' }));
    throw new Error(err.detail || 'Failed to update settings');
  }
  return res.json();
}

export function getReportDownloadUrl(analysisId, compareIds = null) {
  const qs = compareIds && compareIds.length
    ? `?compare_ids=${encodeURIComponent(compareIds.join(','))}`
    : '';
  return `${API_BASE}/reports/${analysisId}/pdf${qs}`;
}

export async function getRiskZones(epsMeters = 150, minSamples = 2, analysisId = null) {
  const params = new URLSearchParams({
    eps_meters: String(epsMeters),
    min_samples: String(minSamples),
  });
  if (analysisId) params.set('analysis_id', analysisId);
  const res = await fetch(`${API_BASE}/analytics/risk-zones?${params.toString()}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to load risk zones' }));
    throw new Error(err.detail || 'Failed to load risk zones');
  }
  return res.json();
}

export async function compareTrips(analysisIds) {
  const res = await fetch(`${API_BASE}/analytics/compare`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ analysis_ids: analysisIds }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to compare trips' }));
    throw new Error(err.detail || 'Failed to compare trips');
  }
  return res.json();
}

export function getDemoFileUrl(format = 'xlsx') {
  return `${API_BASE}/demo/dataset/${format}`;
}

export async function getMlStatus() {
  const res = await fetch(`${API_BASE}/ml/status`);
  if (!res.ok) throw new Error('Failed to load ML status');
  return res.json();
}

export async function getMlMetrics() {
  const res = await fetch(`${API_BASE}/ml/metrics`);
  if (!res.ok) throw new Error('Failed to load ML metrics');
  return res.json();
}

export async function getMlAnalysis(analysisId) {
  const res = await fetch(`${API_BASE}/ml/analysis/${analysisId}`);
  if (!res.ok) throw new Error('Failed to load ML analysis');
  return res.json();
}

// ── Phase 6: Rider Intelligence API ─────────────────────────────────
export async function getIntelligenceOverview() {
  const res = await fetch(`${API_BASE}/intelligence/overview`);
  if (!res.ok) throw new Error('Failed to load intelligence overview');
  return res.json();
}

export async function getRecommendations() {
  const res = await fetch(`${API_BASE}/intelligence/recommendations`);
  if (!res.ok) throw new Error('Failed to load recommendations');
  return res.json();
}

export async function refreshRecommendations() {
  const res = await fetch(`${API_BASE}/intelligence/recommendations/refresh`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to refresh recommendations');
  return res.json();
}

export async function updateRecommendationStatus(recId, status) {
  const res = await fetch(`${API_BASE}/intelligence/recommendations/${recId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  if (!res.ok) throw new Error('Failed to update recommendation status');
  return res.json();
}

export async function getSafetyHistory(period = 'daily', startDate = '', endDate = '') {
  const params = new URLSearchParams({ period });
  if (startDate) params.set('start_date', startDate);
  if (endDate) params.set('end_date', endDate);
  const res = await fetch(`${API_BASE}/intelligence/safety-history?${params.toString()}`);
  if (!res.ok) throw new Error('Failed to load safety history');
  return res.json();
}

export async function getAccidentTimeline(analysisId, eventType = 'ALL') {
  const qs = eventType && eventType !== 'ALL' ? `?event_type=${encodeURIComponent(eventType)}` : '';
  const res = await fetch(`${API_BASE}/intelligence/accident-timeline/${analysisId}${qs}`);
  if (!res.ok) throw new Error('Failed to load accident timeline');
  return res.json();
}

export async function getGeofences() {
  const res = await fetch(`${API_BASE}/geofences`);
  if (!res.ok) throw new Error('Failed to load geofences');
  return res.json();
}

export async function createGeofence(payload) {
  const res = await fetch(`${API_BASE}/geofences`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to create geofence');
  return res.json();
}

export async function deleteGeofence(id) {
  const res = await fetch(`${API_BASE}/geofences/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete geofence');
  return res.json();
}

export async function getGeofenceEvents() {
  const res = await fetch(`${API_BASE}/geofences/events`);
  if (!res.ok) throw new Error('Failed to load geofence events');
  return res.json();
}

export async function evaluateTripGeofences(analysisId) {
  const res = await fetch(`${API_BASE}/geofences/evaluate/${analysisId}`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to evaluate geofences');
  return res.json();
}

export async function getVehicleHealth() {
  const res = await fetch(`${API_BASE}/vehicle-health`);
  if (!res.ok) throw new Error('Failed to load vehicle health');
  return res.json();
}

export async function scanVehicleHealth() {
  const res = await fetch(`${API_BASE}/vehicle-health/scan`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to scan vehicle health');
  return res.json();
}

export async function updateVehicleHealthStatus(id, status) {
  const res = await fetch(`${API_BASE}/vehicle-health/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  if (!res.ok) throw new Error('Failed to update vehicle health status');
  return res.json();
}

export async function getRiders() {
  const res = await fetch(`${API_BASE}/riders`);
  if (!res.ok) throw new Error('Failed to load rider profiles');
  return res.json();
}

export async function createRider(payload) {
  const res = await fetch(`${API_BASE}/riders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to create rider profile');
  return res.json();
}

export async function deleteRider(id) {
  const res = await fetch(`${API_BASE}/riders/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete rider profile');
  return res.json();
}

export async function getVehicles() {
  const res = await fetch(`${API_BASE}/vehicles`);
  if (!res.ok) throw new Error('Failed to load vehicle profiles');
  return res.json();
}

export async function createVehicle(payload) {
  const res = await fetch(`${API_BASE}/vehicles`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to create vehicle profile');
  return res.json();
}

export async function deleteVehicle(id) {
  const res = await fetch(`${API_BASE}/vehicles/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete vehicle profile');
  return res.json();
}

export async function getLiveStatus() {
  const res = await fetch(`${API_BASE}/live/status`);
  if (!res.ok) throw new Error('Failed to load live device status');
  return res.json();
}

// ── Phase 8: Predictive Safety & AI Intelligence Center ─────────────
export async function getPredictiveOverview() {
  const res = await fetch(`${API_BASE}/predictive/overview`);
  if (!res.ok) throw new Error('Failed to load predictive overview');
  return res.json();
}

export async function runPredictiveScan() {
  const res = await fetch(`${API_BASE}/predictive/risk-predictions/run`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to run risk predictions');
  return res.json();
}

export async function getCrashPatterns(analysisId) {
  const res = await fetch(`${API_BASE}/predictive/crash-patterns/${analysisId}`);
  if (!res.ok) throw new Error('Failed to load crash patterns');
  return res.json();
}
