# 🛡️ RIDERGUARD

> **Smart Two-Wheeler Rider Safety & Behavior Monitoring Research Platform**  
> An end-to-end real-time and batch telemetry analytics system built with **React 19 + Vite** and **FastAPI + SQLite**, combining Phase 1–5 capabilities: signal processing, DBSCAN GPS risk-zone clustering, hybrid AI/ML (Random Forest + Isolation Forest + Explainable AI), live WebSocket monitoring, multi-trip comparison, and publication-grade PDF reporting.

---

## 🔍 Overview & Key Capabilities

- **Telemetry Ingestion & Persistent Uploads:** Upload `.csv`, `.xlsx`, and `.xls` files with chunked size validation, multi-sheet preview/switching, auto-column mapping, unit conversion (`g`↔`m/s²`, `deg/s`↔`rad/s`, `km/h`↔`m/s`), SQLite-backed upload registry, and automatic TTL cleanup.
- **Advanced Signal Processing (Phase 2):** Causal EMA gravity removal (`linear_accel_*` alongside preserved raw `accel_*`), complementary-filter roll/pitch estimation (flagged unavailable when gyro/timestamps are absent), and uniform-grid resampling diagnostics.
- **Hybrid AI/ML Intelligence (Phases 3–4):**
  - Rule-based multi-signal event & crash detection (preserved as primary safety net — never silently overridden by ML).
  - `RandomForestClassifier` (6 riding behaviors) and improved `IsolationForest` (`rf-if-v2.0-exp`, trained on diverse normal riding regimes).
  - Post-impact stillness verification, Explainable AI feature contributions, and deterministic metric-driven behavior reports & recommendations.
- **Real-Time Live Monitoring (Phase 4):** Persistent `WS /api/ws/live` endpoint with per-client isolated rolling buffers, 7 simulated scenarios (`is_simulated=true`, `gps_source="simulated"`), live ML classification, alert cooldown deduplication, live GPS polyline tracking, and session persistence into Trip History.
- **GPS Route & DBSCAN Risk Zones:** Risk-colored Leaflet route segments, layer toggles, trip playback slider (`1x`/`2x`/`4x`), and cross-trip Haversine `DBSCAN` risk-zone clustering.
- **Multi-Trip Comparison:** Side-by-side comparison (2–5 trips) with radar chart, event bars, chronological trend, events/km, ML behavior/anomaly comparison, and deterministic comparison explanation.
- **Enhanced PDF Reports:** Cover page, embedded Matplotlib charts (score gauge, sub-score bars, event distribution), GPS & risk-zone summary, complete paginated event log, optional `?compare_ids=` comparison section, ML/Explainable AI section, and analytical disclaimers.
- **Emergency Response Simulator:** 10-second cancellation countdown with optional Web Audio API tone, real event/trip GPS lookup (no hardcoded fallback coordinates), and simulated dispatch logging.

> **Research & Simulation Notice:** All bundled ML models (`rf-if-v2.0-exp`) are trained on **synthetic experimental data** and must NOT be represented as validated real-world accident prediction accuracy. Live simulation telemetry and simulated GPS are explicitly tagged. Emergency dispatch is strictly simulated and does not contact emergency services.

---

## 🏛️ System Architecture

```text
React 19 + Vite (:5173)  ── HTTP/WS Proxy (/api, /api/ws) ──►  FastAPI + Uvicorn (:8000)
  ├─ Telemetry & Scoring (OverviewDashboard + EventTable)        ├─ Security & RateLimit Middleware
  ├─ Live Monitor (LiveMonitor + WS /api/ws/live)                ├─ REST Routers: upload, analysis,
  ├─ Waveform Studio (Chart.js zoom/pan + Raw/Linear toggle)     │   history, settings, reports, demo,
  ├─ GPS Route (Leaflet + DBSCAN risk zones + playback)          │   analytics, ml, live
  ├─ Compare (Radar, Bar, Trend, ML Summary)                     ├─ Signal Processing + Rule Engine
  ├─ Emergency Center (Countdown + Hybrid Evidence)              ├─ Hybrid ML (RF + IF + XAI)
  └─ Trip History & Settings                                     └─ SQLite WAL (riderguard.db)
```

---

## 💻 Tech Stack

- **Backend:** Python 3.12, FastAPI, Uvicorn, WebSockets, Pandas, NumPy, Scikit-learn, Joblib, ReportLab, Matplotlib, `aiosqlite`, PyJWT, Pydantic v2.
- **Frontend:** React 19, Vite, Chart.js (`react-chartjs-2`), Leaflet, Lucide React, Vanilla CSS (dark telemetry theme).
- **Testing & Linting:** Pytest, Oxlint.

---

## 🚀 Quick Start

### 1. Backend
```powershell
cd Rider-Guard/backend
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
- Health: `http://127.0.0.1:8000/api/health`
- Swagger Docs: `http://127.0.0.1:8000/docs`

### 2. Frontend
```powershell
cd Rider-Guard/frontend
npm install
npm run dev
```
*(If your Windows folder path contains `&`, launch Vite directly via Node:)*
```powershell
node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```
- App: `http://127.0.0.1:5173/`

### 3. Retrain Experimental ML Models (Optional)
```powershell
cd Rider-Guard/backend
python -m app.ml.train_models
```
Previous `v1.0` artifacts are backed up automatically under `backend/models/backup_v1.0/`.

### 4. Safe Online Database Backup
```powershell
cd Rider-Guard/backend
python -m app.core.backup
```
Creates a timestamped, integrity-checked copy in `backend/backups/` without modifying the active WAL database.

---

## 🔧 Environment Variables (`backend/.env`, optional)

```env
HOST=0.0.0.0
PORT=8000
DEBUG=True
CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]

# Uploads & Real-Time Buffers
MAX_UPLOAD_SIZE_MB=50
MAX_ROW_COUNT=500000
UPLOAD_TTL_HOURS=24
LIVE_BUFFER_MAX_SAMPLES=600
LIVE_ALERT_COOLDOWN_SECONDS=4.0

# Security (local dev leaves AUTH_REQUIRED=false)
RATE_LIMIT_REQUESTS_PER_MINUTE=240
AUTH_REQUIRED=False
JWT_SECRET=  # Required via env when AUTH_REQUIRED=True; never hardcode
```

---

## 🗄️ SQLite Database (`backend/riderguard.db`)

WAL mode, `PRAGMA foreign_keys = ON`, and `busy_timeout = 5000` are enabled automatically on every connection.

| Table | Purpose |
|---|---|
| `analyses` | Completed batch/preset/live trips including persisted `time_series_json`, `gps_points_json`, `accident_detection_json`, `ml_results_json`, and explanations |
| `events` | Detected events with GPS coordinates (when present) and `ml_explain` metadata |
| `score_breakdown` | Per-category safety sub-scores and weights |
| `emergency_simulations` | Simulated dispatch log |
| `app_settings` | Persisted thresholds, scoring weights, and emergency contact defaults |
| `uploads` | Persistent upload registry with TTL expiration |
| `live_sessions` | Metadata for saved WebSocket live monitoring sessions |

---

## 📡 API Reference Summary

| Group | Endpoints |
|---|---|
| **Health** | `GET /api/health` |
| **Uploads** | `POST /api/upload/file`, `POST /api/upload/preview/{upload_id}`, `POST /api/upload/validate-mapping`, `GET /api/upload/worksheets/{upload_id}`, `GET /api/upload/registry` |
| **Analysis** | `POST /api/analysis/run`, `GET /api/analysis/{id}`, `POST /api/analysis/emergency-simulate` |
| **History** | `GET /api/history/`, `DELETE /api/history/{id}` |
| **Settings** | `GET /api/settings/`, `PUT /api/settings/` |
| **Analytics** | `GET /api/analytics/risk-zones`, `POST /api/analytics/compare` |
| **ML** | `GET /api/ml/status`, `GET /api/ml/metadata`, `GET /api/ml/metrics`, `GET /api/ml/analysis/{id}`, `POST /api/ml/predict/{id}` |
| **Real-Time** | `WS /api/ws/live`, `GET /api/live/scenarios`, `GET /api/live/status`, `GET /api/live/sessions`, `POST /api/live/ingest` |
| **Reports** | `GET /api/reports/{id}/pdf` (supports optional `?compare_ids=id1,id2`) |
| **Demo** | `POST /api/demo/load-preset`, `GET /api/demo/dataset/xlsx`, `GET /api/demo/dataset/csv` |

Mobile/Android payload specifications are documented in [docs/mobile_sensor_integration.md](docs/mobile_sensor_integration.md).

---

## 🧪 Testing & Linting

```powershell
# Backend (all Phases 1-5 tests)
cd Rider-Guard/backend
pytest tests/ -v

# Frontend lint & production build
cd Rider-Guard/frontend
npm run lint
node node_modules\vite\bin\vite.js build
```

---

## ⚠️ Known Limitations

- **Experimental ML Models (`rf-if-v2.0-exp`):** Trained on synthetic experimental riding trips, not externally labeled real-world motorcycle crash datasets. Evaluation metrics reflect held-out synthetic trips only.
- **No Physical Hardware Bundled:** Smartphone/Android ingestion endpoints are implemented and documented, but no physical Android companion app is included.
- **Simulated Emergency Dispatch:** Alerts are logged locally to SQLite; no real SMS or emergency services are contacted.
- **Legacy Records:** Pre-Phase 1 database rows do not retroactively contain stored waveform/GPS arrays (they safely load empty arrays on the charts/map).
- **TestClient Version Mismatch:** In environments with `starlette 0.36.x` + `httpx 0.28.x`, Starlette's `TestClient` has an init signature mismatch; live HTTP/WebSocket verification uses `urllib` and `websockets` directly against Uvicorn.
