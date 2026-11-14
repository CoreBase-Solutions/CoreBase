"""CoreBase Platform Core HTTP API (ADR-0006, Phase 1)."""

from .app import app, create_app

__all__ = ["app", "create_app"]
