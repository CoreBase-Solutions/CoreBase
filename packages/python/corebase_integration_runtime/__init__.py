"""CoreBase Integration Runtime — Phase 6 (§30 "5 — Inventory + Integration
platform v1" row, executed per ADR-0022).

The DELIVERY half of Integration platform v1: an HTTP webhook dispatcher
that consumes the platform's transactional outbox (ADR-0005/§17.4 "filtered
event delivery over the outbox plane") and delivers subscribed events to
tenant-registered HTTPS endpoints with HMAC-SHA256 signing (§18.2),
at-least-once semantics, retries with backoff, and a durable delivery log.

Why a separate module-tier package (INV-11): the boundary checker bans
network-client imports from ALL core packages — the Platform Core owns the
subscription REGISTRY (``corebase_core.webhooks``), and the network
transport lives here where the ban does not apply. The runtime holds no
routes and no tables; it reads the registry through the same RLS-scoped
tenant sessions the §56 worker doctrine prescribes, and appends delivery
records through the Core service surface.

Exit criterion (§30): "external webhook consumer passes delivery/retry/
signature tests" — proven in ``pg_test_harness`` against a real local HTTP
server. No AI, no provider coupling, deterministic behavior.
"""

from .dispatcher import WebhookDispatcher

__version__ = "0.1.0"

__all__ = ["WebhookDispatcher"]
