"""Delivery-time endpoint gate — the runtime half of the canonical SSRF
policy (§6/§7 of the remediation contract; INV-11 composition).

The Platform Core owns the PARSED/CANONICAL policy
(``corebase_core.endpoint_security`` — URL parsing, IP-literal semantics,
metadata refusal; deliberately networking-free). THIS module owns the DNS
half: at delivery time — immediately before every HTTP side effect — the
endpoint is re-parsed, re-validated, and RESOLVED: ALL returned A/AAAA
addresses are evaluated, and if ANY resolved destination is forbidden the
delivery is refused with NO connection (mixed public+private results FAIL
CLOSED; resolution failure is a controlled refusal, never a crash and
never a silent permit — delivery can never proceed on a name that cannot
be resolved safely).

Registration-time validation alone is NOT sufficient against DNS
rebinding (§7): a hostname that resolved public at registration could
resolve private at delivery. The gate therefore re-runs the ENTIRE policy
plus resolution on EVERY delivery attempt. Residual seam (stated
honestly): the HTTP client performs its own resolution AFTER this gate;
a resolver flipping between gate and connect is not pinned out (§7's
documented LOW residual — practical private-network access paths through
literals, non-canonical spellings, private-resolving names, and metadata
are all closed; redirects are never followed).
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any

from corebase_core import EndpointSecurityError, Settings, forbidden_address, parse_endpoint

__all__ = ["is_safe_delivery_endpoint", "is_safe_delivery_endpoint_async"]


def _evaluate_addrinfos(infos: list[tuple[Any, ...]]) -> None:
    if not infos:
        raise EndpointSecurityError("endpoint host resolved to no addresses")
    seen: set[str] = set()
    for info in infos:
        raw = str(info[4][0])
        if raw in seen:
            continue
        seen.add(raw)
        if forbidden_address(ipaddress.ip_address(raw)):
            raise EndpointSecurityError(
                "endpoint host resolves to a private/forbidden network address"
            )


def _reject_if_resolves_forbidden(host: str) -> None:
    """Resolve the hostname and refuse if ANY address is forbidden (§6).

    ALL A/AAAA results are evaluated with the ONE canonical address-class
    predicate (``corebase_core.endpoint_security._forbidden_address`` —
    metadata, IPv4-mapped/translated unwrapping included); mixed
    public+private FAILS CLOSED; duplicates are evaluated once. Resolution
    failure and empty results are controlled refusals — never crashes,
    never silent permits.
    """
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise EndpointSecurityError(
            f"endpoint host could not be safely resolved: {type(exc).__name__}"
        ) from exc
    _evaluate_addrinfos(infos)


async def _reject_if_resolves_forbidden_async(host: str) -> None:
    """Non-blocking DNS resolution offloaded to worker thread (FINDING-03)."""
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise EndpointSecurityError(
            f"endpoint host could not be safely resolved: {type(exc).__name__}"
        ) from exc
    _evaluate_addrinfos(infos)


def is_safe_delivery_endpoint(url: str, *, settings: Settings) -> bool:
    """Delivery-time policy (§6/§7): re-parse + re-validate + RESOLVE
    immediately before the network side effect.

    False ⇒ the dispatcher must NOT perform HTTP for this endpoint (it
    records a controlled failed attempt instead). With the private-network
    flag explicitly enabled (development posture) resolution is skipped:
    the flag admits private destinations by design.
    """
    try:
        _scheme, host = parse_endpoint(url, settings=settings)
        if not settings.webhook_allow_private_networks:
            # An IP LITERAL is its own resolution — the literal was already
            # validated canonically by the core policy; resolving it would
            # be a resolver round-trip that can only reintroduce
            # differential risk, not remove it.
            try:
                ipaddress.ip_address(host)
            except ValueError:
                _reject_if_resolves_forbidden(host)
    except EndpointSecurityError:
        return False
    return True


async def is_safe_delivery_endpoint_async(url: str, *, settings: Settings) -> bool:
    """Asynchronous delivery-time policy: non-blocking DNS resolution via
    threadpool (FINDING-03)."""
    try:
        _scheme, host = parse_endpoint(url, settings=settings)
        if not settings.webhook_allow_private_networks:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                await _reject_if_resolves_forbidden_async(host)
    except EndpointSecurityError:
        return False
    return True
