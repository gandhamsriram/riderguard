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

export async function runAnalysis(uploadId, columnMapping, units = {}, selectedWorksheet = null) {
  const res = await fetch(`${API_BASE}/analysis/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      upload_id: uploadId,
      column_mapping: columnMapping,
      units,
      selected_worksheet: selectedWorksheet,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Analysis failed' }));
    throw new Error(err.detail || 'Analysis failed');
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

export function getReportDownloadUrl(analysisId) {
  return `${API_BASE}/reports/${analysisId}/pdf`;
}

export function getDemoFileUrl(format = 'xlsx') {
  return `${API_BASE}/demo/dataset/${format}`;
}
