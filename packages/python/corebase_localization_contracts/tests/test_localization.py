"""Localization contract tests — ADR-0013 framework-first, INV-22 effective dating."""

from datetime import date

import pytest
from pydantic import ValidationError

from corebase_localization_contracts import (
    LOCALIZATION_PORTS,
    CompanyBinding,
    EffectiveDatedRule,
    EffectiveDatingError,
    EffectiveInterval,
    ResolutionContext,
    TaxRuleProvider,
    resolve_rule,
    snapshot_from_rule,
)


class TestPortSurface:
    def test_all_adr0013_ports_exist(self):
        # ADR-0013 lists 14 ports (§11.3 table); CompanyBinding is a data type, not a port.
        assert len(LOCALIZATION_PORTS) == 14
        assert "TaxRuleProvider" in LOCALIZATION_PORTS
        assert "ComplianceRuleProvider" in LOCALIZATION_PORTS

    def test_ports_are_protocol_implementable_by_a_pack(self):
        """A country pack implements ports without any core change (ADR-0013)."""

        class AzTaxRules:  # fixture pack port implementation — no core imports
            def tax_rules(self, company: CompanyBinding, at: EffectiveInterval) -> list:
                return []

        binding = CompanyBinding(company_id="co-1", primary_country_pack="corebase.localization.az")
        assert isinstance(AzTaxRules(), TaxRuleProvider)
        assert AzTaxRules().tax_rules(binding, EffectiveInterval(valid_from=date(2026, 1, 1))) == []


class TestEffectiveDating:
    def rule(self, version: int, frm: date, to: date | None) -> EffectiveDatedRule:
        return EffectiveDatedRule(
            rule_id="az.vat.standard",
            version=version,
            interval=EffectiveInterval(valid_from=frm, valid_to=to),
            payload={"rate_bp": 1800},
        )

    def test_resolves_version_effective_at_document_date(self):
        rules = [
            self.rule(1, date(2020, 1, 1), date(2026, 1, 1)),
            self.rule(2, date(2026, 1, 1), None),
        ]
        resolved = resolve_rule(rules, "az.vat.standard", ResolutionContext(at=date(2026, 9, 18)))
        assert resolved.version == 2

    def test_historical_documents_resolve_old_version(self):
        rules = [
            self.rule(1, date(2020, 1, 1), date(2026, 1, 1)),
            self.rule(2, date(2026, 1, 1), None),
        ]
        resolved = resolve_rule(rules, "az.vat.standard", ResolutionContext(at=date(2025, 6, 1)))
        assert resolved.version == 1

    def test_fails_closed_when_no_version_covers_date(self):
        rules = [self.rule(1, date(2026, 1, 1), None)]
        with pytest.raises(EffectiveDatingError):
            resolve_rule(rules, "az.vat.standard", ResolutionContext(at=date(2025, 6, 1)))

    def test_fails_closed_on_overlapping_versions(self):
        rules = [
            self.rule(1, date(2026, 1, 1), None),
            self.rule(2, date(2026, 6, 1), None),
        ]
        with pytest.raises(EffectiveDatingError, match="overlapping"):
            resolve_rule(rules, "az.vat.standard", ResolutionContext(at=date(2026, 9, 18)))

    def test_invalid_interval_rejected(self):
        with pytest.raises(ValidationError):
            EffectiveInterval(valid_from=date(2026, 1, 2), valid_to=date(2026, 1, 1))

    def test_half_open_interval_boundaries(self):
        interval = EffectiveInterval(valid_from=date(2026, 1, 1), valid_to=date(2027, 1, 1))
        assert interval.contains(date(2026, 1, 1))
        assert interval.contains(date(2026, 12, 31))
        assert not interval.contains(date(2027, 1, 1))


class TestRuleSnapshots:
    def test_documents_snapshot_the_rules_applied(self):
        rule = EffectiveDatedRule(
            rule_id="az.vat.standard",
            version=2,
            interval=EffectiveInterval(valid_from=date(2026, 1, 1)),
            payload={"rate_bp": 1800},
        )
        snapshot = snapshot_from_rule(rule, "corebase.localization.az")
        assert snapshot.rule_version == 2
        assert snapshot.country_pack == "corebase.localization.az"
        # INV-22: the snapshot is frozen history; mutating it is impossible.
        with pytest.raises(ValidationError):
            snapshot.rule_version = 3  # type: ignore[misc]

    def test_company_binding_requires_primary_pack(self):
        with pytest.raises(ValidationError):
            CompanyBinding(company_id="co-1")  # type: ignore[call-arg]
