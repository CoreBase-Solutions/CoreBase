"""Invariant suite — ADR-0015 release gate (INV-01..22 proofs and registry)."""

from .registry import (
    DEFERRED_BY_ARCHITECTURE,
    ENFORCED,
    REGISTRY,
    STRUCTURALLY_SCAFFOLDED,
    Invariant,
    all_enforced,
    by_id,
)

__all__ = [
    "DEFERRED_BY_ARCHITECTURE",
    "ENFORCED",
    "REGISTRY",
    "STRUCTURALLY_SCAFFOLDED",
    "Invariant",
    "all_enforced",
    "by_id",
]
