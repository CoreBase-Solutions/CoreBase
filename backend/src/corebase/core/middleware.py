"""Production HTTP hardening: structured JSON logging, security headers, login rate-limiting."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from corebase.core.config import get_settings

logger = logging.getLogger("corebase.http")


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window limiter for brute-force login protection."""

    _MAX_TRACKED_KEYS = 10_000

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _evict_expired(self, cutoff: float) -> None:
        stale = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
        for k in stale:
            del self._hits[k]

    def allow(self, key: str, *, limit: int, window_seconds: float = 60.0) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        if len(self._hits) > self._MAX_TRACKED_KEYS:
            self._evict_expired(cutoff)
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        self._hits.clear()


login_rate_limiter = SlidingWindowRateLimiter()


def register_middlewares(app: FastAPI) -> None:
    @app.middleware("http")
    async def _corebase_http_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        start = time.monotonic()

        if request.method == "POST" and request.url.path == "/api/v1/auth/login":
            client_ip = request.client.host if request.client else "unknown"
            limit = get_settings().login_rate_limit_per_minute
            if not login_rate_limiter.allow(client_ip, limit=limit, window_seconds=60.0):
                return JSONResponse(
                    status_code=429,
                    media_type="application/problem+json",
                    content={
                        "type": "https://corebase.local/errors/rate-limited",
                        "title": "Too Many Requests",
                        "status": 429,
                        "detail": "Too many login attempts. Please wait a minute and retry.",
                        "instance": str(request.url.path),
                    },
                    headers={"Retry-After": "60", "X-Request-ID": req_id},
                )

        response = await call_next(request)
        duration_ms = round((time.monotonic() - start) * 1000, 2)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        logger.info(
            json.dumps(
                {
                    "event": "http.request",
                    "request_id": req_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                }
            )
        )
        return response
