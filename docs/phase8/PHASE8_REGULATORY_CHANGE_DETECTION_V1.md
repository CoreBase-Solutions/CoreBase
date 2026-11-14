# Phase 8 — Regulatory Change Detection Specification V1
## Canonical Ingestion + Article AST Parsing + SHA-256 Hashing + Structural Diffing

**Document Identifier:** `COREBASE-SPEC-PHASE8-016`  
**Status:** PROPOSED — READY FOR INDEPENDENT REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-17  
**Canonical Repository:** `C:\Users\Lenovo\Documents\CoreBase\CoreBase`  
**Governing ADRs:** ADR-0010, ADR-0013, ADR-0017, ADR-0018, Proposed ADR-0026  
**Primary Target Sources:** Official Acts Database (`e-qanun.az`), State Tax Service (`taxes.gov.az`), Ministry of Finance (`maliyye.gov.az`), Central Bank (`cbar.az`)  

---

## 1. Executive Summary & Purpose

A fundamental failure mode in automated compliance monitoring is conflating **website presentation changes** with **substantive statutory amendments**. If a government portal updates its CSS stylesheets, redesigns its navigation banner, or alters advertisement elements, naive text scrapers flag phantom legislative changes, overwhelming compliance officers with false positives.

Conversely, minor textual amendments in legal codes—such as altering a single digit in a tax bracket (e.g. changing 14% to 10%), shifting an effective date by one month, or adding a one-sentence exemption clause—have multi-million AZN implications for enterprise tax calculations.

The **CoreBase Regulatory Change Detection Engine** solves this challenge through a multi-stage deterministic pipeline:
1. Canonical noise-stripping and DOM-independent content normalization.
2. Hierarchical parsing of legal texts into a structured **Legislative Abstract Syntax Tree (AST)** down to individual article and paragraph nodes.
3. Node-level cryptographic hashing (`SHA-256`) to isolate precisely which articles changed.
4. Granular semantic diffing to classify the statutory nature of the amendment before invoking local AI analysis.

---

## 2. Ingestion & Anti-Layout-Noise Normalization Pipeline

The ingestion pipeline transforms raw HTTP responses or imported files into normalized, immutable canonical documents:

```
[Raw Inbound Document: HTML / XML / PDF / DOCX]
                       │
                       ▼
[STAGE 1: Boilerplate & Layout Extraction]
- Strips <header>, <footer>, <nav>, <script>, <style>, <aside>, banners.
- Uses Trafilatura & BeautifulSoup4 with verified portal DOM anchors:
  • e-qanun.az: div.document-content, div#act-body
  • taxes.gov.az: div.article-body, div.legislation-view
                       │
                       ▼
[STAGE 2: Unicode & Text Normalization]
- Converts all text to Unicode Normalization Form C (NFC).
- Normalizes Azerbaijani special characters: ə, Ə, ı, İ, ğ, Ğ, ö, Ö, ş, Ş, ç, Ç.
- Standardizes quotes (« », "", “ ”, ' ') into canonical double quotes ("").
- Collapses irregular spaces, non-breaking spaces (\u00A0), and multiple newlines.
                       │
                       ▼
[STAGE 3: Hierarchical AST Parsing]
- Parses legal structure into hierarchical tree nodes:
  BÖLMƏ (Part) -> FƏSİL (Chapter) -> MADDƏ (Article) -> HİSSƏ (Paragraph) -> BƏND (Sub-item).
                       │
                       ▼
[STAGE 4: Cryptographic Node Hashing]
- Computes SHA-256 digest for every individual Article node.
- Computes master root SHA-256 digest for the entire canonical legal act.
                       │
                       ▼
[STAGE 5: Delta Diffing Against Preceding Version]
- Compares new AST against the preceding committed version in PostgreSQL.
- IF root hash matches: Zero change detected -> Record fetch audit -> Terminate pipeline.
- IF root hash differs: Identify precisely which article hashes changed -> Emit Change Event.
```

---

## 3. Hierarchical Legislative Abstract Syntax Tree (AST)

Azerbaijani normative legal acts adhere to a formal drafting structure governed by the **Constitutional Law of the Republic of Azerbaijan "On Normative Legal Acts"** (*Normativ hüquqi aktlar haqqında Konstitusiya Qanunu*). The AST model mirrors this exact structure:

```
Document Root: "Azərbaycan Respublikasının Vergi Məcəlləsi"
 │
 ├── Part: "X Ümumi Hissə" (General Part)
 │    │
 │    └── Chapter: "VIII Fəsil. Gəlir Vergisi və Mənfəət Vergisi"
 │         │
 │         └── Article: "Maddə 101. Vergi dərəcələri" (Node Hash: e3b0c442...)
 │              │
 │              ├── Paragraph: "101.1. Neft-qaz sahəsində..."
 │              │
 │              └── Paragraph: "101.1-1. Neft-qaz sahəsində fəaliyyəti olmayan..."
 │                   │
 │                   ├── Item: "101.1-1.1. 2500 manatadək olduqda — 3 faiz"
 │                   ├── Item: "101.1-1.2. 2500 manatdan çox olduqda — 75 manat + 10%"
 │                   └── Item: "101.1-1.3. 8000 manatdan çox olduqda — 625 manat + 14%"
```

### Python AST Node Definition
```python
"""corebase_regulatory_monitor.ast — Legislative AST Model."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class LegislativeNode(BaseModel):
    """An individual node in the canonical legal act hierarchy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    node_id: str = Field(description="Hierarchical locator (e.g. art-101.1-1.2)")
    node_type: Literal["DOCUMENT_ROOT", "PART", "CHAPTER", "ARTICLE", "PARAGRAPH", "ITEM"]
    heading: str | None = None
    canonical_text: str = Field(min_length=1)
    node_sha256: str = Field(min_length=64, max_length=64)
    children: tuple["LegislativeNode", ...] = ()
```

---

## 4. Granular Change Classification Engine

When a difference in content hash is detected between document versions, the Change Detection Engine executes a node-by-node AST comparison to categorize the exact nature of the statutory change:

```python
from enum import Enum


class StatutoryChangeCategory(str, Enum):
    NEW_LEGISLATIVE_ACT = "NEW_LEGISLATIVE_ACT"
    ARTICLE_AMENDMENT = "ARTICLE_AMENDMENT"
    ARTICLE_REPEAL = "ARTICLE_REPEAL"
    EFFECTIVE_DATE_MODIFICATION = "EFFECTIVE_DATE_MODIFICATION"
    TRANSITIONAL_PROVISION_ADDED = "TRANSITIONAL_PROVISION_ADDED"
    TAX_RATE_MODIFICATION = "TAX_RATE_MODIFICATION"
    THRESHOLD_MODIFICATION = "THRESHOLD_MODIFICATION"
    NEW_EXEMPTION_OR_ALLOWANCE = "NEW_EXEMPTION_OR_ALLOWANCE"
    REPORTING_DEADLINE_CHANGE = "REPORTING_DEADLINE_CHANGE"
    DOCUMENT_FORMAT_SCHEMA_CHANGE = "DOCUMENT_FORMAT_SCHEMA_CHANGE"
    TAXPAYER_ELIGIBILITY_EXPANSION = "TAXPAYER_ELIGIBILITY_EXPANSION"
```

### Specific Detection Mechanics:
1. **Newly Published Acts:** Act number is not present in `corebase_regulatory.canonical_documents`.
2. **Amended Provisions:** An article node exists in both versions, but its `node_sha256` has changed. The engine generates a line-by-line unified diff and word-level character diff.
3. **Repealed Provisions (*Qüvvədən düşmüş*):** An article node present in version $N-1$ is either omitted or annotated with explicit repeal terminology (*"qüvvədən düşmüş hesab edilsin"*).
4. **Changed Effective Dates:** Text matching regex patterns for legal force (`/(\d{1,2}\s+[a-zçəıöşü]+\s+\d{4}-c[iü] il tarixdən qüvvəyə minir)/i`) reveals a modification in effective dates.
5. **Threshold & Rate Modifications:** Automated extraction of currency numbers (`AZN` / `manat`) and percentages (`%` / `faiz`) reveals changes in statutory ceilings (e.g. Cashless Law 15,000 AZN threshold or VAT 200,000 AZN threshold).

---

## 5. Monitoring Metadata Record & Python Contracts

Every monitored document version persists exhaustive metadata:

```python
"""corebase_regulatory_monitor.models — Strict Regulatory Change Models."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from corebase_regulatory_monitor.ast import LegislativeNode


class ArticleDelta(BaseModel):
    """Exact diff on an individual article node."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    article_identifier: str = Field(description="E.g. Maddə 101.1-1")
    change_type: Literal["ADDED", "MODIFIED", "REPEALED"]
    previous_sha256: str | None = None
    new_sha256: str | None = None
    previous_text: str | None = None
    new_text: str | None = None
    unified_diff: str = Field(description="GNU unified diff syntax")


class RegulatoryChangeEvent(BaseModel):
    """Domain event emitted when a verified legislative change is detected."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str
    source_id: str
    document_id: str
    official_title: str
    issuing_authority: str
    original_source_url: str | None = None
    publication_date: date | None = None
    adoption_date: date | None = None
    effective_date: date | None = None
    amendment_date: date | None = None
    repeal_date: date | None = None
    preceding_version: int
    new_version: int
    preceding_content_hash: str
    new_content_hash: str
    detected_at: datetime
    source_adapter: Literal["OFFICIAL_API", "PERMITTED_WEB", "MANUAL_IMPORT"]
    jurisdiction: str = "AZ"
    legal_status: Literal["IN_FORCE", "AMENDED", "REPEALED", "PENDING_EFFECTIVE"]
    total_articles_affected: int = Field(ge=1)
    article_deltas: tuple[ArticleDelta, ...]
```

---

## 6. Outage, Degraded State & Monitoring Visibility

A system that fails to monitor its regulatory sources cannot claim to be legally compliant. CoreBase enforces strict visibility and state degradation rules:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        REGULATORY MONITOR HEALTH STATE MACHINE                         │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│     [COMPLIANT_ACTIVE] (All sources polled successfully within freshness SLA)          │
│             │                                                                          │
│             │ (Network timeout / HTTP 5xx / Polling error > 24 hours)                  │
│             ▼                                                                          │
│     [DEGRADED_OUT_OF_SYNC]                                                             │
│     - System dashboard displays AMBER warning: "Tax sources unverified for 24h"        │
│     - Emits corebase.regulatory.source.degraded event                                  │
│     - Automatically triggers exponential retry with jitter                             │
│             │                                                                          │
│             │ (HTTP 403 / HTTP 429 / CAPTCHA challenge encountered)                    │
│             ▼                                                                          │
│     [BLOCKED_CIRCUIT_TRIPPED]                                                          │
│     - System dashboard displays RED alert: "Automated access blocked by portal"        │
│     - Automated polling CEASES immediately to avoid anti-bot escalation                │
│     - System forces manual document import mode (Adapter C)                            │
│     - Email & SMS alerts dispatched to CoreBase Compliance Officer                     │
│                                                                                        │
│   NON-NEGOTIABLE UI INVARIANT:                                                         │
│   CoreBase NEVER displays a green "Compliance Status: Up to date" indicator if any     │
│   authoritative source is in DEGRADED or BLOCKED state.                                │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 7. Relational Persistence Schema (PostgreSQL)

```sql
-- PostgreSQL 16+ Schema for Regulatory Monitoring & AST Storage
CREATE TABLE corebase_regulatory.document_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id VARCHAR(128) NOT NULL,
    source_id VARCHAR(64) NOT NULL REFERENCES corebase_regulatory.sources(id),
    version_number INTEGER NOT NULL,
    content_sha256 CHAR(64) NOT NULL,
    publication_date DATE,
    effective_date DATE,
    root_ast JSONB NOT NULL,
    raw_storage_uri TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, version_number)
);

CREATE TABLE corebase_regulatory.change_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id VARCHAR(64) NOT NULL REFERENCES corebase_regulatory.sources(id),
    document_id VARCHAR(128) NOT NULL,
    preceding_version INTEGER NOT NULL,
    new_version INTEGER NOT NULL,
    preceding_sha256 CHAR(64) NOT NULL,
    new_sha256 CHAR(64) NOT NULL,
    articles_affected_count INTEGER NOT NULL,
    article_deltas JSONB NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING_AI_ANALYSIS',
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_change_events_status ON corebase_regulatory.change_events(status, detected_at);
```
