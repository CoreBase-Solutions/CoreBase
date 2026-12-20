"""Standalone entrypoint for the CoreBase PostgreSQL transactional outbox worker."""

from __future__ import annotations

import asyncio
import logging

from corebase.core.config import get_settings, validate_production_settings
from corebase.core.db import configure_windows_event_loop, dispose_engines
from corebase.core.worker import default_handlers, worker_loop


async def _run_worker() -> None:
    try:
        await worker_loop(default_handlers())
    finally:
        await dispose_engines()


def main() -> None:
    configure_windows_event_loop()
    cfg = get_settings()
    logging.basicConfig(level=cfg.log_level.upper())
    validate_production_settings(cfg)
    asyncio.run(_run_worker())


if __name__ == "__main__":
    main()
