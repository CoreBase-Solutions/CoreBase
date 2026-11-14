# Phase 8 — Hybrid Regulatory Source Adapter Architecture V1
## Official API + Permitted Public Web + Official Document Import

**Document Identifier:** `COREBASE-SPEC-PHASE8-014`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0011, ADR-0013, ADR-0017, ADR-0018, Proposed ADR-0026  
**Primary Authorities Researched:** `e-qanun.az`, `taxes.gov.az`, `e-taxes.gov.az`, `maliyye.gov.az`, `cbar.az`, `customs.gov.az`  

---

## 1. Architectural Mission & Core Philosophy

CoreBase Accounting cannot depend exclusively on a single regulatory ingestion mechanism. In real-world enterprise environments:
1. Official machine-readable REST APIs from state revenue and justice authorities are often nonexistent, restricted to accredited bilateral partners, or subject to infrastructure outages.
2. Conversely, relying solely on automated public-web crawling creates severe legal and technical fragility: websites introduce anti-bot controls, update HTML templates, or update Terms of Service restricting automated scraping.
3. Completely manual compliance management results in human error, delayed legal updates, and catastrophic tax calculation discrepancies.

### The Hybrid Solution
CoreBase implements a **Provider-Neutral Hybrid Source Architecture** built upon three decoupled acquisition adapters orchestrated by a dynamic, fail-closed routing engine:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                   COREBASE HYBRID REGULATORY SOURCE SUBSYSTEM                          │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│   [Source Trigger: Scheduled Cron / Webhook / Manual Admin Action]                     │
│                                  │                                                     │
│                                  ▼                                                     │
│   [RegulatorySourceRouter (Fail-Closed Dynamic Source Dispatcher)]                     │
│                                  │                                                     │
│         ┌────────────────────────┼────────────────────────┐                            │
│         ▼                        ▼                        ▼                            │
│  ┌───────────────┐        ┌───────────────┐        ┌───────────────┐                   │
│  │   ADAPTER A   │        │   ADAPTER B   │        │   ADAPTER C   │                   │
│  │ OFFICIAL API  │        │ PERMITTED WEB │        │ MANUAL IMPORT │                   │
│  ├───────────────┤        ├───────────────┤        ├───────────────┤                   │
│  │ • CBAR FX XML │        │ • e-qanun.az  │        │ • Official PDF│                   │
│  │ • Gov Gateway │        │ • taxes.gov.az│        │ • Gazette XML │                   │
│  │ • mTLS / Token│        │ • maliyye.gov │        │ • Scan + OCR  │                   │
│  │ • Vault Secret│        │ • Rate-Limited│        │ • File Hash   │                   │
│  │ • Verified SLA│        │ • CanonicalDOM│        │ • Provenance  │                   │
│  └───────┬───────┘        └───────┬───────┘        └───────┬───────┘                   │
│          │                        │                        │                           │
│          └────────────────────────┼────────────────────────┘                           │
│                                   ▼                                                    │
│      [Canonical Regulatory Document Normalizer (SHA-256 + AST Tree)]                   │
│                                   │                                                    │
│                                   ▼                                                    │
│      [corebase_regulatory_monitor -> Ingestion & Change Detection]                     │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Adapter A — Official API Adapter Specification

### 2.1 Purpose & Use Criteria
Adapter A is utilized whenever an official, government-sanctioned, machine-readable API or structured public feed is verified and legally authorized for CoreBase use.

### 2.2 Verified Target Examples in Azerbaijan
- **Central Bank of Azerbaijan (CBAR) Daily FX XML:**
  - *Endpoint:* `https://cbar.az/currencies/{DD.MM.YYYY}.xml`
  - *Authorization:* Unrestricted public government open data (verified under Law "On Access to Information").
  - *Format:* XML structured by currency code, nominal, and AZN rate.
- **State Tax Service (STS) Accredited Bilateral Gateway (Reserved Seam):**
  - *Protocol:* mTLS over HTTPS with client certificate validation and IP whitelisting.
  - *Authorization Status:* Requires formal bilateral accreditation agreement between CoreBase Solutions and the State Tax Service. (Documented in `PHASE8_GOVERNMENT_INTEGRATION_FEASIBILITY_V1.md`).

### 2.3 Strict Engineering Constraints for Adapter A
1. **Zero Invented Endpoints:** CoreBase engineers are strictly forbidden from implementing fictitious REST endpoints or assuming unconfirmed government APIs exist.
2. **Vault-Backed Credentials:** API keys, mTLS certificates, client private keys, and HMAC secrets must **never** be stored in source code or database tables. All secrets are accessed via `CredentialRef` through HashiCorp Vault or AWS Secrets Manager (Invariant INV-11 / ADR-0018).
3. **Pydantic v2 Schema Validation:** All inbound payloads must be strictly validated against typed Pydantic models with `extra="forbid"`. Malformed government payloads are rejected and logged before ingestion.
4. **Resilient Rate Limiting & Backoff:** Ingestion jobs implement a token bucket rate limiter with exponential backoff and decorrelated jitter (Full Jitter algorithm) to prevent hammering state endpoints during recovery.
5. **Cryptographic Provenance:** Raw responses are hashed (`SHA-256`) and stored alongside HTTP response headers (`ETag`, `Last-Modified`, `Date`) to establish irrefutable evidentiary proof of receipt.

---

## 3. Adapter B — Permitted Public Web Adapter Specification

### 3.1 Purpose & Boundary
Adapter B is utilized when no official API exists, but authoritative legislative texts and ministerial orders are published on publicly accessible, unauthenticated government web portals.

### 3.2 Candidate Azerbaijani Regulatory Portals
1. **e-qanun.az:** Official Electronic Database of Normative Legal Acts operated by the Ministry of Justice of the Republic of Azerbaijan. Primary legal registry for the Tax Code, Law on Accounting, Labor Code, and presidential decrees.
2. **taxes.gov.az:** State Tax Service portal publishing tax administration guidelines, ministerial circulars, and tax classification schedules.
3. **maliyye.gov.az:** Ministry of Finance portal publishing the Single Chart of Accounts (*VHP*), national accounting standards, and public sector reporting regulations.
4. **cbar.az:** Central Bank portal publishing banking regulations, foreign exchange rules, and interest rate corridors.
5. **customs.gov.az:** State Customs Committee portal publishing foreign trade commodity nomenclatures and customs tariff rates.

### 3.3 Strict Legal & Technical Safeguards for Adapter B
Under Azerbaijani law (Criminal Code Articles 271–273 and Law "On Legal Protection of Databases"), automated web retrieval must be executed with extreme legal care. The following safeguards are hard-coded into Adapter B:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        ADAPTER B HARD SAFETY INVARIANTS                                │
├────────────────────────────────────────────────────────────────────────────────────────┤
│ 1. ACCESS PUBLIC INFORMATION ONLY:                                                     │
│    Zero access to password-protected, session-authenticated, or private portal zones. │
│                                                                                        │
│ 2. ZERO CAPTCHA OR ACCESS CONTROL EVASION:                                            │
│    Automated solving of CAPTCHAs, Cloudflare bypass scripts, cookie injection, or      │
│    IP proxy rotation is STRICTLY PROHIBITED. Bypassing a barrier trips a hard stop.   │
│                                                                                        │
│ 3. ZERO USER IMPERSONATION:                                                            │
│    Requests must identify CoreBase truthfully via custom User-Agent headers:           │
│    User-Agent: CoreBase-Regulatory-Monitor/1.0 (+https://corebase.solutions/bot)      │
│                                                                                        │
│ 4. POLITE, LOW-FREQUENCY OFF-PEAK POLLING:                                             │
│    Maximum 1 request per 15-30 seconds per domain. Polling executes during off-peak   │
│    hours (02:00 to 05:00 AZT). High-frequency crawling or bulk scraping is banned.    │
│                                                                                        │
│ 5. CONDITIONAL CACHED REQUESTS:                                                        │
│    Every HTTP request passes If-Modified-Since and If-None-Match headers. If HTTP 304 │
│    is returned, zero document body is downloaded.                                     │
│                                                                                        │
│ 6. CANONICAL DOM EXTRACTION:                                                           │
│    HTML layout boilerplate, banners, navigation menus, and scripts are stripped out    │
│    using deterministic DOM path extraction (Trafilatura/BeautifulSoup4) to prevent     │
│    website design changes from triggering false legal amendments.                     │
│                                                                                        │
│ 7. FAIL-CLOSED CIRCUIT BREAKER:                                                        │
│    Upon encountering HTTP 403, 429, or CAPTCHA challenges, the adapter trips to        │
│    BLOCKED status immediately, emits a critical audit event, and notifies compliance.  │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Adapter C — Official Document Import (Resilient Fallback)

### 4.1 Purpose & Use Criteria
Adapter C provides a resilient, secure fallback for circumstances where:
1. Automated web retrieval is prohibited by portal terms or blocked by technical firewalls.
2. Official APIs are unavailable or degraded.
3. Legislation is published solely as a certified scanned PDF, paper gazette (*Azərbaycan qəzeti*, *Qanunvericilik Toplusu*), or signed electronic container (`.edoc` / `.adoc`).

### 4.2 Supported Import Formats
- **PDF Documents:** Both digital text-layer PDFs and high-resolution scanned official gazettes (processed via local OCR pipeline: Tesseract 5 / PaddleOCR).
- **Structured XML / JSON Packages:** Standardized regulatory exchange formats.
- **HTML Snapshots:** Lawfully saved single-file HTML pages from official archives.
- **DOCX Official Drafts:** Official legislative drafts distributed by ministerial commissions.

### 4.3 Ingestion Validation Pipeline for Adapter C
To prevent malicious document injection or data corruption, all manual imports pass through a mandatory verification pipeline:

```
[Uploaded Document File]
          │
          ▼
[Step 1: Antivirus & Malware Scan (ClamAV / YARA rules)]
          │
          ▼
[Step 2: Cryptographic Hashing (SHA-256 Digest Computation)]
          │
          ▼
[Step 3: Provenance & Metadata Capture]
          │  - Uploader User ID & Role
          │  - Issuing State Body (Milli Məclis, Nazirlər Kabineti, etc.)
          │  - Official Publication Reference (Gazette Issue #, Date, Decree #)
          │  - Lawful Acquisition Confirmation Checkbox (Legal Audit Trail)
          ▼
[Step 4: Text Extraction & Normalization (PDF Text / OCR Engine)]
          │
          ▼
[Step 5: Canonical Document Registration (Enters Canonical Monitoring Pipeline)]
```

Once ingested and validated, an imported document enters the **identical downstream analysis and rule engine pipeline** as documents acquired via Adapter A or Adapter B.

---

## 5. Dynamic Source Switching & Routing Engine

### 5.1 Configurable Source Routing Protocol
CoreBase maintains a database-backed `RegulatorySourceRegistry` that governs which adapter is active for each legal jurisdiction and regulatory domain:

```python
# Conceptual Routing Logic (corebase_regulatory_sources.router)
from enum import Enum


class AdapterType(str, Enum):
    OFFICIAL_API = "OFFICIAL_API"
    PUBLIC_WEB = "PUBLIC_WEB"
    MANUAL_IMPORT = "MANUAL_IMPORT"


class SourceHealthState(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    PENDING_AUTHORIZATION = "PENDING_AUTHORIZATION"
    DISABLED = "DISABLED"
```

### 5.2 Routing Rules & Fail-Closed Invariants
1. **Preference Hierarchy:**
   - For any jurisdiction/domain, if an `OFFICIAL_API` adapter is registered, verified, and `HEALTHY`, it is the **primary active route**.
   - If no API exists, but a `PUBLIC_WEB` adapter has confirmed legal permission and is `HEALTHY`, the router selects `PUBLIC_WEB`.
   - If web access is blocked, legal authorization is uncertain, or network health fails, the router immediately **fails closed** to `MANUAL_IMPORT`.
2. **Zero Silent Downgrades to Unauthorized Scraping:** If an official API fails or is revoked, the system will **never** automatically fall back to scraping a protected portal. It falls back strictly to `MANUAL_IMPORT` and raises an administrative alert.
3. **Health Scoring & Circuit Breaking:**
   - If Adapter B receives 2 consecutive HTTP 429 (Rate Limit) or any HTTP 403 (Forbidden) response, its health state transitions to `BLOCKED`.
   - Polling ceases immediately. A `corebase.regulatory.source.blocked` event is emitted.
   - Re-enabling the source requires an administrator to verify terms and manually reset the circuit breaker.

---

## 6. Python Contracts & Data Schemas

The following Pydantic v2 schemas establish the strict contracts for the hybrid source layer:

```python
"""corebase_regulatory_sources.contracts — Strict Pydantic v2 Schemas."""

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class SourceProtocol(str, Enum):
    REST_API = "REST_API"
    XML_FEED = "XML_FEED"
    PUBLIC_WEB_HTML = "PUBLIC_WEB_HTML"
    MANUAL_IMPORT_FILE = "MANUAL_IMPORT_FILE"


class RegulatorySourceRecord(BaseModel):
    """Configuration record for an authoritative regulatory source."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(
        min_length=3, max_length=64, description="Unique source slug (e.g. az-eqanun-tax)"
    )
    jurisdiction: str = Field(
        default="AZ", min_length=2, max_length=2, description="ISO-3166-1 alpha-2"
    )
    authority_name: str = Field(
        min_length=2, description="E.g. Ministry of Justice / State Tax Service"
    )
    protocol: SourceProtocol
    base_url: HttpUrl | None = None
    adapter_class: str = Field(description="Fully qualified Python class path")
    poll_cron: str = Field(default="0 3 * * *", description="Cron schedule (default 03:00 AZT)")
    rate_limit_seconds: int = Field(default=30, ge=5, description="Min seconds between requests")
    is_legally_cleared: bool = Field(
        default=False, description="Explicit legal counsel authorization flag"
    )
    is_active: bool = Field(default=True)


class RawDocumentPayload(BaseModel):
    """Raw document as received by any adapter before normalization."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str
    retrieval_timestamp: datetime
    source_url: str | None = None
    raw_content: bytes
    content_mime_type: str = Field(min_length=3)
    http_headers: dict[str, str] = Field(default_factory=dict)
    provenance_metadata: dict[str, Any] = Field(default_factory=dict)


class CanonicalRegulatoryDocument(BaseModel):
    """Normalized, noise-stripped, cryptographically hashed legal document."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: str = Field(description="UUIDv7 or deterministic slug")
    source_id: str
    jurisdiction: str = "AZ"
    official_title: str
    issuing_authority: str
    document_type: Literal["LAW", "CODE", "PRESIDENTIAL_DECREE", "MINISTERIAL_ORDER", "REGULATION"]
    official_act_number: str | None = None
    adoption_date: date | None = None
    publication_date: date | None = None
    effective_date: date | None = None
    canonical_text: str = Field(
        description="Clean Markdown/text representation stripped of HTML noise"
    )
    content_sha256: str = Field(
        min_length=64, max_length=64, description="Hex digest of canonical_text"
    )
    source_adapter_used: Literal["ADAPTER_A_API", "ADAPTER_B_WEB", "ADAPTER_C_IMPORT"]
    provenance_hash: str = Field(description="HMAC/Digest of raw fetch metadata")
```

---

## 7. Relational Persistence Schema (PostgreSQL)

The source infrastructure persists metadata in global (system-level) tables in the `corebase_regulatory` schema:

```sql
-- PostgreSQL 16+ Global Regulatory Sources Schema
CREATE SCHEMA IF NOT EXISTS corebase_regulatory;

CREATE TABLE corebase_regulatory.sources (
    id VARCHAR(64) PRIMARY KEY,
    jurisdiction VARCHAR(2) NOT NULL DEFAULT 'AZ',
    authority_name TEXT NOT NULL,
    protocol VARCHAR(32) NOT NULL,
    base_url TEXT,
    adapter_class TEXT NOT NULL,
    poll_cron VARCHAR(32) NOT NULL DEFAULT '0 3 * * *',
    rate_limit_seconds INTEGER NOT NULL DEFAULT 30,
    is_legally_cleared BOOLEAN NOT NULL DEFAULT FALSE,
    health_state VARCHAR(32) NOT NULL DEFAULT 'PENDING_AUTHORIZATION',
    last_successful_fetch TIMESTAMPTZ,
    last_error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE corebase_regulatory.document_fetches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id VARCHAR(64) NOT NULL REFERENCES corebase_regulatory.sources(id),
    fetch_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    adapter_used VARCHAR(32) NOT NULL,
    source_url TEXT,
    http_status_code INTEGER,
    content_mime_type VARCHAR(64) NOT NULL,
    raw_sha256 CHAR(64) NOT NULL,
    raw_storage_uri TEXT NOT NULL, -- S3/Encrypted volume path
    canonical_sha256 CHAR(64) NOT NULL,
    is_change_detected BOOLEAN NOT NULL DEFAULT FALSE,
    audit_event_id UUID
);

CREATE TABLE corebase_regulatory.canonical_documents (
    id VARCHAR(128) PRIMARY KEY,
    source_id VARCHAR(64) NOT NULL REFERENCES corebase_regulatory.sources(id),
    official_title TEXT NOT NULL,
    issuing_authority TEXT NOT NULL,
    document_type VARCHAR(32) NOT NULL,
    official_act_number VARCHAR(64),
    publication_date DATE,
    effective_date DATE,
    version_number INTEGER NOT NULL DEFAULT 1,
    content_sha256 CHAR(64) NOT NULL,
    canonical_text TEXT NOT NULL,
    structural_ast JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_id, official_act_number, version_number)
);

CREATE INDEX idx_reg_docs_lookup ON corebase_regulatory.canonical_documents(source_id, effective_date);
CREATE INDEX idx_reg_docs_hash ON corebase_regulatory.canonical_documents(content_sha256);
```

---

## 8. International Extensibility (Country N+1)

The hybrid adapter design conforms strictly to ADR-0013 (Localization framework first):
- Adding a new country (e.g. Italy, Germany, Estonia, Turkey) requires **zero changes to the Platform Core or the Regulatory Ingestion Engine**.
- Each new country implements its own country-specific source adapters:
  - Italy: `corebase_regulatory_sources_it` connecting to the *Gazzetta Ufficiale* RSS/API and *Normattiva*.
  - Germany: `corebase_regulatory_sources_de` connecting to *Bundesgesetzblatt* open data.
  - Estonia: `corebase_regulatory_sources_ee` connecting to the *Riigi Teataja* XML API.
- All adapters output the identical `CanonicalRegulatoryDocument` Pydantic contract, entering the standardized local AI analysis and versioned rule pipeline.
