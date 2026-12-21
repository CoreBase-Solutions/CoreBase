"""Production HTTP hardening: structured JSON logging, security headers, rate-limiting & license."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from corebase.core.config import get_settings
from corebase.core.licensing import current_license
from corebase.core.metrics import record_http_request

logger = logging.getLogger("corebase.http")

_LICENSE_EXEMPT_PREFIXES = ("/api/v1/health", "/api/v1/ready", "/api/v1/auth/", "/api/v1/system/")


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window limiter with bounded LRU/FIFO eviction."""

    _MAX_TRACKED_KEYS = 10_000

    def __init__(self) -> None:
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _evict_expired(self, cutoff: float) -> None:
        stale = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
        for k in stale:
            del self._hits[k]

    def allow(self, key: str, *, limit: int, window_seconds: float = 60.0) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        if key not in self._hits and len(self._hits) >= self._MAX_TRACKED_KEYS:
            self._evict_expired(cutoff)
            while len(self._hits) >= self._MAX_TRACKED_KEYS:
                self._hits.popitem(last=False)

        bucket = self._hits.get(key)
        if bucket is None:
            bucket = deque()
            self._hits[key] = bucket
        else:
            self._hits.move_to_end(key)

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
        cfg = get_settings()

        # P0-SEC-6: Runtime license expiry enforcement on business API requests
        if (
            request.url.path.startswith("/api/v1/")
            and not request.url.path.startswith(_LICENSE_EXEMPT_PREFIXES)
            and (cfg.env == "production" or cfg.license_token is not None)
        ):
            lic = current_license(cfg)
            if not lic.is_valid:
                return JSONResponse(
                    status_code=403,
                    media_type="application/problem+json",
                    content={
                        "type": "https://corebase.local/errors/license-invalid",
                        "title": "License Invalid or Expired",
                        "status": 403,
                        "detail": lic.reason or f"Server license is {lic.mode}.",
                        "instance": str(request.url.path),
                    },
                    headers={"X-Request-ID": req_id},
                )

        if request.method == "POST" and request.url.path == "/api/v1/auth/login":
            client_ip = request.client.host if request.client else "unknown"
            limit = cfg.login_rate_limit_per_minute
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
        elapsed_s = time.monotonic() - start
        duration_ms = round(elapsed_s * 1000, 2)
        record_http_request(request.method, response.status_code, elapsed_s)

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
