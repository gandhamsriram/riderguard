"""
RIDERGUARD Backend - Smart Rider Safety & Behavior Monitoring System
Main FastAPI application entry point.
"""
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.core.config import settings
from app.core.database import init_db, apply_persisted_settings
from app.core.security import SecurityHeadersMiddleware, RateLimitMiddleware
from app.api import upload, analysis, history, settings_api, reports, demo, analytics_api, ml_api, live_ws, rider_intelligence, predictive_api

logging.basicConfig(
    level=logging.INFO if settings.DEBUG else logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database and restore persisted settings on startup."""
    await init_db()
    await apply_persisted_settings()
    yield


app = FastAPI(
    title="RIDERGUARD API",
    description="Smart Rider Safety & Behavior Monitoring System - Backend API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware, max_requests_per_minute=settings.RATE_LIMIT_REQUESTS_PER_MINUTE)

app.include_router(upload.router, prefix="/api/upload", tags=["Upload"])
app.include_router(analysis.router, prefix="/api/analysis", tags=["Analysis"])
app.include_router(history.router, prefix="/api/history", tags=["History"])
app.include_router(settings_api.router, prefix="/api/settings", tags=["Settings"])
app.include_router(reports.router, prefix="/api/reports", tags=["Reports"])
app.include_router(demo.router, prefix="/api/demo", tags=["Demo"])
app.include_router(analytics_api.router, prefix="/api/analytics", tags=["Analytics"])
app.include_router(ml_api.router, prefix="/api/ml", tags=["Machine Learning"])
app.include_router(live_ws.rest_router, prefix="/api/live", tags=["Live Monitoring"])
app.include_router(live_ws.ws_router, prefix="/api/ws", tags=["Live WebSocket"])
app.include_router(rider_intelligence.riders_router, prefix="/api/riders", tags=["Rider Profiles"])
app.include_router(rider_intelligence.vehicles_router, prefix="/api/vehicles", tags=["Vehicle Profiles"])
app.include_router(rider_intelligence.intelligence_router, prefix="/api/intelligence", tags=["Rider Intelligence"])
app.include_router(rider_intelligence.geofences_router, prefix="/api/geofences", tags=["Geofencing"])
app.include_router(rider_intelligence.vehicle_health_router, prefix="/api/vehicle-health", tags=["Vehicle Health"])
app.include_router(predictive_api.router, prefix="/api/predictive", tags=["Predictive Safety"])


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "version": "0.1.0", "system": "RIDERGUARD"}
