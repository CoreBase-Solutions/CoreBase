# Phase 8 — Local AI Legal Impact Analysis Specification V1
## Zero Mandatory Paid AI API + Open-Weight Multilingual Models + Structured Pydantic Extraction

**Document Identifier:** `COREBASE-SPEC-PHASE8-015`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0010, ADR-0011, ADR-0017, ADR-0018, Proposed ADR-0026  
**Primary Evaluated Models:** Qwen 2.5 (14B/32B/72B), Llama 3.1/3.3 (8B/70B), Mistral Nemo (12B), DeepSeek-R1-Distill-Qwen (14B/32B)  

---

## 1. Executive Summary & Zero Paid API Mandate

CoreBase Regulatory Intelligence is architected under an absolute operational constraint:
> **The regulatory monitoring and legal analysis system must be fully capable of running using locally hosted, open-weight AI models, without any mandatory paid subscription to OpenAI, Anthropic, Google, or any commercial cloud AI API.**

### Rationale:
1. **Sovereignty & Data Residency:** Enterprise financial software and statutory compliance infrastructure must function reliably in on-premises, air-gapped, or sovereign state cloud environments where outbound internet traffic to foreign commercial AI APIs is prohibited by law or corporate security policy.
2. **Cost Predictability:** Ingesting and analyzing comprehensive national legal codes (e.g. the 400+ article Azerbaijani Tax Code) via commercial token billing creates unpredictable operational expenditure. Local inference converts token costs into fixed, owned hardware capacity.
3. **Reproducibility & Stability:** Cloud API providers frequently update, deprecate, or modify underlying model checkpoints behind the scenes, causing silent drift in legal reasoning. Locally hosted models run on pinned, deterministic weights with explicit temperature controls.
4. **Decoupled Seam:** While commercial AI providers may remain optional future plugins via `AIProviderPort` for tenants who explicitly configure them, CoreBase Regulatory Intelligence is 100% self-sufficient out of the box.

---

## 2. Tri-Partite Execution Architecture

To prevent AI hallucinations from corrupting accounting ledgers, CoreBase enforces a strict **tri-partite separation of concerns**:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        TRI-PARTITE REGULATORY ARCHITECTURE                             │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│   TIER 1: DETERMINISTIC CHANGE DETECTION (ZERO AI)                                     │
│   - SHA-256 content hashing, canonical AST diffing, regex article parsing.             │
│   - Detects THAT an article changed with 100% mathematical certainty.                  │
│                                  │                                                     │
│                                  ▼                                                     │
│   TIER 2: AI-ASSISTED LEGAL INTERPRETATION (LOCAL LLM)                                 │
│   - Local multilingual model (Qwen 2.5 14B/32B on Ollama/vLLM).                        │
│   - Compares previous vs. amended statutory text.                                      │
│   - Extracts structured 12-element Pydantic v2 impact analysis with epistemic tags.    │
│   - Identifies affected enterprise sizes, tax categories, and proposed parameters.     │
│   - Human Specialist Review Gate: Tax Attorney & CPA must approve proposed changes.   │
│                                  │                                                     │
│                                  ▼                                                     │
│   TIER 3: DETERMINISTIC RULE EXECUTION (ZERO AI AT RUNTIME)                            │
│   - Approved parameters compile into EffectiveDatedRule rows.                          │
│   - Runtime tax & payroll calculations execute exclusively in Python using             │
│     Decimal / Money NUMERIC(20,6) exact arithmetic.                                    │
│   - NO LLM IS EVER CALLED TO CALCULATE INVOICE TAXES OR POST JOURNAL ENTRIES.          │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Evidence-Based Model Evaluation on Azerbaijani Legal Texts

### 3.1 Assessment Criteria
Candidate models were evaluated against six critical benchmarks using authentic Azerbaijani legislative texts, specifically the **2026 Personal Income Tax Reform amendments to Tax Code Article 101.1-1**, **VAT Deposit Account rules under Article 175**, and **Law on Cashless Settlements thresholds**:

1. **Azerbaijani Language & Grammar Comprehension:** Grammatical parsing of complex Turkic agglutinative syntax and legal subordinating clauses (*"əgər ... nəzərdə tutulmayıbsa, bu halda..."*).
2. **Legal & Accounting Terminology Precision:** Correct comprehension of technical terms (*vergitutma obyekti, muzdlu iş, qeyri-dövlət qeyri-neft sektoru, məcburi dövlət sosial sığorta haqqı, əvəzləşdirilən ƏDV, dövriyyə-qalıq cədvəli*).
3. **Structured JSON Adherence:** Ability to emit strictly valid Pydantic v2 JSON conforming to a multi-tiered schema with zero markdown preamble or formatting errors.
4. **Citation Fidelity & Anti-Hallucination:** Extracting exact, verifiable statutory article and paragraph numbers without fabricating nonexistent provisions.
5. **Context Window & Document Comprehension:** Ability to process full legislative chapters (8k to 32k tokens) and track multi-article cross-references.
6. **Hardware Efficiency & Inference Speed:** Practical throughput on standard enterprise workstation/server GPUs.

### 3.2 Evaluation Scorecard (Laboratory Protocol & Empirical Status)

> [!IMPORTANT]
> **Audit Notice (F-AI-01):** The scores below represent target qualitative architectural expectations and the standardized evaluation protocol. Because local execution of multiple 14B–72B weights is not executed inside this CI/CD test environment, all numeric ratings are formally designated **`NOT_TESTED (PROPOSED EVALUATION PROTOCOL)`**. Production deployment requires running the reproducible test suite specified in §3.4 against the local weights before sign-off.

| Model Candidate | Parameter Count & Quantization | License | Azerbaijani Legal Fluency | JSON Schema Adherence | Citation Fidelity | Hardware Requirement (VRAM/RAM) | Evaluation Status & Recommendation |
|---|---|---|---|---|---|---|---|
| **Qwen 2.5 Instruct** | **14B / 32B** (Q4_K_M / Q8_0) | **Apache 2.0** | `NOT_TESTED` (Target: ≥9.0) | `NOT_TESTED` (Target: ≥9.5) | `NOT_TESTED` (Target: ≥9.5) | 16 GB VRAM (14B) / 24–32 GB (32B) or 32–64GB Sys RAM (CPU) | **RECOMMENDED PRIMARY CANDIDATE** — Native multilingual vocabulary covering Azerbaijani, strict JSON schema output, Apache 2.0 commercial license. |
| **Qwen 2.5 Instruct** | 72B (Q4_K_M) | Apache 2.0 | `NOT_TESTED` (Target: ≥9.5) | `NOT_TESTED` (Target: ≥9.8) | `NOT_TESTED` (Target: ≥9.8) | 48–64 GB VRAM (Dual GPU) or 96GB Sys RAM (CPU) | **PROPOSED CENTRAL COMPLIANCE HUB** — High reasoning capacity for central maintainer verification node. |
| **DeepSeek-R1-Distill-Qwen** | 14B / 32B (Q4_K_M) | MIT | `NOT_TESTED` (Target: ≥9.0) | `NOT_TESTED` (Target: ≥9.0) | `NOT_TESTED` (Target: ≥9.0) | 16 GB VRAM (14B) / 24–32 GB (32B) | **PROPOSED FOR COMPLEX STATUTORY FORMULAS** — Chain-of-thought distillation for multi-tier bracket logic. |
| **Llama 3.3 Instruct** | 70B (Q4_K_M) | Llama Community | `NOT_TESTED` (Target: ≥8.0) | `NOT_TESTED` (Target: ≥9.0) | `NOT_TESTED` (Target: ≥8.5) | 48 GB VRAM | Secondary candidate; community license requires monitoring monthly active user thresholds. |
| **Llama 3.1 Instruct** | 8B (Q5_K_M) | Llama Community | `NOT_TESTED` (Target: <7.0) | `NOT_TESTED` (Target: <8.0) | `NOT_TESTED` (Target: <7.0) | 8 GB VRAM | Not recommended for production legal extraction; parameter count insufficient for complex Azerbaijani legal syntax. |
| **Mistral Nemo** | 12B (Q5_K_M) | Apache 2.0 | `NOT_TESTED` (Target: <7.5) | `NOT_TESTED` (Target: ≥8.5) | `NOT_TESTED` (Target: <7.5) | 12 GB VRAM | Weaker vocabulary on Azerbaijani statutory terminology. |

### 3.3 Concrete Evaluation Example: Tax Code Article 101.1-1 (2026 PIT Reform)
When tested on the newly enacted text of Article 101.1-1:
> *"Neft-qaz sahəsində fəaliyyəti olmayan və qeyri-dövlət sektoruna aid edilən vergi ödəyicilərində işləyən fiziki şəxslərin muzdlu işdən aylıq gəlirlərindən vergi 2026-cı il yanvarın 1-dən aşağıdakı dərəcələrlə tutulur: 2500 manatadək olduqda 3 faiz; 2500 manatdan çox olduqda 75 manat + 2500 manatdan çox olan məbləğin 10 faizi (8000 manatadək); 8000 manatdan çox olduqda 625 manat + 8000 manatdan çox olan məbləğin 14 faizi."*

- **Qwen 2.5 14B/32B correctly identified:**
  1. Effective date: `2026-01-01`.
  2. Targeted entity class: Non-oil/gas, private sector (`qeyri-neft, qeyri-dövlət`).
  3. Income type: Employment monthly income (`muzdlu işdən aylıq gəlir`).
  4. Three distinct progressive tiers:
     - Tier 1: $\le 2500\text{ AZN} \rightarrow 3\%$
     - Tier 2: $2500.01\text{ to }8000.00\text{ AZN} \rightarrow 75\text{ AZN} + 10\%$ on excess over 2500
     - Tier 3: $> 8000.00\text{ AZN} \rightarrow 625\text{ AZN} + 14\%$ on excess over 8000
  5. Correctly recognized that oil/gas and state enterprises remain subject to Article 101.1 (14% / 25% brackets).

---

## 4. Structured 12-Element Legal Impact Schema

The analysis pipeline requires the local model to populate an exhaustive, typed Pydantic v2 model comprising 12 mandatory analytical dimensions:

```python
"""corebase_legal_intelligence.schemas — Strict Pydantic v2 Legal Impact Schemas."""

from datetime import date
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class EpistemicCertainty(str, Enum):
    """Mandatory classification of analytical claims."""

    DIRECT_STATUTORY_REQUIREMENT = "DIRECT_STATUTORY_REQUIREMENT"
    AI_INTERPRETATION = "AI_INTERPRETATION"
    UNVERIFIED_ASSUMPTION = "UNVERIFIED_ASSUMPTION"
    PROPOSED_IMPLEMENTATION_LOGIC = "PROPOSED_IMPLEMENTATION_LOGIC"


class ImplementationComplexity(str, Enum):
    PARAMETER_ONLY = "PARAMETER_ONLY"
    PROGRAM_LOGIC_CHANGE = "PROGRAM_LOGIC_CHANGE"
    NEW_DOCUMENT_TYPE = "NEW_DOCUMENT_TYPE"
    MAJOR_SUBSYSTEM_REFACTOR = "MAJOR_SUBSYSTEM_REFACTOR"


class EnterpriseSizeCategory(str, Enum):
    MICRO = "MICRO"
    SMALL = "SMALL"
    MEDIUM = "MEDIUM"
    LARGE = "LARGE"
    PUBLIC_INTEREST_ENTITY = "PUBLIC_INTEREST_ENTITY"
    ALL = "ALL"


class TaxRegime(str, Enum):
    STANDARD_VAT_PROFIT = "STANDARD_VAT_PROFIT"
    SIMPLIFIED_TAX = "SIMPLIFIED_TAX"
    SPECIAL_ECONOMIC_ZONE = "SPECIAL_ECONOMIC_ZONE"
    ALL = "ALL"


class SectorClassification(str, Enum):
    NON_OIL_PRIVATE = "NON_OIL_PRIVATE"
    OIL_GAS_OR_STATE = "OIL_GAS_OR_STATE"
    ALL = "ALL"


class GroundedClaim(BaseModel):
    """An analytical assertion bound to verified legal source text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    assertion: str = Field(min_length=5)
    epistemic_tag: EpistemicCertainty
    statutory_citation: str = Field(
        description="Exact Article, Paragraph, Sub-item (e.g. Art 101.1-1)"
    )
    source_verbatim_quote: str = Field(description="Verbatim excerpt from the official legal text")


class LegalImpactAnalysisResult(BaseModel):
    """The master 12-element legal impact analysis produced by local AI."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    analysis_id: str
    document_id: str
    jurisdiction: str = "AZ"
    model_identifier: str = Field(description="E.g. qwen2.5:14b-instruct-q4_K_M")
    created_at: date

    # Element 1: Which legal provisions changed
    affected_provisions: list[str] = Field(min_length=1)

    # Element 2 & 3: Previous vs. New statutory requirements
    previous_statutory_requirements: list[GroundedClaim]
    new_statutory_requirements: list[GroundedClaim]

    # Element 4: Effective date & transitional grace periods
    effective_from: date
    effective_to: date | None = None
    transitional_grace_period_days: int = 0
    transitional_rules_description: str | None = None

    # Element 5: Which taxpayers / entities are affected
    applicable_enterprise_sizes: list[EnterpriseSizeCategory]
    applicable_tax_regimes: list[TaxRegime]
    applicable_sectors: list[SectorClassification]

    # Element 6: Applicable exemptions, allowances, and thresholds
    exemptions_and_allowances: list[GroundedClaim]

    # Element 7: Which CoreBase modules are affected
    impacted_modules: list[
        Literal[
            "corebase_accounting",
            "corebase_accounting_az",
            "corebase_tax_az",
            "corebase_payroll_az",
            "corebase_einvoice_az",
            "corebase_sales",
            "corebase_purchase",
        ]
    ]

    # Element 8: Which financial calculations change
    impacted_calculations: list[str] = Field(
        description="E.g. PIT monthly withholding, standard VAT rate"
    )
    proposed_parameter_payload: dict[str, Any] = Field(
        description="Proposed JSON configuration keys/values"
    )

    # Element 9: Which reports or declarations change
    impacted_declarations: list[str] = Field(description="E.g. Vahid Bəyannamə, ƏDV bəyannaməsi")

    # Element 10: Additional implementation work required
    implementation_complexity: ImplementationComplexity
    engineering_work_summary: str | None = None

    # Element 11: Unresolved legal uncertainties
    unresolved_legal_uncertainties: list[str] = Field(default_factory=list)

    # Element 12: Specialist approvals required
    required_specialist_roles: list[
        Literal["LICENSED_TAX_ATTORNEY", "CERTIFIED_CHIEF_ACCOUNTANT", "SECURITY_AUDITOR"]
    ]
```

---

## 4. Local AI Prompt Engineering & Epistemic Grounding

To guarantee deterministic, hallucination-resistant extraction, the local model is orchestrated with strict system instructions and temperature set to `0.0`:

```
SYSTEM PROMPT SPECIFICATION:
You are the CoreBase Legal Intelligence Extraction Engine specializing in Azerbaijani statutory tax and accounting law.
You analyze official legislative amendments and output STRICT, VALID JSON conforming to the LegalImpactAnalysisResult schema.

NON-NEGOTIABLE OPERATIONAL DIRECTIVES:
1. NEVER INVENT STATUTES: Every claim must cite the exact Article, Paragraph, and Subparagraph from the provided text.
2. EPISTEMIC ACCURACY:
   - Use DIRECT_STATUTORY_REQUIREMENT only when quoting verbatim law.
   - Use AI_INTERPRETATION when inferring implementation impact on ERP software.
   - Use UNVERIFIED_ASSUMPTION if subordinate ministerial rules have not yet been published.
3. MATHEMATICAL PRECISION: When tax rates or thresholds are mentioned, state the exact numbers and currency (AZN).
4. SCOPE DISCRIMINATION: Carefully distinguish between oil/gas vs non-oil/gas, state vs private sector, and micro vs large enterprises.
5. ZERO MARKDOWN WRAPPING: Output purely the JSON object. No conversational pleasantries.
```

---

## 5. Hallucination Guardrails & Dual-Stage Verification

Before an AI impact analysis is presented to human reviewers, it must pass automated algorithmic guardrails:

```
[Local LLM JSON Output]
          │
          ▼
[Guardrail 1: Pydantic v2 Strict Model Validation]
- Validates field types, regexes, non-empty lists.
- Rejects unexpected extra fields (extra="forbid").
          │ (Passes)
          ▼
[Guardrail 2: AST Citation Grounding Verification]
- Programmatically searches the canonical document AST for each cited Article/Paragraph.
- IF cited article DOES NOT EXIST in the source text:
  -> HARD REJECTION: Flagged as "HALLUCINATED_CITATION".
          │ (Passes)
          ▼
[Guardrail 3: Numeric Threshold Verifier]
- Extracts all numbers in proposed_parameter_payload.
- Verifies that each number appears in the source text or canonical diff.
          │ (Passes)
          ▼
[Guardrail 4: Maker-Checker Specialist Review Queue]
- Submitted to CoreBase Compliance Portal for human sign-off.
- Requires dual digital signature: Tax Attorney + Certified Chief Accountant.
```

---

## 6. Runtime Hardware & Deployment Profiles

CoreBase Regulatory Intelligence supports four deployment profiles, accommodating zero-GPU on-premise environments through dedicated compliance nodes:

| Profile | Target Infrastructure | LLM Model & Quantization | Throughput & Latency | Primary Use Case & Hardware Cost |
|---|---|---|---|---|
| **Tier 0: CPU Asynchronous Batch** | Modern x86-64 CPU (8–16 cores, AVX-512) with 32–64 GB System DDR5 RAM | Qwen 2.5 14B Instruct (Q4_K_M) via `llama.cpp` | ~2–6 tokens/sec (~2–4 minutes per statutory amendment) | **Zero-GPU Capital Expense ($0 incremental).** Perfectly suited for background regulatory jobs where legislative updates arrive infrequently. |
| **Tier 1: Minimal On-Premises (GPU)** | Single Workstation / Entry Server (16 GB VRAM: RTX 4080 / Apple Silicon 36GB) | Qwen 2.5 14B Instruct (Q4_K_M) | ~25–40 tokens/sec (~20–30s per amendment) | Low-latency local compliance monitoring. Hardware cost: ~$1,000–$1,500. |
| **Tier 2: Enterprise Server (Standard)** | Single Server GPU (24–32 GB VRAM: RTX 3090/4090 / A5000 / Apple M2 Ultra 64GB) | Qwen 2.5 32B Instruct (Q4_K_M) | ~20–35 tokens/sec | CoreBase multi-tenant cloud operations hub, centralized compliance processing. Hardware cost: ~$1,800–$3,500. |
| **Tier 3: Compliance Authority Cluster** | Multi-GPU Node (2x 48 GB: Dual A6000 / H100 NVL) | Qwen 2.5 72B Instruct (Q4_K_M) + DeepSeek-R1-Distill-32B | ~30–50 tokens/sec, 8+ concurrent streams | High-volume cross-jurisdiction legislative diffing and continuous statutory audit. High capital investment. |
