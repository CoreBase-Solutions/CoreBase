# COREBASE ERP — PHASE 8 DOCUMENTATION CORRECTION CHANGELOG (V1)

**Audit Version:** 1.0.0  
**Audit Date:** 2026-10-17  
**Scope:** Record of All Material Modifications Applied to Phase 8 Specifications & ADR-0026  
**Auditor:** Independent Review Board

---

## 1. Overview of Changes

During the independent audit of the 22 Phase 8 specifications and ADR-0026, the review board identified several legal citation errors, regulatory misattributions, calculation fixture discrepancies, unverified AI benchmark scores, and API encoding defects. 

In accordance with strict audit boundary rules:
- No production Python code was modified.
- No database migrations were created or executed.
- Minimal, targeted, traceable corrections were applied directly to the documentation to align them with verified statutory facts and architectural requirements.

---

## 2. Itemized Document Corrections

### 2.1 `docs/phase8/PHASE8_REGULATORY_LEGAL_AND_SECURITY_MATRIX_V1.md`
- **Finding ID:** `F-LEG-01`, `F-REG-01`
- **Location:** Section 1.1, Section 1.2, Section 1.4
- **Original Content:**
  - Cited the Law on Legal Protection of Databases as `No. 427-IIQ`.
  - Asserted that automated crawling of public government portals was fully authorized under implied public access.
- **Corrected Content:**
  - Corrected citation to **Law No. 755-IIQ of 14 September 2004** (*Məlumat toplularının hüquqi qorunması haqqında Qanun*, `e-qanun.az/framework/755`). Presidential Decree 427 was a 2018 Green Corridor customs decree.
  - Reclassified Adapter B (Permitted Public Web) from "Authorized" to **`AUTHORIZATION_UNVERIFIED`**. Codified that automated extraction rights cannot be presumed from public human accessibility.
  - Gated production activation of Adapter B behind written governmental authorization; designated Adapter C (Manual Import) as the baseline compliant path.

---

### 2.2 `docs/phase8/PHASE8_REGULATORY_OPEN_QUESTIONS_V1.md`
- **Finding ID:** `F-LEG-01`, `F-REG-01`
- **Location:** Section 1 (Item `L-UNC-01`)
- **Original Content:**
  - Referenced `Law No. 427-IIQ` and stated web crawling risk was low under public domain assumptions.
- **Corrected Content:**
  - Updated citation to `Law No. 755-IIQ`.
  - Marked authorization status as `AUTHORIZATION_UNVERIFIED`.
  - Outlined legal requirement to submit a formal clarification request to the Ministry of Justice Legal Information Center before production activation.

---

### 2.3 `docs/phase8/PHASE8_AZERBAIJAN_COMPLIANCE_MATRIX_V1.md`
- **Finding ID:** `F-LEG-02`, `F-LEG-03`
- **Location:** Section 1.1, Section 5.3
- **Original Content:**
  - Enterprise classification criteria cited as `Decision No. 515`.
  - Basic monthly personal income tax deduction of 200 AZN cited as `Article 102.1.21`.
- **Corrected Content:**
  - Corrected enterprise classification citation to **Cabinet of Ministers Decision No. 556 of December 21, 2018**.
  - Codified the statutory "rule of the higher indicator" under Decision 556 §2 (`max(category_by_headcount, category_by_turnover)`).
  - Corrected citation for the 200 AZN monthly living minimum allowance to **Article 102.1.6** (noting that Article 102.1.21 actually governs IT park resident exemptions).
  - Explicitly recorded the statutory restriction: the 200 AZN deduction applies **strictly** when monthly gross salary is $\le 2500$ AZN; employees earning $> 2500$ AZN receive 0 AZN deduction.

---

### 2.4 `docs/phase8/PHASE8_OPEN_QUESTIONS_AND_RISKS_V1.md`
- **Finding ID:** `F-LEG-03`
- **Location:** Section 2 (Item `VAL-01`)
- **Original Content:**
  - Question referenced `Article 102.1.21` for payroll tax edge cases.
- **Corrected Content:**
  - Corrected citation to `Article 102.1.6`.
  - Clarified statutory scope regarding the 2,500 AZN eligibility threshold.

---

### 2.5 `docs/phase8/PHASE8_TEST_AND_ACCEPTANCE_STRATEGY_V1.md`
- **Finding ID:** `F-LEG-03`
- **Location:** Section 3.3 (2026 PIT Reform Test Fixture)
- **Original Content:**
  - Calculated 2026 personal income tax on a 5,000.00 AZN gross salary as **319.00 AZN** by mistakenly deducting the 200 AZN basic allowance: $75 + 10\% \times (5000 - 2500 - 200) = 319.00$ AZN.
- **Corrected Content:**
  - Corrected tax calculation on 5,000.00 AZN salary to **325.00 AZN** ($75 + 10\% \times (5000 - 2500)$) because gross salary exceeds 2,500 AZN, rendering the employee ineligible for the Article 102.1.6 deduction.
  - Added a companion test fixture for a **2,000.00 AZN** gross salary demonstrating the valid application of the 200 AZN deduction: $(2000 - 200) \times 3\% = 54.00$ AZN income tax.

---

### 2.6 `docs/phase8/PHASE8_API_AND_EVENTS_V1.md`
- **Finding ID:** `F-ARC-01`
- **Location:** Section 3.2 (lines 108, 116)
- **Original Content:**
  - Contained corrupted multi-byte Japanese characters in Pydantic schema class names: `class E置いてRegistrationAck(BaseModel)` and `class E置いてExportResponse(BaseModel)`.
- **Corrected Content:**
  - Corrected class names to clean, idiomatic identifiers: `class EQaimeRegistrationAck(BaseModel)` and `class EQaimeExportResponse(BaseModel)`.

---

### 2.7 `docs/phase8/PHASE8_LOCAL_AI_LEGAL_ANALYSIS_V1.md`
- **Finding ID:** `F-AI-01`
- **Location:** Section 3.2 (Table 3.2), Section 6
- **Original Content:**
  - Reported subjective, unverified benchmark scores (e.g. 9.4/10, 9.8/10) for candidate LLMs without empirical test execution.
  - Omitted CPU-only deployment economics.
- **Corrected Content:**
  - Designated all model candidate scores as **`NOT_TESTED (PROPOSED EVALUATION PROTOCOL)`**.
  - Documented mandatory laboratory evaluation criteria required before production sign-off.
  - Added **Tier 0: CPU Asynchronous Batch** deployment profile (modern x86 CPU, 32–64GB DDR5 RAM, 2–6 t/s via `llama.cpp` AVX-512, $0 incremental capital cost) demonstrating zero mandatory GPU requirement for baseline regulatory processing.

---

### 2.8 `docs/adr/0026-regulatory-intelligence-and-automatic-compliance-updates.md`
- **Finding ID:** `F-LEG-01`, `F-REG-01`
- **Location:** Decision Section 1
- **Original Content:**
  - Asserted Adapter B was permitted under general web browsing rights.
- **Corrected Content:**
  - Incorporated reference to Law No. 755-IIQ.
  - Formally designated Adapter B as **`AUTHORIZATION_UNVERIFIED`** and prohibited its production activation until written government agreement or official API terms are established.
  - Established Adapter C (Manual Document Import) as the verified baseline production path.
