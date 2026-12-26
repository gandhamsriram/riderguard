"""
RIDERGUARD Security Middleware & Optional JWT Auth (Phase 4)
Provides:
  - Security response headers (X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy)
  - Lightweight sliding-window HTTP rate limiter
  - Optional JWT verification (disabled by default for local dev via AUTH_REQUIRED=False)
  - Never hardcodes secrets; JWT_SECRET must come from environment when AUTH_REQUIRED=True.
"""
import time
import logging
from collections import defaultdict, deque
from typing import Dict, Deque, Optional

import jwt
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings

logger = logging.getLogger(__name__)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard HTTP security headers to every response."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client sliding-window HTTP rate limiter (skips /api/health and WebSockets)."""

    def __init__(self, app, max_requests_per_minute: int = 240):
        super().__init__(app)
        self.max_requests = max_requests_per_minute
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in ("/api/health", "/docs", "/redoc", "/openapi.json") or path.startswith("/api/ws/"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window_start = now - 60.0
        bucket = self._hits[client_ip]

        while bucket and bucket[0] < window_start:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            logger.warning("Rate limit exceeded for client %s on %s", client_ip, path)
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please slow down and retry shortly."},
            )

        bucket.append(now)
        return await call_next(request)


def verify_optional_jwt(auth_header: Optional[str]) -> Optional[dict]:
    """
    Validate a Bearer JWT when AUTH_REQUIRED=True.
    Returns decoded claims or None when auth is disabled.
    """
    if not settings.AUTH_REQUIRED:
        return None

    if not settings.JWT_SECRET:
        raise HTTPException(
            status_code=500,
            detail="AUTH_REQUIRED is enabled but JWT_SECRET is not configured in environment.",
        )

    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer authentication token.")

    token = auth_header.split(" ", 1)[1].strip()
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as e:
        raise HTTPException(status_code=401, detail=f"Invalid authentication token: {e}")
