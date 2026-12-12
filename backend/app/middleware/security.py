"""Request-ID, access logging, security headers and an in-memory sliding-window rate limiter."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings

access_log = logging.getLogger("app.access")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id")
        rid = rid if rid and len(rid) <= 64 and rid.replace("-", "").isalnum() else uuid.uuid4().hex[:16]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        path = request.url.path
        if not path.startswith(("/docs", "/redoc", "/openapi")):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if path.startswith("/api/") and request.method != "GET" or path.startswith("/api/v1/auth"):
            response.headers.setdefault("Cache-Control", "no-store")
        access_log.info("%s %s %s %.0fms rid=%s", request.method, path, response.status_code, elapsed, rid)
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client sliding window (60s). Good enough for a single-process local deployment."""

    def __init__(self, app):
        super().__init__(app)
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _bucket(self, path: str) -> tuple[str, int]:
        s = get_settings()
        if path.startswith("/api/v1/auth/refresh"):
            # Separate, larger bucket: page reloads and extra tabs refresh the session, and refresh tokens are
            # 384-bit random values (not guessable), so this must not share the login brute-force limit.
            return "refresh", s.rate_limit_refresh_per_minute
        if path.startswith(("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/token",
                             "/api/v1/auth/forgot-password", "/api/v1/auth/reset-password")):
            return "auth", s.rate_limit_auth_per_minute
        if path.startswith("/api/v1/chat"):
            return "chat", s.rate_limit_chat_per_minute
        return "default", s.rate_limit_default_per_minute

    async def dispatch(self, request: Request, call_next):
        s = get_settings()
        path = request.url.path
        if not s.rate_limit_enabled or not path.startswith("/api/") or request.method == "OPTIONS":
            return await call_next(request)
        bucket, limit = self._bucket(path)
        if bucket == "chat" and request.method == "GET":
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        key = (client, bucket)
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                retry = int(60 - (now - q[0])) + 1
                return JSONResponse(status_code=429, headers={"Retry-After": str(retry)},
                                    content={"error": {"code": "rate_limited",
                                                       "message": f"Too many requests. Try again in {retry}s."}})
            q.append(now)
        return await call_next(request)
