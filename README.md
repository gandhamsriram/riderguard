# RiderGuard

Smart Two-Wheeler Rider Safety & Behavior Monitoring System.

RiderGuard is a web-based telemetry analytics platform for analyzing two-wheeler ride data, scoring riding behavior, visualizing sensor waveforms and GPS routes, monitoring live telemetry streams, and generating structured PDF safety reports.

## Key Features

- **Telemetry Upload & Processing:** Upload `.csv`, `.xlsx`, and `.xls` ride logs with worksheet preview, column mapping, unit conversion, and built-in sample scenarios.
- **Safety Scoring & Event Detection:** Weighted multi-axis safety scoring (0–100) with rule-based detection for harsh braking, high acceleration, abrupt turns, road impacts, and suspected crashes.
- **Hybrid AI/ML Analysis:** Combines rule-based kinematics with a Random Forest classifier and Isolation Forest anomaly detector, including feature-contribution explanations and predictive risk assessments.
- **Live Monitor:** Real-time WebSocket monitoring dashboard with simulated riding scenarios, live waveforms, alert feeds, live GPS route tracking, session persistence, and REST ingestion for external telemetry clients.
- **Waveform Studio & GPS Route:** Interactive acceleration, gyroscope, and speed charts with zoom/pan, risk-colored Leaflet route maps (OpenStreetMap), route playback, and DBSCAN risk-zone clustering.
- **Rider Intelligence:** Personalized recommendations, safety score history, accident evidence timelines, configurable geofences, preliminary vehicle health indicators, and rider/vehicle profiles.
- **Trip History, Comparison & Reports:** Archive saved trips, compare multiple trips side by side (radar, bar, and trend charts), simulate emergency response workflows, and export detailed PDF reports.

## Technology Stack

- **Backend:** Python, FastAPI, Uvicorn, WebSockets, Pandas, NumPy, Scikit-learn, Joblib, ReportLab, Matplotlib, aiosqlite, PyJWT, Pydantic
- **Frontend:** React 19, Vite, Chart.js, Leaflet, Lucide React, CSS
- **Database:** SQLite (WAL mode)
- **Tooling:** Pytest, Oxlint

## Project Structure

```text
Rider-Guard/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers & WebSocket endpoint
│   │   ├── core/           # Config, SQLite DB, security, backup helpers
│   │   ├── intelligence/   # Recommendations, history, timeline, geofencing, vehicle health
│   │   ├── ml/             # Feature extraction, training, inference, explainability
│   │   ├── predictive/     # Risk prediction, early warnings, baselines, trends, evaluation
│   │   ├── realtime/       # Live session engine, simulator, alert cooldown
│   │   └── services/       # Upload, signal processing, event detection, scoring, PDF
│   ├── models/             # Trained model artifacts & metadata
│   ├── tests/              # Automated backend test suite
│   ├── main.py             # FastAPI application entry point
│   └── requirements.txt    # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── components/     # Dashboard, Live Monitor, Rider Intelligence, charts, maps, modals
│   │   ├── api.js          # Backend API client
│   │   ├── navConfig.js    # Navigation configuration
│   │   ├── App.jsx         # Main application shell
│   │   └── index.css       # Dark telemetry design system
│   ├── index.html
│   └── package.json
├── sample_data/            # Sample telemetry datasets
└── README.md
```

## Installation & Local Setup

### Backend

```powershell
cd Rider-Guard\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

### Frontend

```powershell
cd Rider-Guard\frontend
npm install
npm run dev
```

*(If your Windows path contains `&`, run Vite directly with Node:)*

```powershell
node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```

- Web app: `http://127.0.0.1:5173/`

### Optional Configuration

Configure runtime settings via environment variables or a local `backend/.env` file (never commit `.env`):

```env
CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]
MAX_UPLOAD_SIZE_MB=50
AUTH_REQUIRED=False
JWT_SECRET=  # Required when AUTH_REQUIRED=True
```

### Tests & Build

```powershell
# Backend tests
cd Rider-Guard\backend
pytest tests/ -v

# Frontend lint & build
cd Rider-Guard\frontend
node node_modules\oxlint\bin\oxlint src
node node_modules\vite\bin\vite.js build
```

## API Documentation

Full interactive OpenAPI/Swagger documentation is available while the backend is running at `http://127.0.0.1:8000/docs`.

| Group | Key Endpoints |
| --- | --- |
| Health | `GET /api/health` |
| Uploads | `POST /api/upload/file`, `POST /api/upload/preview/{upload_id}`, `POST /api/upload/validate-mapping`, `GET /api/upload/worksheets/{upload_id}` |
| Analysis & Reports | `POST /api/analysis/run`, `GET /api/analysis/{id}`, `POST /api/analysis/emergency-simulate`, `GET /api/reports/{id}/pdf` |
| History & Settings | `GET /api/history`, `DELETE /api/history/{id}`, `GET/PUT /api/settings` |
| Analytics & ML | `GET /api/analytics/risk-zones`, `POST /api/analytics/compare`, `GET /api/ml/status`, `GET /api/ml/metrics`, `POST /api/ml/predict/{id}` |
| Live Telemetry | `WS /api/ws/live`, `GET /api/live/scenarios`, `GET /api/live/status`, `GET /api/live/sessions`, `POST /api/live/ingest` |
| Rider Intelligence | `/api/riders`, `/api/vehicles`, `/api/geofences`, `/api/vehicle-health`, `/api/intelligence/overview`, `/api/intelligence/recommendations`, `/api/intelligence/safety-history`, `/api/intelligence/accident-timeline/{id}` |
| Predictive Safety | `/api/predictive/overview`, `/api/predictive/risk-predictions`, `/api/predictive/early-warnings`, `/api/predictive/baseline`, `/api/predictive/trends`, `/api/predictive/crash-patterns/{id}`, `/api/predictive/model-evaluation` |
| Demo Presets | `POST /api/demo/load-preset`, `GET /api/demo/dataset/xlsx`, `GET /api/demo/dataset/csv` |

## AI/ML Limitations

- **Experimental Synthetic Training Data:** The bundled ML models are trained and evaluated on synthetic experimental riding data, not externally labeled real-world motorcycle crash datasets. Reported evaluation metrics must not be presented as real-world accident prediction accuracy.
- **Analytical Estimates Only:** Safety scores and risk predictions reflect observed telemetry indicators and do not guarantee accident outcomes.
- **No Confirmed Accidents from Sensors Alone:** Suspected crash flags require verification and are not confirmed accidents.
- **Preliminary Vehicle Health Indicators:** Maintenance alerts are sensor-based indicators, not certified mechanical diagnostics.
- **Simulated Live Data & Emergency Dispatch:** Built-in live scenarios and simulated GPS coordinates are explicitly labeled as simulated. Emergency simulation logs locally to SQLite and never contacts real emergency services.
