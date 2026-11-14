# ADR-0026 — Regulatory Intelligence & Automatic Compliance Update System

- **Status:** Proposed (2026-10-17) — Extension to Phase 8 Accounting Specification
- **Date:** 2026-10-17
- **Supersedes:** none
- **Amends:** ADR-0010, ADR-0011, ADR-0013 (operationalizes AI platform contracts and localization ports for regulatory updates)
- **Superseded by:** none

---

## Context

CoreBase is a Python-first, multi-tenant, modular ERP and Business Operating System. CoreBase Accounting (Phase 8) targets the Republic of Azerbaijan as its primary commercial production localization, while supporting international extensibility through decoupled country localization packs (ADR-0013).

In statutory accounting, corporate taxation, and payroll administration, legislation is dynamic. In Azerbaijan, tax rates, progressive personal income tax brackets (such as the 2026 reforms under Tax Code Article 101.1-1), mandatory social insurance rates, cashless transaction ceilings, and electronic invoicing formats undergo continuous legislative updates.

Historically, ERP systems have relied on manual customer configuration or delayed monolithic software patches, leading to widespread compliance errors, tax audit penalties, and costly customer friction. Conversely, naive cloud AI automation risks generating hallucinations, corrupting historical ledgers, or violating data residency laws.

An architectural decision is required to define how CoreBase monitors official legislation, analyzes amendments using locally hosted AI, validates versioned accounting rules, and distributes approved compliance updates to eligible tenants.

---

## Decision

1. **Provider-Neutral Hybrid Regulatory Ingestion:**
   - CoreBase shall support three decoupled acquisition methods behind `RegulatorySourcePort`:
     - **Adapter A (Official API):** Utilized when a verified, authorized government API or structured feed exists (e.g. CBAR daily FX XML).
     - **Adapter B (Permitted Public Web — Currently Gated as `AUTHORIZATION_UNVERIFIED`):** Designed for lawful, polite, non-scraping retrieval from publicly accessible official legislative portals (e.g. `e-qanun.az`, `taxes.gov.az`, `maliyye.gov.az`). Under the Law of the Republic of Azerbaijan on Legal Protection of Compilations of Data (Law No. 755-IIQ of 14 September 2004) and portal terms, automated extraction rights cannot be presumed merely from public accessibility. Therefore, Adapter B is formally designated **`AUTHORIZATION_UNVERIFIED`** and remains prohibited from production activation until written governmental authorization or formal API access terms are established. Adheres strictly to published Terms of Service, respects `robots.txt`, identifies via custom User-Agent, polls off-peak at $\ge 15\text{s}$ delays, and uses conditional HTTP caching (`If-Modified-Since`). Bypassing CAPTCHAs, authentication barriers, or anti-bot protections is **strictly prohibited**.
     - **Adapter C (Official Document Import — Baseline Production Path):** Verified baseline method where automated online retrieval is restricted, unverified, or legally uncertain, supporting manual upload of lawfully obtained official gazettes, PDFs, and XML packages with antivirus scanning and SHA-256 provenance capture.
   - **Fail-Closed Routing:** If automated web access encounters HTTP 403/429 or CAPTCHA challenges, the router trips a circuit breaker to `BLOCKED` status and falls back exclusively to manual document import. Production deployments default strictly to Adapter C until Adapter A or B acquires verified legal clearance.

2. **Local AI — Zero Mandatory Paid AI API:**
   - Regulatory intelligence and legal impact analysis shall be capable of running entirely on **locally hosted open-weight multilingual language models** (specifically Qwen 2.5 14B/32B or DeepSeek-R1-Distill on local Ollama or vLLM runtimes).
   - Zero mandatory subscription to OpenAI, Anthropic, Gemini, or any commercial cloud AI API. CoreBase regulatory intelligence remains fully operational in on-premises or air-gapped sovereign environments.
   - Cloud AI providers remain optional future plugins via `AIProviderPort`, but are never required for baseline compliance monitoring.

3. **Tri-Partite Architectural Separation:**
   - **Tier 1 (Deterministic Change Detection):** SHA-256 hashing and canonical AST structural diffing detect document modifications with 0% AI involvement.
   - **Tier 2 (AI-Assisted Legal Interpretation):** Local LLM extracts affected provisions, effective dates, impacted taxpayer classes, and proposed parameter deltas into strict Pydantic v2 JSON models with mandatory epistemic tags and source citations.
   - **Tier 3 (Deterministic Rule Execution):** Approved rules execute exclusively via deterministic Python code using `Decimal` exact arithmetic (`corebase_contracts.Money`) and effective-dated intervals (`corebase_localization_contracts.effective_dating`). **An LLM is never called at runtime to calculate accounting or tax numbers.**

4. **Centralized Analysis, Decentralized Execution:**
   - A legislative amendment is analyzed by local AI and verified by human specialists **once** at the CoreBase Compliance Authority hub.
   - Customer production environments execute only validated, cryptographically signed update packages. Customer instances never run redundant LLMs.

5. **Versioned Regulatory Rule Engine & Ledger Immutability:**
   - All statutory rules carry explicit validity intervals `[valid_from, valid_to)` via `EffectiveDatedRule`.
   - The engine strictly distinguishes between **parameterized updates** (distributable as signed data) and **programmatic logic updates** (requiring Python code releases).
   - **Posted general ledger entries are immutable (Invariant INV-18):** Rules apply strictly as-of their effective dates. Historical financial documents snapshot the exact rule version applied at posting (INV-22). Retroactive adjustments follow formal compensating reversing entry protocols.

6. **Cryptographic Release Distribution (Invariant INV-20):**
   - Update packages (`.rup`) are signed with **Ed25519** digital signatures by the CoreBase Compliance Root Key. Customer instances verify signatures and SHA-256 digests locally before staging or activation.
   - Company eligibility is evaluated dynamically (discriminating by jurisdiction, enterprise size, VAT status, and oil vs. non-oil sector per ADR-0008).
   - An emergency suspension kill-switch is provided to revoke erroneous rules immediately without database corruption.

7. **Dedicated Regulatory Invariants:**
   - `REG-INV-01 (Tri-Partite Isolation)`
   - `REG-INV-02 (Centralized Analysis, Decentralized Execution)`
   - `REG-INV-03 (Fail-Closed Source Lawfulness)`
   - `REG-INV-04 (Mandatory Specialist Maker-Checker)`
   - `REG-INV-05 (Deterministic Rule Reproducibility)`

---

## Consequences

### Positive
- Continuous statutory compliance for CoreBase customers with minimal administrative effort.
- Sovereign, air-gapped, and on-premises operational independence without recurring commercial AI API costs.
- Complete auditability and legal defensibility: every rule update is grounded in verbatim statutory citations, cryptographic provenance, and specialist sign-offs.
- Zero risk of AI hallucinations corrupting financial ledgers or tax calculations.
- Clean international extensibility: adding country N+1 requires zero Platform Core changes.

### Negative / Trade-Offs Accepted
- Local LLM inference requires dedicated GPU hardware (minimum 16–24 GB VRAM for central compliance hub).
- Automated web monitoring requires continuous maintenance of canonical DOM extraction anchors for official portals.
- Mandatory human maker-checker sign-offs mean regulatory updates are not 100% autonomous; licensed tax attorneys and CPAs must remain on retainer.

---

## Alternatives Considered

1. **Pure Commercial Cloud AI (OpenAI / Anthropic API):** Rejected. Creates recurring variable costs, violates data residency and sovereignty requirements for government/defense clients, and risks silent model drift.
2. **Aggressive Web Scraping with Headless Browsers & CAPTCHA Solvers:** Rejected. Violates Criminal Code of Azerbaijan (Articles 271–273), breaches portal Terms of Service, and creates severe legal liability.
3. **Pure Manual Customer Configuration:** Rejected. Shifts statutory interpretation burden to clients, causing configuration errors and severe state tax penalties.
4. **Autonomous AI Posting to General Ledger:** Strictly prohibited by Invariants INV-01, INV-05, INV-17, and ADR-0011.

---

## References & Related Documents
- `docs/phase8/PHASE8_REGULATORY_INTELLIGENCE_MASTER_SPEC_V1.md`
- `docs/phase8/PHASE8_HYBRID_SOURCE_ADAPTER_ARCHITECTURE_V1.md`
- `docs/phase8/PHASE8_LOCAL_AI_LEGAL_ANALYSIS_V1.md`
- `docs/phase8/PHASE8_REGULATORY_CHANGE_DETECTION_V1.md`
- `docs/phase8/PHASE8_VERSIONED_RULE_ENGINE_V1.md`
- `docs/phase8/PHASE8_AUTOMATIC_COMPLIANCE_DISTRIBUTION_V1.md`
- `docs/phase8/PHASE8_REGULATORY_LEGAL_AND_SECURITY_MATRIX_V1.md`
- `docs/phase8/PHASE8_REGULATORY_TEST_AND_ACCEPTANCE_V1.md`
- `docs/phase8/PHASE8_REGULATORY_IMPLEMENTATION_ROADMAP_V1.md`
- `docs/phase8/PHASE8_REGULATORY_OPEN_QUESTIONS_V1.md`
