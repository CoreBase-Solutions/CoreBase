# Phase 8 — Test & Acceptance Strategy V1

**Document Identifier:** `COREBASE-TEST-PHASE8-010`  
**Status:** PROPOSED — VERIFICATION & AUDIT STRATEGY  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing ADRs:** ADR-0015 (Invariant Test Suite), ADR-0017 (pytest / hypothesis / Testcontainers Postgres)  

---

## 1. Quality Assurance Philosophy: Proving Invariants, Not Assuming Them

Financial accounting systems cannot rely on naive unit tests that merely assert that code returns what it was programmed to return. CoreBase enforces an **independent, adversarial test strategy**:
1. **Property-Based Testing (Hypothesis):** Fuzzing thousands of arbitrary currency amounts, line splits, and exchange rates to prove that debit/credit equilibrium, rounding bounds, and non-negative constraints hold under all mathematical conditions.
2. **Real PostgreSQL with Enforced RLS:** All database tests execute against real PostgreSQL test instances using the non-owner application role (`corebase_app`). Tests passing on SQLite or mock databases are strictly prohibited.
3. **Adversarial Tenant-Isolation Attacks:** Dedicated test suites attempting cross-tenant injection, composite foreign key bypass, and unauthorized cross-company ledger reads.
4. **Independent Accounting Calculation Fixtures:** Test fixtures constructed from real-world Azerbaijani company tax audits, reviewed by certified accountants (CPA/DipIFR), rather than generated from the software's own formulas.

---

## 2. Multi-Layer Testing Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       MULTI-LAYER VERIFICATION GATES                        │
├───────────────────┬───────────────────────────────────┬─────────────────────┤
│ Test Level        │ Tooling & Framework               │ Failure Consequence │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 1. Boundary &     │ `tooling/python/boundary_check`   │ PR Build Blocked    │
│    Lint Gates     │ `ruff`, `mypy --strict`           │                     │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 2. Mathematical   │ `pytest` + `hypothesis`           │ PR Build Blocked    │
│    Properties     │ (Money, Rounding, Zero-Sum GL)    │                     │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 3. Database & RLS │ PostgreSQL Test Harness           │ CI Gate Blocked     │
│    Isolation      │ (`corebase_app` role, forced RLS) │                     │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 4. Statutory Tax  │ Historical Fixture Tests          │ Release Blocked     │
│    & Payroll      │ (2025 vs 2026 tax rate brackets)  │                     │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 5. e-Qaimə XML    │ Python `lxml` + STS Official XSD  │ Release Blocked     │
│    Validation     │ (Full field syntax validation)    │                     │
├───────────────────┼───────────────────────────────────┼─────────────────────┤
│ 6. End-to-End     │ Golden Flow Integration Tests     │ Deployment Blocked  │
│    Zero Re-Entry  │ (Sales Quote → Delivery → e-Qaimə)│                     │
└───────────────────┴───────────────────────────────────┴─────────────────────┘
```

---

## 3. Core Test Categories & Verification Specifications

### 3.1 Mathematical Property Tests (Hypothesis)

```python
# Conceptual Hypothesis Property Test for Double-Entry Equilibrium
from decimal import Decimal
from hypothesis import given, strategies as st
from corebase_contracts.money import Money


@given(
    st.lists(
        st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1000000.00"), places=2),
        min_size=1,
        max_size=20,
    ),
    st.decimals(min_value=Decimal("0.0001"), max_value=Decimal("10.0000"), places=6),
)
def test_journal_entry_balancing_property(amounts: list[Decimal], fx_rate: Decimal):
    """Proves that a split journal entry balances in both transaction and base currency."""
    total_debit = sum(amounts)
    # Distribute credit across multiple lines
    split_credits = distribute_amount(total_debit, len(amounts))

    assert sum(split_credits) == total_debit
    # Base currency conversion assertion
    base_debits = [quantize_to_minor(a * fx_rate) for a in amounts]
    base_credits = [quantize_to_minor(c * fx_rate) for c in split_credits]
    assert abs(sum(base_debits) - sum(base_credits)) <= len(
        amounts
    )  # Rounding penny allocation rule
```

### 3.2 Tenant Isolation & Relational Integrity Attack Suite (ADR-0020)
1. **Cross-Tenant Foreign Key Injection Attack:**
   - Setup: Tenant A creates Account `101`.
   - Action: Tenant B attempts to insert a Journal Line referencing Tenant A's `account_id` with Tenant B's `tenant_id`.
   - Expected Result: Database constraint violation on composite foreign key `(account_id, tenant_id)`.
2. **Cross-Tenant RLS Query Injection Attack:**
   - Setup: Tenant A posts a confidential payroll entry.
   - Action: Tenant B queries `accounting_entries` with raw SQL without setting `corebase.tenant_id`.
   - Expected Result: Zero rows returned; RLS fails closed (Invariant INV-03).

### 3.3 Fiscal Effective-Dating & Historical Reproducibility Tests (Invariant INV-22)
1. **2025 vs. 2026 Payroll Tax Boundary Test:**
   - Payrun Date: `2025-12-31` on gross salary of 5,000 AZN (non-oil/gas private sector).
   - Expected: PIT = **0.00 AZN** (under historical 7-year exemption up to 8,000 AZN).
   - Payrun Date: `2026-01-31` on gross salary of 5,000 AZN (non-oil/gas private sector).
   - Expected: PIT = **325.00 AZN** (Article 101.1-1 statutory rate: 75 AZN + 10% on excess over 2,500 AZN = $75 + 250 = 325.00\text{ AZN}$. Note: the 200 AZN basic exemption under Article 102.1.6 is strictly non-applicable because gross monthly income exceeds 2,500 AZN).
   - Payrun Date: `2026-01-31` on gross salary of 2,000 AZN (primary workplace, $\le 2500\text{ AZN}$).
   - Expected: PIT = **54.00 AZN** (Article 102.1.6 200 AZN basic deduction applies: $(2000 - 200) \times 3\% = 1800 \times 0.03 = 54.00\text{ AZN}$).
   - Assertion: Re-running 2025 payrun report today yields byte-identical historical results.

### 3.4 Cashless Settlements Law Hard-Stop Tests
1. **15,000 AZN Quota Breach Test:**
   - Company is a VAT-payer. Cash disbursement records total 14,500 AZN in the current calendar month.
   - User attempts to disburse 600 AZN in cash to a vendor.
   - Result: HTTP `403 Forbidden` (`CASHLESS_LIMIT_EXCEEDED`). Transaction rolled back.
2. **Cash Salary Disbursement Prohibition:**
   - User attempts to disburse employee salary via cash register.
   - Result: Hard block. Salaries must be disbursed via bank transfer.

### 3.5 e-Qaimə Schema & XML Validation Tests
1. **XSD Conformance Test:**
   - Every e-Qaimə document type (`EQ-01` to `EQ-09`) generated by `corebase_einvoice_az` is validated against the official State Tax Service XML schema definition using Python `lxml`.
   - Tests assert that invalid VÖEN formats (e.g. 9 digits instead of 10), invalid commodity codes, or negative quantities are rejected before reaching the signing phase.

---

## 4. Release-Blocking Validation Gates

Before Phase 8 can be merged to `main` or deployed to production, the continuous integration pipeline must satisfy the following zero-tolerance gates:

| Gate Identifier | Description | Passing Criteria |
|---|---|---|
| **GATE-01** | Python Strict Type & Boundary Check | `mypy --strict` passes with 0 errors; `boundary_check` confirms 0 illegal imports between Core and Packs. |
| **GATE-02** | Invariant Test Suite (INV-01 to INV-22) | 100% pass rate across all mapped architectural invariants. |
| **GATE-03** | PostgreSQL RLS Cross-Tenant Attack Suite | All cross-tenant insert, select, update, and delete attack vectors denied. |
| **GATE-04** | Immutability Verification Gate | Automated test proves `UPDATE` and `DELETE` on posted entries fail with SQL permission errors. |
| **GATE-05** | Double-Entry Mathematical Fuzzing | 10,000 Hypothesis property runs without a single unbalanced or orphaned journal line. |
| **GATE-06** | e-Qaimə XSD Compliance Gate | 100% of statutory document test fixtures pass official STS XML schema validation. |
| **GATE-07** | Independent CPA Sign-off | Formal written approval of calculation matrices by a qualified Azerbaijani accounting specialist. |
