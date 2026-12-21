"""Lightweight Prometheus text exposition metrics collector (zero external deps)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict

_START_TIME = time.monotonic()
_LOCK = threading.Lock()
_REQUEST_COUNTS: dict[tuple[str, int], int] = defaultdict(int)
_REQUEST_DURATION_SUM: dict[str, float] = defaultdict(float)


def record_http_request(method: str, status_code: int, duration_seconds: float) -> None:
    """Increment in-memory Prometheus HTTP counters."""
    with _LOCK:
        _REQUEST_COUNTS[(method.upper(), status_code)] += 1
        _REQUEST_DURATION_SUM[method.upper()] += max(0.0, duration_seconds)


def render_prometheus_metrics(*, license_valid: bool) -> str:
    """Render Prometheus text exposition format (version 0.0.4)."""
    uptime = max(0.0, time.monotonic() - _START_TIME)
    lines: list[str] = [
        "# HELP corebase_process_uptime_seconds Process uptime in seconds.",
        "# TYPE corebase_process_uptime_seconds gauge",
        f"corebase_process_uptime_seconds {uptime:.3f}",
        "# HELP corebase_license_valid Active server license validity (1=valid, 0=invalid).",
        "# TYPE corebase_license_valid gauge",
        f"corebase_license_valid {1 if license_valid else 0}",
        "# HELP corebase_http_requests_total Total HTTP requests handled by method and status.",
        "# TYPE corebase_http_requests_total counter",
    ]
    with _LOCK:
        for (method, code), count in sorted(_REQUEST_COUNTS.items()):
            lines.append(
                f'corebase_http_requests_total{{method="{method}",status="{code}"}} {count}'
            )
        lines.extend(
            [
                "# HELP corebase_http_request_duration_seconds_sum Total HTTP latency by method.",
                "# TYPE corebase_http_request_duration_seconds_sum counter",
            ]
        )
        for method, total_s in sorted(_REQUEST_DURATION_SUM.items()):
            lines.append(
                f'corebase_http_request_duration_seconds_sum{{method="{method}"}} {total_s:.6f}'
            )
    return "\n".join(lines) + "\n"
