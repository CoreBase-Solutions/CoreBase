"""Standalone entrypoint for the CoreBase PostgreSQL transactional outbox worker."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys

from corebase.core.config import get_settings, validate_production_settings
from corebase.core.db import configure_windows_event_loop, dispose_engines
from corebase.core.worker import default_handlers, worker_loop


async def _run_worker() -> None:
    stop_event = asyncio.Event()
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop_event.set)
    try:
        await worker_loop(default_handlers(), stop_event=stop_event)
    finally:
        await dispose_engines()


def main() -> None:
    configure_windows_event_loop()
    cfg = get_settings()
    logging.basicConfig(level=cfg.log_level.upper())
    validate_production_settings(cfg)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_run_worker())


if __name__ == "__main__":
    main()
