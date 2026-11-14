"""@corebase/localization-contracts Python implementation — ADR-0013, §11.3.

Localization port skeletons + effective-dating convention (§19.4). The
framework exists before the first pack; the AZ pack is its first *consumer*
(Phase 6), never its co-designer. All ports are optional per country and
implemented by country packs — country-specific logic NEVER enters the core
(INV-02, INV-07).

Acceptance test (ADR-0013): adding country pack N+1 requires zero Platform
Core changes and zero changes to pack N — proven by invariant tests.
"""

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from .effective_dating import (
    EffectiveDatedRule,
    EffectiveDatingError,
    EffectiveInterval,
    ResolutionContext,
    resolve_rule,
)


class LocalizationPortError(ValueError):
    """Raised when a port contract is violated by an implementation."""


class RuleSnapshot(BaseModel):
    """Document rule snapshot — INV-22: history is never silently re-interpreted.

    Documents snapshot the resolved rule (id + version + effective interval)
    at posting time; later rule changes never alter the snapshot.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: str = Field(min_length=1)
    rule_version: int = Field(ge=1)
    payload: dict[str, Any]
    country_pack: str = Field(min_length=1)


class CompanyBinding(BaseModel):
    """Company-level country-pack binding — ADR-0008 §11.2.

    Each legal company binds exactly one primary country pack (plus optional
    secondary profiles for defined domains). User locale stays user-level.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    company_id: str = Field(min_length=1)
    primary_country_pack: str = Field(min_length=1)
    secondary_profiles: dict[str, str] = {}


@runtime_checkable
class TaxRuleProvider(Protocol):
    """VAT/GST/sales tax rates & regimes, withholding rules — effective-dated."""

    def tax_rules(
        self, company: CompanyBinding, at: EffectiveInterval
    ) -> list[EffectiveDatedRule]: ...


@runtime_checkable
class ChartOfAccountsTemplate(Protocol):
    """CoA structure + account mapping hints."""

    def template(self, company: CompanyBinding) -> dict[str, Any]: ...


@runtime_checkable
class FiscalCalendarProvider(Protocol):
    """Fiscal periods, holidays, closing rules."""

    def fiscal_calendar(self, company: CompanyBinding) -> dict[str, Any]: ...


@runtime_checkable
class StatutoryReportProvider(Protocol):
    """Statutory report formats & generation."""

    def reports(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class EDocumentProvider(Protocol):
    """E-invoicing / e-document formats & exchange."""

    def document_formats(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class GovReportingProvider(Protocol):
    """Government reporting interfaces (INV-07: official-docs-only sources)."""

    def gov_interfaces(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class DigitalSignatureProvider(Protocol):
    """Signature/certificate handling."""

    def signature_profile(self, company: CompanyBinding) -> dict[str, Any]: ...


@runtime_checkable
class BankingProvider(Protocol):
    """Bank statement/account integration."""

    def bank_profiles(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class PaymentProvider(Protocol):
    """Country payment rails."""

    def payment_rails(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class PayrollTaxProvider(Protocol):
    """Income tax, social contributions."""

    def payroll_tax_rules(
        self, company: CompanyBinding, at: EffectiveInterval
    ) -> list[EffectiveDatedRule]: ...


@runtime_checkable
class IdentityFormatProvider(Protocol):
    """ID formats/validators."""

    def identity_formats(self, company: CompanyBinding) -> dict[str, str]: ...


@runtime_checkable
class AddressFormatProvider(Protocol):
    """Address shapes/validators."""

    def address_format(self, company: CompanyBinding) -> dict[str, Any]: ...


@runtime_checkable
class LegalDocumentProvider(Protocol):
    """Legal document templates."""

    def templates(self, company: CompanyBinding) -> list[str]: ...


@runtime_checkable
class ComplianceRuleProvider(Protocol):
    """Country compliance checks."""

    def compliance_rules(self, company: CompanyBinding) -> list[str]: ...


#: The full ADR-0013 port surface a country pack MAY implement (all optional).
LOCALIZATION_PORTS: tuple[str, ...] = (
    "TaxRuleProvider",
    "ChartOfAccountsTemplate",
    "FiscalCalendarProvider",
    "StatutoryReportProvider",
    "EDocumentProvider",
    "GovReportingProvider",
    "DigitalSignatureProvider",
    "BankingProvider",
    "PaymentProvider",
    "PayrollTaxProvider",
    "IdentityFormatProvider",
    "AddressFormatProvider",
    "LegalDocumentProvider",
    "ComplianceRuleProvider",
)


def snapshot_from_rule(rule: EffectiveDatedRule, country_pack: str) -> RuleSnapshot:
    """Build a document rule snapshot from a resolved rule (INV-22)."""
    return RuleSnapshot(
        rule_id=rule.rule_id,
        rule_version=rule.version,
        payload=rule.payload,
        country_pack=country_pack,
    )


__all__ = [
    "LOCALIZATION_PORTS",
    "AddressFormatProvider",
    "BankingProvider",
    "ChartOfAccountsTemplate",
    "CompanyBinding",
    "ComplianceRuleProvider",
    "DigitalSignatureProvider",
    "EDocumentProvider",
    "EffectiveDatedRule",
    "EffectiveDatingError",
    "EffectiveInterval",
    "FiscalCalendarProvider",
    "GovReportingProvider",
    "IdentityFormatProvider",
    "LegalDocumentProvider",
    "LocalizationPortError",
    "PaymentProvider",
    "PayrollTaxProvider",
    "ResolutionContext",
    "RuleSnapshot",
    "StatutoryReportProvider",
    "TaxRuleProvider",
    "resolve_rule",
    "snapshot_from_rule",
]
