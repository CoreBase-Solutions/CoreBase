# COREBASE ERP — PHASE 8 OPEN BLOCKERS & EXTERNAL DEPENDENCIES (V1)

**Audit Version:** 1.0.0  
**Audit Date:** 2026-10-17  
**Scope:** Formal Inventory of Gated External Dependencies, Statutory Risks & Operational Prerequisites  
**Auditor:** Independent Review Board

---

## 1. Executive Summary

While **Phase 8.1 Accounting Core** (country-neutral general ledger, chart of accounts, immutable journals, fiscal periods) is architecturally unblocked and ready for immediate implementation, full production deployment of the **Azerbaijan Statutory Localization Pack** and **Automated Regulatory Intelligence** involves dependencies external to CoreBase Solutions.

This document catalogs all open blockers, their legal/operational nature, their impact on system milestones, approved workarounds, and the conditions required to close them.

---

## 2. Master Blocker & Dependency Register

| Blocker ID | Domain | Severity | Blocker Description | Affected Subsystems | Approved Workaround | Resolution Path & Ownership |
|---|---|---|---|---|---|---|
| **B-01** | External Government Integration | **HIGH** | State Tax Service (`e-taxes.gov.az`) does not offer an open, unauthenticated public REST API for programmatic e-Qaimə registration. Requires bilateral ASAN İmza integration agreement and dedicated gateway. | Automated e-Qaimə live sync (Phase 8.5) | Implement canonical XML batch export adhering to STS XSD v1.8 for manual upload via browser portal. | CoreBase Partnerships team to initiate formal accreditation with STS / Ministry of Economy. |
| **B-02** | Legal / Statutory Authorization | **HIGH** | Under Law No. 755-IIQ (Legal Protection of Databases), automated web scraping of `e-qanun.az` and `taxes.gov.az` lacks verified written authorization. Implied public consent is legally insufficient. | Automated Web Adapter (Adapter B, Stage R5) | Designate Adapter B as `AUTHORIZATION_UNVERIFIED` and disable in production. Use Adapter C (Manual Import) as baseline. | Legal counsel to file formal petition with Ministry of Justice Legal Information Center. |
| **B-03** | Operational / Governance | **HIGH** | Invariant REG-INV-04 mandates dual human specialist maker-checker sign-offs (Tax Attorney + Certified Auditor) before any regulatory update is staged in customer databases. | Production Regulatory Update Distribution (Stage R6) | Staging and internal testing can proceed; production `.rup` distribution blocked until retainers active. | CoreBase Executive team to retain licensed Azerbaijani tax attorney and certified auditor firm. |
| **B-04** | AI / Empirical Validation | **MEDIUM** | Candidate local open-weight models (Qwen 2.5 14B/32B, DeepSeek-R1-Distill) have not been evaluated on dedicated physical hardware using the standardized Azerbaijani legal corpus. | Regulatory LLM Engine Selection (Stage R3) | Deploy Tier 0 CPU profile or entry GPU workstation in dev lab to execute reproducible benchmark suite. | Lead AI Engineer to execute evaluation protocol on 50 authentic legislative amendments. |
| **B-05** | External Network / Feed | **LOW** | Network verification of the Central Bank of Azerbaijan (CBAR) daily FX XML feed (`cbar.az/currencies/{DD.MM.YYYY}.xml`) during public holidays and off-hours. | Multi-currency automated FX revaluation (Phase 8.3) | Implement fallback to previous business day's published rate if current date feed returns HTTP 404/500. | CoreBase Backend team to implement and test `CbarFxAdapter` with cached fallback policies. |

---

## 3. Detailed Blocker Analysis & Remediation Strategy

### 3.1 Blocker B-01: State Tax Service (STS) Bilateral e-Qaimə API
- **Root Cause:** Government tax administration portals in Azerbaijan prioritize cryptographic non-repudiation via ASAN İmza SIM cards. Direct machine-to-machine APIs exist only under closed bilateral pilot programs.
- **Impact on CoreBase:** CoreBase cannot claim "1-click fully automated background transmission to the tax authority" on Day 1 of production.
- **Architectural Safeguard:** The CoreBase e-Qaimə architecture is decoupled into two phases:
  1. *Generation & Validation:* CoreBase validates business data, generates canonical XML conforming to official XSD, and computes SHA-256 digests.
  2. *Transmission:* Until B-01 is resolved, the primary supported workflow is batch XML download and manual upload into the `e-taxes.gov.az` taxpayer dashboard. When bilateral access is granted, the background adapter can be toggled without changing core invoice models.

### 3.2 Blocker B-02: Web Crawling Legality (Law No. 755-IIQ)
- **Root Cause:** Systematic automated harvesting of public legal databases without written agreement creates liability under civil database maker rights (Law No. 755-IIQ) and potential computer crime exposure (Criminal Code Arts 271–273).
- **Impact on CoreBase:** Adapter B cannot be deployed as an autonomous production service.
- **Architectural Safeguard:**
  - Adapter B is hard-coded with status `AUTHORIZATION_UNVERIFIED`.
  - Adapter C (Manual Official Document Import) is fully supported, audited, and legally bulletproof. A compliance administrator simply uploads the official PDF/XML gazette released by the government.

### 3.3 Blocker B-03: Specialist Maker-Checker Retainers
- **Root Cause:** Fully autonomous AI updates to statutory tax calculations represent unacceptable commercial risk. Invariant REG-INV-04 requires licensed human specialists to sign update packages.
- **Impact on CoreBase:** No update package (`.rup`) can be cryptographically signed with the Production Root Key without two verified digital signatures:
  1. Certified Chief Accountant (holding MHMQ / CAP / IFRS certification).
  2. Licensed Azerbaijani Tax Attorney.
- **Action Plan:** Establish formal retained advisory contracts with a local audit and legal firm prior to launching live compliance distribution.

---

## 4. Impact on Phase 8.1 Implementation

**Crucial Audit Conclusion:**  
**NONE of the above open blockers impede or delay the implementation of Phase 8.1 Accounting Core.**

Phase 8.1 encompasses:
- General Ledger double-entry engine
- Multi-company Chart of Accounts
- Journal entry validation and posting state machine
- Fiscal calendar, years, and period close controls
- Transactional outbox event publishing
- PostgreSQL Row-Level Security isolation

Because Phase 8.1 is completely decoupled from external government portals, web crawlers, and live tax APIs, **Phase 8.1 engineering can proceed immediately with zero blocker impediment.**
