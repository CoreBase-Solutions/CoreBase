# Phase 8 — Regulatory Open Questions, Unresolved Legal Risks & Specialist Backlog V1
## Formal Uncertainty Log + Unresolved Administrative Circulars + Approval Backlog + Mitigation Strategies

**Document Identifier:** `COREBASE-SPEC-PHASE8-022`  
**Status:** PROPOSED — RISK LOG & SPECIALIST BACKLOG  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0010, ADR-0011, ADR-0013, ADR-0017, ADR-0018, Proposed ADR-0026  
**Governing Rule:** CoreBase Architectural Integrity — Legal uncertainties and technical risks must be explicitly catalogued, never concealed.  

---

## 1. Executive Risk Posture & Transparency Mandate

Enterprise regulatory technology operates in an environment of shifting statutes, ministerial discretion, and administrative circulars. In the Republic of Azerbaijan, tax and commercial legislation is subject to periodic reinterpretation by the State Tax Service, judicial bodies, and the Cabinet of Ministers.

CoreBase enforces a strict corporate policy of **uncompromising transparency**:
1. **Never Conceal Statutory Ambiguities:** If an enacted law lacks subordinate implementing regulations (*Tətbiq qaydaları*), the ambiguity is formally documented in this register rather than bridged with unverified engineering assumptions.
2. **Never Claim 100% Legal Immunity:** Automated legal monitoring reduces compliance risk, but cannot replace formal legal counsel. CoreBase explicitly disclaims acting as a licensed law firm.
3. **Fail-Closed on Unsettled Law:** When an administrative practice is disputed between taxpayers and tax audits, CoreBase allows configurable tax conservative postures and requires specialist sign-off.

---

## 2. Regulatory & Legal Uncertainty Register

| Risk ID | Title & Description | Severity | Likelihood | Impact on CoreBase | Concrete Architectural Mitigation | Status |
|---|---|---|---|---|---|---|
| **L-UNC-01** | **Definition of "Substantial Extraction" under Database Law**<br>Law No. 755-IIQ (dated September 14, 2004) allows extraction of "insubstantial parts" of a public database. Azerbaijani courts have not established a quantified numeric threshold for what constitutes a "substantial part" of `e-qanun.az`. | **Medium** | Low | Theoretical claim from portal operators alleging database right infringement if crawling frequency is excessive. | Restrict automated requests strictly to targeted tax acts (under 0.1% of portal content); enforce strict 30s delays; fail closed to manual document import on any inquiry. Mark adapter as `AUTHORIZATION_UNVERIFIED` pending written portal clearance. | `[PENDING LEGAL MEMO / AUTHORIZATION_UNVERIFIED]` |
| **L-UNC-02** | **2026 Payroll Reform Subordinate Circulars (Art. 101.1-1)**<br>The 2026 progressive PIT reform (3%/10%/14%) leaves questions regarding cumulative annual bonuses, secondary employment (*əlavə iş yeri*), and basic tax allowances (Art. 102). Implementing regulations may be issued late in 2025. | **High** | High | Potential variance in edge-case salary deductions for employees holding multiple simultaneous contracts. | Parameterize deduction formulas in database-driven rule sets; structure payroll engine to support both monthly discrete and cumulative calculation models. | `[PENDING MINISTERIAL CIRCULAR]` |
| **L-UNC-03** | **Official Publication Latency & Gazette Discrepancies**<br>Under Constitutional Law, acts take effect upon official publication in *Azərbaycan qəzeti*. However, digitization and upload to `e-qanun.az` may lag by 24 to 72 hours. | **Medium** | Medium | A law could legally enter force before being digitized on official public web portals. | Implement Adapter C (Manual Import) to allow immediate administrative upload of the physical/PDF state gazette print on the exact morning of publication. | `[OPERATIONAL MITIGATION IN PLACE]` |
| **L-UNC-04** | **Electronic Archiving Cloud Residency Regulations**<br>The Law on Accounting mandates 5-year retention of accounting records. State guidelines on cloud data residency for scanned primary documents require strict local sovereignty. | **High** | Medium | Multi-tenant cloud deployments must ensure regulatory document archives reside on servers physically within the territory of Azerbaijan. | Architectural data residency isolation: storage volumes for Azerbaijani tenants are partitioned to local sovereign cloud regions (e.g. AzInTelecom / Baktelecom). | `[ARCHITECTURAL SEAM READY]` |
| **L-UNC-05** | **Cashless Settlements Law Penalty Burden**<br>Tax Code Article 58.7 imposes heavy financial penalties for exceeding monthly cash limits (15,000 / 30,000 AZN). Clients may argue that software should physically block cash payments beyond limits. | **High** | Medium | Liability claim against CoreBase if a customer executes a cash payment that triggers a state tax audit penalty. | Implement hard server-side policy stops in `corebase_accounting_az` that require explicit CFO override with audited justification to execute cash payments near limit. | `[MITIGATION IMPLEMENTED]` |
| **L-UNC-06** | **State Tax Service Bilateral API Access Timeline**<br>Direct REST API integration with `e-taxes.gov.az` requires formal software vendor accreditation. The duration and technical criteria of the accreditation process are not publicly documented. | **High** | Certain (100%) | Inability to offer 1-click cloud invoice submission at initial launch. | Dual-mode architecture: ship 100% compliant offline XML and AsanDoc signing container export (Mode 1); preserve pre-built gateway seam for bilateral API (Mode 2). | `[DUAL-MODE ARCHITECTURE VALIDATED]` |

---

## 3. Technical & Operational Risk Register

| Risk ID | Title & Description | Severity | Likelihood | Impact on CoreBase | Concrete Architectural Mitigation | Status |
|---|---|---|---|---|---|---|
| **T-UNC-01** | **Local AI Quantization & Complex Legal Reasoning Drift**<br>4-bit quantized local models (Qwen 2.5 14B Q4_K_M) may exhibit edge-case reasoning drift on complex statutory cross-references compared to full 16-bit unquantized models. | **Medium** | Low | Erroneous extraction of statutory sub-clauses in AI proposals. | Mandatory dual human maker-checker approval (Tax Attorney + CPA); automated AST citation verifier rejecting ungrounded claims. | `[DEFENSE IN DEPTH]` |
| **T-UNC-02** | **Simultaneous Outage of All Online Regulatory Sources**<br>A major network partition or cyber event takes down `e-qanun.az` and ministerial portals during year-end fiscal closing (Dec 31 / Jan 1). | **High** | Low | Automated change detection is blinded; system transitions to DEGRADED state. | Adapter C (Manual Document Import) provides complete offline continuity; system functions indefinitely without online sources. | `[FAIL-CLOSED RESILIENCE]` |
| **T-UNC-03** | **Compromise of Ed25519 Compliance Signing Root Key**<br>The private key used to sign Regulatory Update Packages is exfiltrated or corrupted. | **Critical** | Extremely Low | Threat of malicious forged update packages distributed to tenant instances. | Root private key sits in an air-gapped Hardware Security Module (HSM); release signing requires dual-operator quorum; instant revocation via CRL. | `[HSM ENCLAVE PROTECTION]` |
| **T-UNC-04** | **Air-Gapped Client Regulatory Version Divergence**<br>An offline customer fails to import regulatory update packages for over 12 months, running outdated tax calculations. | **High** | Medium | Customer generates non-compliant invoices and underpays taxes. | Prominent UI banner: "Regulatory Definitions Expired (Outdated by N days)"; blocking posting of transactions dated after expiration until update package imported. | `[HARD WARNING & EXPIRATION ENFORCED]` |

---

## 4. Specialist Verification & Retainer Backlog (Release-Blocking)

The following items constitute the mandatory verification backlog requiring written sign-off from external licensed specialists prior to general commercial availability:

| Item ID | Specialist Domain | Concrete Validation Task | Retainer / Entity Status | Target Gate |
|---|---|---|---|---|
| **SPEC-VAL-01** | **Licensed Azerbaijani Tax Attorney** | Formal legal review of `PHASE8_REGULATORY_LEGAL_AND_SECURITY_MATRIX_V1.md` and sign-off on public web adapter compliance under Criminal Code Chapter 30. | Pending External Retainer with Baku Legal Firm | Pre-Stage R1 Gate |
| **SPEC-VAL-02** | **Certified Chief Accountant (DipIFR / CAP)** | Detailed review of 2026 PIT progressive withholding calculations (Art. 101.1-1) and VAT deposit account double-entry postings. | Retainer Active (Senior CPA Consultant) | Stage R4 Gate |
| **SPEC-VAL-03** | **Information Security Auditor** | Cryptographic audit of Ed25519 signing implementation, package verification logic, and HashiCorp Vault credential isolation. | Pending Security Sprint (Strix / External Auditor) | Stage R5 Gate |
| **SPEC-VAL-04** | **State Tax Service Accredited Specialist** | Inspection of test e-Qaimə XML payloads (`EQ-01` to `EQ-09`) in the official STS sandbox environment (*Sınaq mühiti*) to verify zero schema rejections. | Pending Sandbox Environment Access | Stage R6 Gate |

---

## 5. Escalation & Governance Framework

If a regulatory change is identified that creates severe legal uncertainty or technical conflict:
1. **Immediate Escalation:** The Regulatory Change Detection Engine automatically routes the change to the **CoreBase Compliance Review Board** (Principal ERP Architect, Lead Tax Counsel, Chief Product Officer).
2. **Conservative Default:** Pending written resolution, the system configures the most conservative fiscal posture (e.g. withholding at standard rates rather than applying ambiguous exemptions) to protect customers against tax underpayment penalties.
3. **Transparent Advisory:** CoreBase publishes a formal **Regulatory Advisory Bulletin** to all affected tenant administrators explaining the statutory ambiguity and providing recommended legal guidance.
