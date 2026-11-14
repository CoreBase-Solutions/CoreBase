"""Delivery-time DNS gate — permanent regression matrix (runtime half).

Deterministic (resolver monkeypatched — no public DNS, §11): a
private-resolving hostname, a mixed public+private result, and an
unresolvable name are ALL controlled refusals at delivery; the explicit
private-network flag admits private destinations (development posture)
and performs NO resolution. IP literals never touch the resolver.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from corebase_core.settings import Settings
from corebase_integration_runtime.endpoint_delivery import (
    is_safe_delivery_endpoint,
    is_safe_delivery_endpoint_async,
)

DEFAULT_SETTINGS = Settings(
    database_url="postgresql://u:p@h/db",
    database_migrator_url="postgresql://u:p@h/db",
    env="test",
)


def _flagged() -> Settings:
    return DEFAULT_SETTINGS.model_copy(update={"webhook_allow_private_networks": True})


def _fake_resolver(table: dict[str, list[str]], calls: list[str]) -> Any:
    import socket

    def _getaddrinfo(host: str, *args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        calls.append(host)
        if host not in table:
            raise socket.gaierror(-2, "Name or service not known")
        return [(socket.AF_INET, None, None, None, (ip, 0)) for ip in table[host]]

    return _getaddrinfo


def test_private_resolving_hostname_refused_at_delivery(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"private.example": ["93.184.216.34", "10.0.0.9"]}, calls),
    )
    assert not is_safe_delivery_endpoint("https://private.example/h", settings=DEFAULT_SETTINGS)


def test_mixed_public_private_dns_fails_closed(monkeypatch: Any) -> None:
    """A public IP plus a private IP must FAIL CLOSED (any-address rule)."""
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"mixed.example": ["93.184.216.34", "192.168.0.9"]}, calls),
    )
    assert not is_safe_delivery_endpoint("https://mixed.example/h", settings=DEFAULT_SETTINGS)


def test_public_resolving_hostname_delivers(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver(
            {"public.example": ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]}, calls
        ),
    )
    assert is_safe_delivery_endpoint("https://public.example/h", settings=DEFAULT_SETTINGS)


def test_unresolvable_hostname_is_controlled_refusal_at_delivery(monkeypatch: Any) -> None:
    """DNS failure is a controlled refusal (no crash, no delivery) — never a
    silent permit: delivery-time is the last security decision."""
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({}, calls),
    )
    assert not is_safe_delivery_endpoint("https://consumer.example/h", settings=DEFAULT_SETTINGS)


def test_flag_on_skips_resolution(monkeypatch: Any) -> None:
    """The explicit private-network flag admits private destinations at
    delivery (development posture) and performs NO resolution."""
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"consumer.example": ["10.0.0.9"]}, calls),
    )
    assert is_safe_delivery_endpoint("https://consumer.example/h", settings=_flagged())
    assert calls == []


def test_ip_literal_never_triggers_resolution(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"1.2.3.4": ["1.2.3.4"]}, calls),
    )
    assert is_safe_delivery_endpoint("https://1.2.3.4/h", settings=DEFAULT_SETTINGS)
    assert calls == []


def test_async_private_resolving_hostname_refused(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"private.example": ["10.0.0.1", "192.168.1.1"]}, calls),
    )

    async def _run() -> None:
        safe = await is_safe_delivery_endpoint_async(
            "https://private.example/h", settings=DEFAULT_SETTINGS
        )
        assert not safe

    asyncio.run(_run())


def test_async_loopback_and_link_local_refused(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver(
            {"loopback.test": ["127.0.0.1"], "linklocal.test": ["169.254.169.254"]}, calls
        ),
    )

    async def _run() -> None:
        assert not await is_safe_delivery_endpoint_async(
            "https://loopback.test/h", settings=DEFAULT_SETTINGS
        )
        assert not await is_safe_delivery_endpoint_async(
            "https://linklocal.test/h", settings=DEFAULT_SETTINGS
        )
        # Direct literals
        assert not await is_safe_delivery_endpoint_async(
            "https://127.0.0.1/h", settings=DEFAULT_SETTINGS
        )
        assert not await is_safe_delivery_endpoint_async(
            "https://169.254.169.254/latest", settings=DEFAULT_SETTINGS
        )

    asyncio.run(_run())


def test_async_mixed_public_private_dns_rebinding_refused(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({"rebind.example": ["93.184.216.34", "10.0.0.5"]}, calls),
    )

    async def _run() -> None:
        safe = await is_safe_delivery_endpoint_async(
            "https://rebind.example/h", settings=DEFAULT_SETTINGS
        )
        assert not safe

    asyncio.run(_run())


def test_async_public_ipv4_and_ipv6_delivers(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver(
            {"public.example": ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]}, calls
        ),
    )

    async def _run() -> None:
        safe = await is_safe_delivery_endpoint_async(
            "https://public.example/h", settings=DEFAULT_SETTINGS
        )
        assert safe

    asyncio.run(_run())


def test_async_unresolvable_hostname_refused(monkeypatch: Any) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _fake_resolver({}, calls),
    )

    async def _run() -> None:
        safe = await is_safe_delivery_endpoint_async(
            "https://nxdomain.example/h", settings=DEFAULT_SETTINGS
        )
        assert not safe

    asyncio.run(_run())


def test_async_event_loop_responsiveness_during_dns(monkeypatch: Any) -> None:
    """Proves that a slow DNS resolution offloaded to thread does not block
    the main asyncio event loop thread."""

    def _slow_resolver(host: str, *args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        import socket

        time.sleep(0.08)  # Synchronous sleep in the worker thread
        return [(socket.AF_INET, None, None, None, ("93.184.216.34", 0))]

    monkeypatch.setattr(
        "corebase_integration_runtime.endpoint_delivery.socket.getaddrinfo",
        _slow_resolver,
    )

    async def _run() -> None:
        loop_ticks = 0

        async def _ticker():
            nonlocal loop_ticks
            for _ in range(5):
                await asyncio.sleep(0.01)
                loop_ticks += 1

        ticker_task = asyncio.create_task(_ticker())
        safe = await is_safe_delivery_endpoint_async(
            "https://slow-dns.example/h", settings=DEFAULT_SETTINGS
        )
        await ticker_task

        assert safe
        assert loop_ticks >= 3, f"Event loop was blocked by DNS! Only {loop_ticks} ticks occurred."

    asyncio.run(_run())
