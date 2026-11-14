"""Platform seam tests — ADR-0004 §6.2/§6.4.

The seam is the single sanctioned import surface for future business modules
and packs. These tests prove:
- the seam re-exports the full corebase_contracts public surface (no drift);
- the seam stays contract-only: it adds no behavior and grants no authorization
  (God-Core prevention, INV-21 discovery≠authorization).
"""

import corebase_platform as seam
from corebase_contracts import money as contracts_money


class TestSurfaceCompleteness:
    """The seam must track corebase_contracts' public surface exactly."""

    def test_seam_exports_everything_contracts_exports(self):
        contracts_public = set(contracts_money.__all__) | {
            "Actor",
            "ActorType",
            "TenantContext",
            "require_tenant_id",
            "DeliverySemantics",
            "EventEnvelope",
            "EventName",
            "make_envelope",
        }
        missing = contracts_public - set(seam.__all__)
        assert not missing, f"seam lags behind corebase_contracts: {sorted(missing)}"

    def test_quantize_minor_is_on_the_seam(self):
        """Rounding-mode helper is part of the money contract surface."""
        from decimal import Decimal

        assert seam.quantize_minor(Decimal("1.4"), "floor") == 1
        assert seam.quantize_minor(Decimal("1.5"), "ceil") == 2

    def test_seam_names_resolve(self):
        for name in seam.__all__:
            assert getattr(seam, name) is not None, name


class TestSeamPurity:
    """Phase 0 seam: contract re-exports only — no behavior, no authorization."""

    def test_seam_does_not_define_authorization(self):
        # INV-21: the seam must never grow a second authorization path.
        for forbidden in ("can", "check", "authorize", "policy", "PolicyService"):
            assert not hasattr(seam, forbidden), forbidden

    def test_seam_exports_only_contract_kinds(self):
        # No port implementations, no runtime, no IO primitives belong here.
        for forbidden in ("run", "start", "connect", "execute", "send", "dispatch"):
            assert not hasattr(seam, forbidden), forbidden
