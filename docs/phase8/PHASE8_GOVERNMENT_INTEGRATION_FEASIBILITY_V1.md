# Phase 8 — Government Integration Feasibility & Authorization Study V1

**Document Identifier:** `COREBASE-INT-AZ-PHASE8-004`  
**Status:** PROPOSED — EVIDENCE-BASED INTEGRATION ASSESSMENT  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing Policy:** CoreBase Architectural Invariants INV-07 (Verified Government Integrations Only) and INV-11 (Explicit Adapters with Vault Credentials)  

---

## 1. Government Integration Policy & Threat Model

In enterprise financial software operating in the Republic of Azerbaijan, a common failure pattern is attempting to automate government workflows through unauthorized web scraping, browser automation (headless Puppeteer/Selenium scripts), or reverse-engineering private portal sessions. 

CoreBase strictly establishes the following **immutable rules**:
1. **Never Treat an Accessible Web Endpoint as Legal Authorization:** The mere presence of an HTTP endpoint in the network inspector of a web portal does NOT constitute a legally authorized or SLA-backed API.
2. **Strict Ban on Portal Scraping & CAPTCHA Bypassing:** Automating logins, solving CAPTCHAs, or intercepting private session cookies for `e-taxes.gov.az`, `customs.gov.az`, or `e-sosial.az` is **strictly prohibited**. It violates the Criminal Code of the Republic of Azerbaijan (Chapter 30 on Computer Information Crimes), breaches portal Terms of Service, and creates massive legal, liability, and tenant security risks.
3. **Zero Plaintext Government Credentials:** Taxpayer certificates, private keys, ASAN İmza PINs, or gateway tokens must **never** be stored in database tables, config files, or application code. All cryptographic credentials sit in secure hardware or encrypted vault backends (`CredentialRef` per ADR-0018 / §18.2).
4. **Resilient Offline Fallbacks by Design:** Where direct, authorized API integration is unavailable or restricted, the platform must provide a first-class, officially sanctioned fallback using validated batch file exports (XML), compliant cryptographic signature containers (`.edoc` / `.adoc`), and authorized human-in-the-loop portal workflows.

---

## 2. Exhaustive Integration Target Feasibility Study

| # | Integration Target | Government Agency / Operator | Technical Mechanism Type | Public REST API Available? | Restricted / Licensed API? | Supported Offline Batch Format? | Verification & Authorization Status | Production Design Pattern for Phase 8 |
|---|---|---|---|---|---|---|---|---|
| **1** | **e-Qaimə Faktura** (Electronic Invoices) | State Tax Service under the Ministry of Economy (`taxes.gov.az` / `e-taxes.gov.az`) | Batch XML Upload / ASAN Doc Container / Restricted Web Services | **NO** | **YES (Restricted)** — Available only via bilateral agreement with STS for accredited software vendors. | **YES** — Official XML format published in *Lazımlı proqramlar*. Signed via AsanDoc as `.edoc`/`.adoc`. | `[VERIFIED-RESTRICTED-API / VERIFIED-OFFLINE-XML]` | **Primary:** Validated XML Export & AsanDoc Batch Signing workflow.<br>**Secondary Seam:** Restricted API Adapter ready for STS bilateral gateway onboarding. |
| **2** | **Tax Declarations (Bəyannamələr)** | State Tax Service (`e-taxes.gov.az`) | BTP (Bəyannamə Tərtibatı Proqramı) Package / Portal Form | **NO** | **NO (None public)** | **YES** — BTP `.xml` / `.pck` format for offline compilation and portal upload. | `[VERIFIED-OFFLINE-PACKAGE]` | Structured XML export matching BTP package specifications for manual upload through `e-taxes.gov.az`. |
| **3** | **ASAN İmza (Mobile ID)** | B.EST Solutions LLC / AsanDoc Consortium (`asanimza.az`) | SOAP / REST Protocol with Mutual TLS (mTLS) & IP Whitelisting | **NO (Not open/public)** | **YES (Regulated)** — Commercial/institutional agreement required with B.EST Solutions. | **YES** — AsanDoc desktop client (`asandoc.az`) for batch `.edoc` signing. | `[VERIFIED-REGULATED-GATEWAY / VERIFIED-OFFLINE-CLIENT]` | **Tier 1:** Out-of-band ASAN İmza REST signing adapter (via licensed gateway).<br>**Tier 2 Fallback:** AsanDoc desktop client batch signing package exporter. |
| **4** | **SİMA İmza (Cloud Biometric ID)** | AzInTelecom LLC under Ministry of Digital Development & Transport (`sima.az`) | Modern REST API / OAuth2 / PKCS#7 Container | **NO (Not public)** | **YES (Partner Program)** — Formal partnership agreement with AzInTelecom. Sandbox access granted on request. | **NO (Purely digital/cloud)** | `[VERIFIED-PARTNER-API]` | SİMA Cloud Signing Adapter in `corebase_government_integrations_az` communicating via mTLS with AzInTelecom. |
| **5** | **CBAR Daily FX Rates** | Central Bank of the Republic of Azerbaijan (`cbar.az`) | Public HTTP XML Feed (`https://cbar.az/currencies/DD.MM.YYYY.xml`) | **YES (Open XML Feed)** | **NO** (Completely public, zero authentication required). | **YES** (Static daily XML). | `[VERIFIED-PUBLIC-DATA]` | **Automated Daily Ingestion Job:** Scheduled background worker fetching official rates daily at 00:05 and 16:00 AZT. |
| **6** | **CBAR Open Finance Platform** | Central Bank of Azerbaijan (`openfinance.cbar.az`) | Open Banking REST APIs (PSD2 / Open Finance standard) | **NO (Not open to unlicenced apps)** | **YES (Regulated Sandbox)** — Open to licensed banks, payment organizations, and accredited AISPs/PISPs. | **NO** | `[VERIFIED-REGULATED-SANDBOX]` | Abstract `BankingProvider` port implemented as standard MT940/CAMT.053 file parser for Phase 8; Open Finance adapter placed behind licensed gateway seam. |
| **7** | **State Customs Committee (Gömrük)** | State Customs Committee (`customs.gov.az` / `e.customs.gov.az`) | Smart Customs Portal / Electronic Cargo Declaration | **NO** | **YES (Enterprise EDI)** — ASAN Login authenticated portal. | **YES** — Electronic Short Cargo Declaration (*Qısa İdxal Bəyannaməsi*) XML / PDF. | `[VERIFIED-PORTAL-ONLY]` | Manual / OCR import of Customs Declarations (*Gömrük Bəyannaməsi*) for import VAT and duty booking. |
| **8** | **EMAS / DSMF Employment System** | Ministry of Labour & Social Protection (`e-sosial.az` / EMAS) | Web Portal / Employment Contract Notification System | **NO** | **NO** (Restricted internal government network). | **NO** (Direct portal entry only). | `[VERIFIED-PORTAL-ONLY]` | CoreBase exports structured employee/contract onboarding CSV/Excel matching official EMAS bulk upload templates. |

---

## 3. Deep Dive: e-Qaimə Faktura Integration Architecture

### 3.1 Reality of e-Taxes Connectivity
The State Tax Service does not publish an open, unauthenticated REST API where any ERP system can post an invoice payload. Access to automated web services is strictly restricted to certified state platforms, regulated commercial banks, and enterprise partners under formal bilateral security and compliance agreements.

Therefore, building a solution that assumes a live REST endpoint `POST https://e-taxes.gov.az/api/v1/invoices` would be fraudulent engineering.

### 3.2 Dual-Mode Architectural Design for CoreBase

To provide immediate, lawful production capability while remaining future-proof, `corebase_einvoice_az` is designed in two complementary tiers:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                          COREBASE E-QAIMƏ SUBSYSTEM ARCHITECTURE                       │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│   [Draft Customer Invoice (CoreBase)]                                                  │
│                    │                                                                   │
│                    ▼                                                                   │
│   [e-Qaimə Transformation & XSD Schema Validation]                                     │
│                    │                                                                   │
│         ┌──────────┴────────────────────────────────────────┐                          │
│         ▼                                                   ▼                          │
│  ┌─────────────────────────────────────────┐  ┌─────────────────────────────────────┐  │
│  │   MODE 1: ASYNC BATCH & SIGNED EXPORT   │  │    MODE 2: DIRECT REST GATEWAY      │  │
│  │          (IMMEDIATELY AVAILABLE)        │  │       (RESERVED ACCREDITED SEAM)    │  │
│  ├─────────────────────────────────────────┤  ├─────────────────────────────────────┤  │
│  │ 1. Generates official STS-compliant XML │  │ 1. Sends payload to licensed STS    │  │
│  │ 2. Wraps into .edoc/.adoc container     │  │    gateway over mTLS                │  │
│  │ 3. User signs via AsanDoc or SİMA app   │  │ 2. Triggers mobile push signature   │  │
│  │ 4. Batch uploaded to e-taxes.gov.az     │  │    via ASAN İmza (PIN2)             │  │
│  │ 5. System ingests official ACK / series │  │ 3. Receives official registration   │  │
│  │    number to lock the ledger record.    │  │    number and timestamp live.       │  │
│  └─────────────────────────────────────────┘  └─────────────────────────────────────┘  │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

#### Detailed Workflow for Mode 1 (Production Baseline):
1. **Invoice Finalization:** In CoreBase, the user finalizes a Customer Invoice. The system determines that an e-Qaimə is required under Tax Code Article 71-1.
2. **XML Payload Generation:** The system maps invoice line items, party VÖENs, bank details, and commodity codes into the official State Tax Service XML structure.
3. **Local Schema Validation:** The XML is validated against the official XSD schema (enforcing field lengths, UTF-8 escaping, and tax breakdown rules).
4. **Digital Signing Workflow:**
   - If SİMA integration is active: The hash of the XML is sent to AzInTelecom's API, prompting the authorized chief accountant's mobile app for biometric confirmation.
   - If ASAN İmza is used: The XML package is signed using the AsanDoc desktop suite or local PKCS#11 applet.
5. **Portal Synchronization:** The signed container is imported into `e-taxes.gov.az` under *Onlayn kargüzarlıq və e-VHF*. Once approved, the official Serie and Number (e.g., `AA-1234567`) is recorded back into CoreBase, binding the internal invoice to the statutory e-Qaimə.

---

## 4. Deep Dive: Digital Signature (ASAN İmza & SİMA) Protocols

### 4.1 B.EST Solutions ASAN İmza Protocol
- **Cryptographic Trust Model:** The user's private key is stored inside an EAL5+ certified SIM card crypto-applet. The software cannot extract the key.
- **Protocol:** Out-of-band push notification.
- **Lifecycle:**
  1. CoreBase calculates `SHA-256` hash of the document: $H = \text{SHA256}(D)$.
  2. CoreBase sends request to B.EST gateway via mTLS:
     ```json
     {
       "phoneNumber": "+99450XXXXXXX",
       "nationalId": "1ABC234",
       "operation": "SIGN",
       "dataHash": "E3B0C442...",
       "hashAlgorithm": "SHA256",
       "displayText": "CoreBase e-Qaimə #INV-2026-001 Təsdiqi"
     }
     ```
  3. The gateway returns a 4-digit verification code (e.g. `4812`).
  4. The user's mobile displays the code and prompt. The user verifies the code and enters **PIN2** on their phone.
  5. The gateway notifies CoreBase via webhook or polling, returning the X.509 certificate and PKCS#7 detached signature.

### 4.2 AzInTelecom SİMA İmza Protocol
- **Cryptographic Trust Model:** Cloud HSM holding user certificate, authorized via facial biometric authentication on the SİMA mobile application.
- **Protocol:** REST API over HTTPS with OAuth2 token exchange and mTLS client certificates.
- **Lifecycle:**
  1. CoreBase registers document signature intent and receives a signing session UUID and QR/Push payload.
  2. The authorized signatory receives a push notification on their registered smartphone.
  3. Biometric face verification occurs on the device.
  4. SİMA Cloud HSM generates a qualified digital signature compliant with the Law of the Republic of Azerbaijan "On Electronic Signature and Electronic Document" No. 630-IIQ.
  5. CoreBase downloads the signature container and seals the document.

---

## 5. Official FX Rate Automated Feed (CBAR)

### 5.1 Protocol Specification
- **Endpoint:** `https://cbar.az/currencies/{DD.MM.YYYY}.xml`
- **Method:** HTTP `GET`
- **Authentication:** None (Public Open Government Data)
- **Format:** XML
- **Frequency:** Published once daily on banking days around 16:00 AZT (taking effect for the subsequent day).
- **XML Structure:**
  ```xml
  <ValCurs Date="15.10.2026" Name="Azərbaycan Respublikasının Mərkəzi Bankının rəsmi məzənnələri" Description="...">
    <ValType Type="Xarici valyutalar">
      <Valute Code="USD">
        <Nominal>1</Nominal>
        <Name>1 ABŞ dolları</Name>
        <Value>1.7000</Value>
      </Valute>
      <Valute Code="EUR">
        <Nominal>1</Nominal>
        <Name>1 Avro</Name>
        <Value>1.8452</Value>
      </Valute>
    </ValType>
  </ValCurs>
  ```
### 5.2 Failure Handling & Non-Banking Day Rule
- When the endpoint returns HTTP 404 or a holiday calendar indicates CBAR is closed, the system automatically replicates the most recent published working day's rate (in full compliance with Tax Code Article 68).
- Every ingested rate is stored in `accounting_exchange_rates` with an immutable audit timestamp and source URL.

---

## 6. Government Integration Authorization Backlog

Prior to claiming live automated submission to any government server, the following administrative milestones must be completed:

| Regulatory Body | Required Legal Agreement | Current Status | Blocker for Phase 8 Baseline? |
|---|---|---|---|
| **State Tax Service (DVX)** | Bilateral Gateway Testing Agreement & Security Audit for Direct e-Qaimə API | Not Initiated (requires enterprise legal entity sponsorship) | **NO** — Phase 8 operates lawfully via verified XML export and portal synchronization. |
| **B.EST Solutions LLC** | Commercial Service Agreement for ASAN İmza Enterprise Gateway Integration | Not Executed (requires commercial tenant contract) | **NO** — Desktop AsanDoc container signing serves as immediate production fallback. |
| **AzInTelecom LLC** | SİMA Enterprise Integration Agreement | Not Executed (requires commercial onboarding) | **NO** — Supported via standard external signature import workflow. |
| **Central Bank (CBAR)** | Open Finance AISP / PISP Regulatory Sandbox License | Unlicensed | **NO** — Standard MT940 bank file reconciliation is the Phase 8 baseline. |
