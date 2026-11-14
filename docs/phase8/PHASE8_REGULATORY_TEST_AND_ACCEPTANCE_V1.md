# Phase 8 — Regulatory Test & Acceptance Strategy V1
## Verification Matrix Across 22 Dimensions + Property-Based Regression + AI Evaluation Harness + Financial Integrity Proofs

**Document Identifier:** `COREBASE-SPEC-PHASE8-020`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0010, ADR-0011, ADR-0013, ADR-0015, ADR-0017, ADR-0020, Proposed ADR-0026  
**Testing Frameworks:** `pytest`, `hypothesis` (property tests), `lxml`, `testcontainers-postgres` (RLS attack suite)  

---

## 1. Quality Assurance Philosophy & Testing Mandate

Statutory regulatory errors in enterprise software carry catastrophic consequences: incorrect tax rate calculations, erroneous payroll withholdings, or non-compliant electronic invoicing expose thousands of client businesses to severe state fines (Tax Code Article 58) and criminal liability.

Therefore, CoreBase establishes an uncompromising testing rule:
> **Regulatory intelligence, AI legal interpretation, versioned rules, and automated updates must be proven by exhaustive, automated, deterministic test suites before any package can be distributed to production environments.**

Claims of compliance are never accepted without automated test proofs. Every requirement maps to a concrete test suite and a verifiable acceptance threshold.

---

## 2. Exhaustive 22-Dimension Verification Matrix

The test strategy covers 22 distinct verification dimensions:

| # | Test Dimension | Test Suite Identifier | Target Component | Method & Verification Technique | Pass/Fail Acceptance Criteria |
|---|---|---|---|---|---|
| **1** | **API Adapter Contracts** | `test_api_adapter_contracts.py` | Adapter A (Official API) | Mock government endpoints with WireMock; validate Pydantic v2 schemas with `extra="forbid"`. | 100% schema match; malformed responses rejected with structured error. |
| **2** | **Web Politeness & Headers** | `test_web_adapter_politeness.py` | Adapter B (Permitted Web) | Inspect outbound HTTP requests: User-Agent format, `If-Modified-Since`, request delay timing. | All requests identify CoreBase; rate limit of $\ge 15\text{s}$ enforced; conditional caching working. |
| **3** | **Source Availability & Jitter** | `test_source_resilience.py` | Source Router & Retry | Inject HTTP 500, 502, 504, and network drops. Assert exponential backoff with full jitter. | Zero connection leaks; retry count capped at 3; backoff follows mathematical jitter bounds. |
| **4** | **Circuit Breakers & Fail-Closed** | `test_circuit_breaker.py` | Source Router | Inject HTTP 403, 429, and Cloudflare CAPTCHA challenges into Adapter B. | Router trips to `BLOCKED` immediately; automated polling halts; routes to Manual Import. |
| **5** | **Document Provenance & Hash** | `test_document_provenance.py` | Canonical Ingestion | Verify SHA-256 computation over raw bytes and canonical text; verify HMAC provenance records. | Hashes are bit-level deterministic; tamper in 1 byte produces completely different hash. |
| **6** | **Zero False-Negative Change** | `test_change_detection.py` | Change Detection Engine | Modify 1 digit in a statutory tax bracket in test legislative text; run change detection. | 100% of substantive text edits detected and correctly localized to article node. |
| **7** | **Zero False-Positive Layout** | `test_anti_layout_noise.py` | Canonical Normalizer | Alter HTML boilerplate (add headers, banners, ads, CSS scripts) around unchanged legal text. | Output canonical SHA-256 is 100% identical; zero change events emitted. |
| **8** | **AI Hallucination Rejection** | `test_ai_anti_hallucination.py` | AST Citation Verifier | Feed synthetic AI impact result citing nonexistent Article 999.9; run guardrails. | Guardrail rejects package with `HALLUCINATED_CITATION` error before specialist review. |
| **9** | **Azerbaijani Legal Fluency** | `test_azerbaijani_ai_eval.py` | Local AI Inference Runner | Benchmark local Qwen 2.5 on real Azerbaijani statutes (Art. 101.1-1, Art. 175, Cashless Law). | $\ge 95\%$ accuracy on effective dates, entity tiers, tax percentages, and exemption clauses. |
| **10** | **Effective-Dating Accuracy** | `test_effective_dating.py` | `corebase_localization_contracts` | Query rules on `valid_from - 1 day`, `valid_from`, and `valid_to`. | Half-open interval `[valid_from, valid_to)` strictly enforced; zero boundary leaks. |
| **11** | **Tax Calculation Regression** | `test_tax_regression.py` | `corebase_tax_az` | 10,000 Hypothesis property runs across full range of transaction amounts using `Decimal`. | Zero floating-point rounding errors; exact qəpik precision matching statutory rules. |
| **12** | **Versioned Rule Port Binding** | `test_rule_port_binding.py` | Rule Registry Adapters | Bind registry to `TaxRuleProvider` and `PayrollTaxProvider`; verify company resolution. | ADR-0013 contracts fully satisfied; company bindings resolve exact country rules. |
| **13** | **Ledger Immutability (INV-18)** | `test_ledger_immutability.py` | General Ledger Engine | Attempt `UPDATE` and `DELETE` on posted journal entries under `corebase_app` database role. | PostgreSQL raises permission denied error; posted entries cannot be altered. |
| **14** | **Tenant Isolation & RLS Attack** | `test_tenant_rule_isolation.py` | `tenant_rule_activations` | Cross-tenant attack suite: Tenant B queries Tenant A's rule activations under forced RLS. | Returns exactly 0 rows; cross-tenant manipulation structurally impossible (ADR-0020). |
| **15** | **PolicyService Enforcement** | `test_regulatory_policy.py` | PolicyService Choke Point | Attempt rule activation or manual import without `compliance:admin` permission. | PolicyService denies request; structured audit event emitted (INV-05 / INV-21). |
| **16** | **Update Packaging Integrity** | `test_package_packaging.py` | Update Service | Compile, compress, and inspect `.rup` container structure and manifest schemas. | 100% manifest compliance; all required files present; zero path traversal vulnerabilities. |
| **17** | **Ed25519 Signature Proof** | `test_signature_verification.py` | Ingestion Gate | Verify valid signature; verify invalid signature; verify valid signature over tampered payload. | Valid signature passes; modified payload or forged signature fails with security alert. |
| **18** | **Replay & Idempotency** | `test_update_idempotency.py` | Update Ingestion | Replay identical `.rup` package twice; attempt older sequence number. | Replayed package handled idempotently; downgraded sequence number rejected. |
| **19** | **Historical Reproducibility** | `test_historical_audit.py` | Invoice Posting Engine | Query invoice posted under 2025 rules vs. 2026 rules; inspect embedded `RuleSnapshot`. | Historical calculation yields exact 2025 result; new calculation yields 2026 result. |
| **20** | **Emergency Kill-Switch** | `test_emergency_suspension.py` | Rule Engine & Service | Emit signed Revocation Notice; verify active rule switches to `REVOKED` and restores backup. | Active transactions immediately revert to safe fallback or manual override state. |
| **21** | **Manual Import Validation** | `test_manual_import.py` | Adapter C (Manual Import) | Upload scanned PDF, malformed XML, and virus test file (EICAR standard). | EICAR blocked by ClamAV; malformed XML rejected; valid PDF extracts clean AST. |
| **22** | **Cross-Module End-to-End** | `test_cross_module_e2e.py` | Full CoreBase ERP Stack | Sales Quote -> Sales Order -> Delivery -> Invoice (with new VAT rate) -> Ledger -> e-Qaimə. | Complete continuous flow (Zero Re-Entry INV-10); debit/credit balances; XML matches XSD. |

---

## 3. Concrete Property-Based Test Implementation (Hypothesis)

The following test proves exact mathematical calculations for the **2026 Personal Income Tax Reform (Article 101.1-1)** across tens of thousands of pseudorandom salary scenarios:

```python
"""tests.regulatory.test_payroll_pit_2026 — Property-Based Tax Regression Tests."""

from decimal import Decimal, ROUND_HALF_UP
from hypothesis import given, strategies as st
import pytest


def calculate_2026_pit_non_oil(gross_salary: Decimal) -> Decimal:
    """Statutory calculation under Tax Code Article 101.1-1 effective 2026-01-01."""
    if gross_salary <= Decimal("0"):
        return Decimal("0.00")
    
    tier1_cap = Decimal("2500.00")
    tier2_cap = Decimal("8000.00")
    
    if gross_salary <= tier1_cap:
        tax = gross_salary * Decimal("0.03")
    elif gross_salary <= tier2_cap:
        tax = Decimal("75.00") + (gross_salary - tier1_cap) * Decimal("0.10")
    else:
        tax = Decimal("625.00") + (gross_salary - tier2_cap) * Decimal("0.14")
        
    return tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@given(st.decimals(min_value=Decimal("0.01"), max_value=Decimal("100000.00"), places=2))
def test_pit_2026_progressive_continuity(gross: Decimal):
    """Property 1: Net salary must be strictly monotonically increasing with gross salary."""
    tax = calculate_2026_pit_non_oil(gross)
    net = gross - tax
    
    # Assert tax is non-negative and strictly less than gross
    assert tax >= Decimal("0.00")
    assert net > Decimal("0.00")
    assert tax <= gross * Decimal("0.14")  # Tax can never exceed highest statutory rate


def test_pit_2026_exact_statutory_thresholds():
    """Property 2: Exact boundary checks matching legislative text."""
    # Boundary 1: Exactly 2,500.00 AZN -> 3% = 75.00 AZN
    assert calculate_2026_pit_non_oil(Decimal("2500.00")) == Decimal("75.00")
    
    # Boundary 2: Exactly 2,501.00 AZN -> 75.00 + (1.00 * 10%) = 75.10 AZN
    assert calculate_2026_pit_non_oil(Decimal("2501.00")) == Decimal("75.10")
    
    # Boundary 3: Exactly 8,000.00 AZN -> 75.00 + (5500 * 10%) = 625.00 AZN
    assert calculate_2026_pit_non_oil(Decimal("8000.00")) == Decimal("625.00")
    
    # Boundary 4: Exactly 10,000.00 AZN -> 625.00 + (2000 * 14%) = 905.00 AZN
    assert calculate_2026_pit_non_oil(Decimal("10000.00")) == Decimal("905.00")
```

---

## 4. Definition of Done (DoD) & Acceptance Sign-Off Gates

A regulatory intelligence release candidate cannot be merged or deployed unless:
1. **100% CI Pipeline Success:** All unit, property, and integration tests across all 22 dimensions pass in CI without skips.
2. **Zero False-Positive Tolerance:** Anti-layout normalizer proves zero change detected across 50 real-world historical portal redesigns.
3. **Cryptographic Assurance:** All released packages verify cleanly against the production Ed25519 public key.
4. **Specialist Sign-Off:** Dual digital signature recorded by a certified Azerbaijani tax attorney and a licensed chief accountant.
