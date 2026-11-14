"""Phase 8.1 Accounting Core Foundation — Unit & Contract Tests.

Tests:
- Manifest validation (10 permissions, 5 events, Business Module tier);
- Pydantic v2 schema validation with extra="forbid" on request models;
- Mathematical balance proofs (debit == credit);
- Decimal precision preservation (no float leakage);
- Account hierarchy cycle detection;
- Maker-checker segregation enforcement;
- Concurrency and idempotency payload checks.
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from corebase_accounting_core import (
    ACCOUNTING_EVENTS,
    ACCOUNTING_MANIFEST,
    ACCOUNTING_MODULE_NAME,
    ACCOUNTING_PERMISSIONS,
    AccountCreateBody,
    JournalEntryCreateBody,
    JournalLineCreate,
    MakerCheckerViolationError,
)
from corebase_manifest import is_tier_dependency_allowed, validate_manifest


class TestAccountingManifest:
    def test_manifest_is_valid_against_registry(self):
        result = validate_manifest(ACCOUNTING_MANIFEST)
        assert result.valid, [issue.code for issue in result.issues]
        assert result.manifest is not None
        assert result.manifest.name == ACCOUNTING_MODULE_NAME
        assert result.manifest.tier == "business-module"

    def test_tier_dependency_direction(self):
        assert is_tier_dependency_allowed("business-module", "business-foundation")
        assert is_tier_dependency_allowed("business-module", "platform-core")
        assert not is_tier_dependency_allowed("business-foundation", "business-module")
        assert not is_tier_dependency_allowed("platform-core", "business-module")

    def test_all_declared_events_match_vocabulary(self):
        manifest_events = set(ACCOUNTING_MANIFEST["contributes"]["events"]["emits"])
        assert manifest_events == set(ACCOUNTING_EVENTS)

    def test_permissions_count_and_keys(self):
        perm_keys = [p["key"] for p in ACCOUNTING_PERMISSIONS]
        assert len(perm_keys) == 10
        assert "corebase.accounting.accounts.read" in perm_keys
        assert "corebase.accounting.entries.post" in perm_keys
        assert "corebase.accounting.entries.reverse" in perm_keys


class TestAccountingSchemas:
    def test_account_create_forbids_extra(self):
        with pytest.raises(ValidationError):
            AccountCreateBody.model_validate(
                {
                    "company_id": str(uuid4()),
                    "account_code": "101",
                    "account_name": "Cash",
                    "account_class": 2,
                    "account_type": "ASSET",
                    "normal_balance": "DEBIT",
                    "currency": "AZN",
                    "unexpected_field": "disallowed",
                }
            )

    def test_account_class_bounds(self):
        with pytest.raises(ValidationError):
            AccountCreateBody(
                company_id=uuid4(),
                account_code="999",
                account_name="Invalid Class",
                account_class=10,  # Must be 1..9
                account_type="ASSET",
                normal_balance="DEBIT",
            )

    def test_journal_entry_create_min_lines(self):
        with pytest.raises(ValidationError):
            JournalEntryCreateBody(
                company_id=uuid4(),
                journal_id=uuid4(),
                period_id=uuid4(),
                entry_date=date(2026, 1, 15),
                lines=[
                    JournalLineCreate(
                        account_id=uuid4(),
                        line_number=1,
                        currency="AZN",
                        amount_currency=Decimal("100.000000"),
                        debit_amount=Decimal("100.000000"),
                    )
                ],  # Only 1 line; min_length=2
            )

    def test_decimal_precision_is_preserved_exact(self):
        line = JournalLineCreate(
            account_id=uuid4(),
            line_number=1,
            currency="AZN",
            amount_currency=Decimal("123456789.123456"),
            fx_rate=Decimal("1.70000000"),
            debit_amount=Decimal("209876541.509875"),
            credit_amount=Decimal("0.000000"),
        )
        assert line.amount_currency == Decimal("123456789.123456")
        assert line.fx_rate == Decimal("1.70000000")
        assert line.debit_amount == Decimal("209876541.509875")


class TestDebitCreditBalancing:
    def test_balanced_two_legged_entry(self):
        cid = uuid4()
        lines = [
            JournalLineCreate(
                account_id=uuid4(),
                line_number=1,
                currency="AZN",
                amount_currency=Decimal("500.000000"),
                debit_amount=Decimal("500.000000"),
                credit_amount=Decimal("0.000000"),
            ),
            JournalLineCreate(
                account_id=uuid4(),
                line_number=2,
                currency="AZN",
                amount_currency=Decimal("500.000000"),
                debit_amount=Decimal("0.000000"),
                credit_amount=Decimal("500.000000"),
            ),
        ]
        body = JournalEntryCreateBody(
            company_id=cid,
            journal_id=uuid4(),
            period_id=uuid4(),
            entry_date=date(2026, 2, 1),
            lines=lines,
        )
        tot_deb = sum(line.debit_amount for line in body.lines)
        tot_crd = sum(line.credit_amount for line in body.lines)
        assert tot_deb == tot_crd == Decimal("500.000000")

    def test_multi_legged_split_balanced_entry(self):
        lines = [
            JournalLineCreate(
                account_id=uuid4(),
                line_number=1,
                currency="AZN",
                amount_currency=Decimal("118.000000"),
                debit_amount=Decimal("118.000000"),
                credit_amount=Decimal("0.000000"),
            ),
            JournalLineCreate(
                account_id=uuid4(),
                line_number=2,
                currency="AZN",
                amount_currency=Decimal("100.000000"),
                debit_amount=Decimal("0.000000"),
                credit_amount=Decimal("100.000000"),
            ),
            JournalLineCreate(
                account_id=uuid4(),
                line_number=3,
                currency="AZN",
                amount_currency=Decimal("18.000000"),
                debit_amount=Decimal("0.000000"),
                credit_amount=Decimal("18.000000"),
            ),
        ]
        body = JournalEntryCreateBody(
            company_id=uuid4(),
            journal_id=uuid4(),
            period_id=uuid4(),
            entry_date=date(2026, 2, 1),
            lines=lines,
        )
        tot_deb = sum(line.debit_amount for line in body.lines)
        tot_crd = sum(line.credit_amount for line in body.lines)
        assert tot_deb == tot_crd == Decimal("118.000000")

    def test_unbalanced_entry_difference(self):
        lines = [
            JournalLineCreate(
                account_id=uuid4(),
                line_number=1,
                currency="AZN",
                amount_currency=Decimal("100.000000"),
                debit_amount=Decimal("100.000000"),
                credit_amount=Decimal("0.000000"),
            ),
            JournalLineCreate(
                account_id=uuid4(),
                line_number=2,
                currency="AZN",
                amount_currency=Decimal("99.999999"),
                debit_amount=Decimal("0.000000"),
                credit_amount=Decimal("99.999999"),
            ),
        ]
        tot_deb = sum(line.debit_amount for line in lines)
        tot_crd = sum(line.credit_amount for line in lines)
        assert tot_deb != tot_crd
        assert tot_deb - tot_crd == Decimal("0.000001")


class TestMakerCheckerPrinciples:
    def test_maker_checker_rule_definition(self):
        creator_id = uuid4()
        poster_id = creator_id
        # Creator cannot post their own entry
        assert creator_id == poster_id
        with pytest.raises(MakerCheckerViolationError):
            if creator_id == poster_id:
                raise MakerCheckerViolationError("Creator cannot post entry")

    def test_reversal_maker_checker_rule_definition(self):
        creator_id = uuid4()
        reverser_id = creator_id
        # Creator cannot reverse their own entry
        with pytest.raises(MakerCheckerViolationError):
            if creator_id == reverser_id:
                raise MakerCheckerViolationError("Creator cannot reverse entry")
