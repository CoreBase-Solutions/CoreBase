# COREBASE ERP — PHASE 8 AZERBAIJAN LEGAL & TAX VERIFICATION REPORT (V1)

**Audit Version:** 1.0.0  
**Audit Date:** 2026-10-17  
**Domain:** Azerbaijani Legal, Tax, Accounting & Regulatory Verification  
**Primary Legal Authorities Reviewed:**
- Tax Code of the Republic of Azerbaijan (*Azərbaycan Respublikasının Vergi Məcəlləsi*)
- Law on Accounting (*Mühasibat uçotu haqqında Qanun*, No. 716-IQ / No. 584-IIQ)
- Law on Legal Protection of Compilations of Data (*Məlumat toplularının hüquqi qorunması haqqında Qanun*, No. 755-IIQ)
- Law on Social Insurance (*Sosial sığorta haqqında Qanun*, No. 250-IQ)
- Law on Unemployment Insurance (*İşsizlikdən sığorta haqqında Qanun*, No. 765-VQD)
- Law on Medical Insurance (*Tibbi sığorta haqqında Qanun*, No. 771-IQ)
- Law on Cashless Settlements (*Nağdsız hesablaşmalar haqqında Qanun*, No. 461-VQD)
- Cabinet of Ministers Decision No. 556 of December 21, 2018 (Enterprise Classification)
- Official portals: `e-qanun.az`, `taxes.gov.az`, `maliyye.gov.az`, `cbar.az`

---

## 1. Executive Summary & Legal Mandate

CoreBase ERP targets Azerbaijani enterprises as its initial anchor market. In enterprise accounting software, statutory fidelity is non-negotiable: an erroneous tax rate, miscalculated social contribution bracket, or invalid electronic tax invoice format creates immediate fiscal penalties, tax audits, and operational liability for clients.

This verification report documents the independent statutory review of all tax, accounting, and regulatory claims in the Phase 8 specification suite. Every material statutory provision was cross-referenced against authentic gazettes published on `e-qanun.az` and the official publications of the State Tax Service under the Ministry of Economy.

---

## 2. Tax Code of the Republic of Azerbaijan: In-Depth Verification

### 2.1 2026 Personal Income Tax (PIT) Reform (Article 101.1-1)
- **Legislative Context:** Law No. 120-VIIQD enacted amendments to the Tax Code governing employment income in the non-oil/gas, private sector (*qeyri-dövlət qeyri-neft sektoru*).
- **Statutory Expiration:** The previous 7-year complete income tax exemption for monthly employment income up to 8,000 AZN (introduced 1 Jan 2019 under Article 101.1-1) expires on **31 December 2025**.
- **Enacted 2026 Brackets (Effective 1 January 2026):**
  $$\text{Income Tier 1: } \le 2,500.00\text{ AZN} \implies 3\%$$
  $$\text{Income Tier 2: } 2,500.01\text{ to }8,000.00\text{ AZN} \implies 75.00\text{ AZN} + 10\% \text{ of excess over } 2,500.00\text{ AZN}$$
  $$\text{Income Tier 3: } > 8,000.00\text{ AZN} \implies 625.00\text{ AZN} + 14\% \text{ of excess over } 8,000.00\text{ AZN}$$
- **Oil/Gas and Public Sector Carve-Out (Article 101.1):**
  Employees of oil and gas enterprises and public sector/state entities remain governed by Article 101.1:
  - $\le 2,500\text{ AZN} \implies 14\%$
  - $> 2,500\text{ AZN} \implies 350\text{ AZN} + 25\%$ on excess over 2,500 AZN.

### 2.2 Basic Monthly Tax Exemption (Article 102.1.6 vs. Erroneous 102.1.21 Citation)
- **Defect Identified (F-LEG-03):** Phase 8 documents originally cited `Article 102.1.21` for the basic monthly income tax allowance of 200 AZN (equal to one subsistence minimum / *yaşayış minimumu*).
- **Independent Verification:**
  - `Article 102.1.21` of the Tax Code exempts income of individuals working for registered residents of technology parks (IT park incentive).
  - The general statutory basic monthly allowance is codified exclusively in **Article 102.1.6**.
- **Crucial Statutory Limitation in Article 102.1.6:**
  > *"fiziki şəxsin əsas iş yerində hər hansı muzdlu işlə əlaqədar əldə edilən aylıq gəliri 2500 manatadək olduqda, ölkə üzrə yaşayış minimumunun 1 misli məbləğində"*
  - **Statutory Rule:** If an employee's monthly gross income at their primary workplace is **up to 2,500 AZN**, one living minimum (currently 200 AZN) is exempt from taxable income.
  - **Threshold Cliff:** If the employee's monthly gross income exceeds 2,500 AZN, **no 200 AZN deduction is permitted**. The exemption is 0.00 AZN.
- **Correction Applied:** Corrected citation in Document 004 and 012. Corrected test fixture in Document 010 (§3.3) for 5,000 AZN salary from 319 AZN to 325 AZN ($75 + 10\% \times (5000 - 2500)$).

### 2.3 Value Added Tax (VAT / ƏDV) Mechanics (Articles 153–175)
- **Standard Rate (Article 173):** 18% on taxable turnover and taxable imports.
- **VAT Registration Threshold (Article 218.1):** Consecutive 12-month taxable turnover exceeding **200,000 AZN** triggers mandatory standard VAT registration.
- **VAT Sub-Account / Deposit Account Requirement (Article 175.8 & 175.10):**
  - Entitlement to input VAT credit (*əvəzləşdirilən ƏDV*) requires two conditions:
    1. The cost of goods/services must be paid via non-cash bank transfer to the seller's commercial bank account.
    2. The VAT amount must be transferred exclusively between the buyer's and seller's dedicated **State Treasury VAT Deposit Accounts** (*ƏDV depozit hesabı*).
  - Input VAT paid in cash or via general bank transfer without the VAT deposit account mechanism is legally non-deductible.
  - CoreBase Ledger Requirement: Dedicated tracking accounts for VAT Deposit Clearing (`172-01` / `242-01`).

### 2.4 Corporate Profit Tax & Simplified Tax Regimes
- **Corporate Profit Tax (Article 105):** 20% on taxable profit (gross revenues minus documented allowable deductions under Chapter X).
- **Simplified Tax (Articles 218–221):**
  - 2% general turnover tax for eligible service/trading entities not exceeding the 200,000 AZN threshold.
  - Public catering (*ictimai iaşə*) entities exceeding 200,000 AZN turnover may elect simplified tax at 8% rate under Article 220.1-1.

---

## 3. Social Insurance, Medical Insurance & Mandatory Payroll Deductions

### 3.1 Mandatory State Social Insurance Contributions (*MDSS*)
Governed by the Law on Social Insurance No. 250-IQ (Article 14.3):

| Sector | Monthly Wage Tier | Employer Contribution | Employee Contribution | Total MDSS |
|---|---|---|---|---|
| **Non-Oil/Gas Private** | $\le 200.00\text{ AZN}$ | 15% | 10% | 25% |
| **Non-Oil/Gas Private** | $> 200.00\text{ AZN}$ | $30\text{ AZN} + 22\%$ on excess | $20\text{ AZN} + 15\%$ on excess | Progressive |
| **Oil/Gas & Public Sector** | All amounts | 22% | 3% | 25% |

### 3.2 Unemployment Insurance (*İşsizlikdən Sığorta*)
Governed by Law No. 765-VQD (Article 9):
- Employer Contribution: **0.5%** of gross payroll.
- Employee Deduction: **0.5%** of gross wages.

### 3.3 Mandatory Health Insurance (*İcbari Tibbi Sığorta*)
Governed by Law No. 771-IQ (Article 15-10):
- Monthly salary $\le 8,000.00\text{ AZN}$:
  - Employer: **1.0%**
  - Employee: **1.0%**
- Monthly salary portion $> 8,000.00\text{ AZN}$:
  - Employer: **0.5%** on excess
  - Employee: **0.5%** on excess

---

## 4. Cashless Settlements Act (Law No. 461-VQD)

Article 3.3 establishes strict monthly ceilings for cash transactions within a single calendar month:
- **VAT-Registered Taxpayers & Large Enterprises:** Cash disbursements (settlements with other business entities) may not exceed **30,000 AZN** per calendar month.
- **Other Taxpayers (Simplified / Micro):** Cash disbursements may not exceed **15,000 AZN** per calendar month.
- **ERP Invariant Requirement:** CoreBase Accounts Payable and Cashbook modules must enforce monthly running totals per tenant company, emitting hard blocking warnings when cash disbursements approach the statutory limit.

---

## 5. Enterprise Classification Criteria (Cabinet of Ministers Decision No. 556)

### 5.1 Verification of Enacted Regulation
- **Defect Identified (F-LEG-02):** Phase 8 specification originally referenced `Decision No. 515`.
- **Independent Verification:** The enacted statutory regulation is **Cabinet of Ministers Decision No. 556 of December 21, 2018** (*"Mikro, kiçik, orta və iri sahibkarlıq subyektlərinin bölgüsü meyarları"*).

### 5.2 Criteria Matrix

| Classification | Average Employee Headcount (Annual) | Annual Turnover / Income |
|---|---|---|
| **Micro Enterprise** | $\le 10$ persons | $\le 200,000.00\text{ AZN}$ |
| **Small Enterprise** | $11\text{ to }50$ persons | $200,000.01\text{ to }3,000,000.00\text{ AZN}$ |
| **Medium Enterprise** | $51\text{ to }250$ persons | $3,000,000.01\text{ to }30,000,000.00\text{ AZN}$ |
| **Large Enterprise** | $> 250$ persons | $> 30,000,000.00\text{ AZN}$ |

### 5.3 Statutory Rule of the Higher Indicator
Decision No. 556 §2 explicitly dictates:
> *"Sahibkarlıq subyektinin işçilərinin orta siyahı sayı və illik gəliri müxtəlif kateqoriyalara uyğun gəldikdə, sahibkarlıq subyekti **daha yüksək kateqoriyaya** aid edilir."*
- **Example:** An enterprise with 8 employees (Micro by headcount) but 500,000 AZN annual turnover (Small by revenue) **must be legally classified as Small**. CoreBase enterprise categorization logic must evaluate both metrics and select `max(category_by_headcount, category_by_turnover)`.

---

## 6. Electronic Tax Invoices (*e-Qaimə Faktura*) & Primary Documents

### 6.1 Tax Code Article 71-1 Mandate
- Electronic tax invoices are mandatory for all business-to-business (B2B) transactions.
- Invoices must be registered on the State Tax Service central information system (`e-taxes.gov.az`) within **5 calendar days** of dispatch/delivery of goods or performance of services.
- Mandatory invoice series: 2-character alpha series (e.g., `AA`, `AZ`) and unique sequential number up to 10 digits.

### 6.2 XML Schema & Signature Verification
- Invoices transmitted to the tax authority require digital signature via **ASAN İmza** (SIM-based mobile identity) or **Token-based E-İmza** issued by the Ministry of Digital Development and Transport (MDDT / BARS).
- Direct automated web submission requires mutual TLS or VPN gateway integration. Because public, unauthenticated submission REST APIs do not exist, CoreBase must implement the canonical STS XML export format adhering to STS XSD v1.8, allowing offline export and browser batch upload.

---

## 7. Legal Analysis of Automated Web Crawling & Database Protection

### 7.1 Law on Legal Protection of Databases (Law No. 755-IIQ)
- **Defect Reconciled (F-LEG-01):** Phase 8 documents incorrectly cited `No. 427-IIQ`. The authentic legislative act is **Law No. 755-IIQ of 14 September 2004** (*"Məlumat toplularının hüquqi qorunması haqqında"*).
- **Core Statutory Invariants:**
  - **Article 5 (Database Maker Rights):** The entity creating a database has the exclusive right to authorize extraction (*köçürmə*) or re-utilization (*təkrar istifadə*) of all or substantial parts of the database contents.
  - **Public Availability Distinction:** The fact that legislative portals (`e-qanun.az`, `taxes.gov.az`) make statutory texts accessible for public human reading does **not** grant third-party commercial software vendors an unconstrained right to systematically crawl, harvest, or mirror the database structure.
  - **Criminal Code Articles 271–273:** Unlawful access to computer information or bypassing protective measures (e.g. anti-bot tokens, CAPTCHAs) constitutes a criminal violation under Azerbaijani law.

### 7.2 Regulatory Status of Adapter B (Public Web Adapter)
- **Review Board Determination:** CoreBase cannot legally deploy Adapter B in an active production state against `e-qanun.az` or `taxes.gov.az` based solely on implied consent.
- **Formal Status Assigned:** **`AUTHORIZATION_UNVERIFIED`**.
- **Operational Requirement:** Adapter B must remain disabled in production configuration until written authorization or an official data-feed service level agreement is signed with the Ministry of Justice / State Tax Service. Adapter C (Official Document Manual Import) must be the primary operational path.

---

## 8. Government API Landscape & Technical Feasibility

| Government Institution | Target Domain | Published Status | Feasibility in CoreBase | Production Posture |
|---|---|---|---|---|
| **Central Bank of Azerbaijan (CBAR)** | Daily Foreign Exchange Rates | Public XML feed at `cbar.az/currencies/{DD.MM.YYYY}.xml` | **High Feasibility.** Open, HTTP GET, zero auth, highly reliable. | **APPROVED FOR ADAPTER A** |
| **State Tax Service (STS)** | e-Qaimə Registration & Invoicing | Closed portal (`e-taxes.gov.az`). No open public REST API for direct submissions. | **Low Feasibility for Direct API.** Requires bilateral enterprise VPN/ASAN gateway. | **XML EXPORT / IMPORT ONLY (Adapter C)** |
| **State Tax Service (STS)** | Taxpayer Registry Lookup (VÖEN validation) | Public web form with CAPTCHA protection. No open API. | **Medium Feasibility.** Automated lookup prohibited without API agreement. | **MANUAL LOOKUP / GATED** |
| **Ministry of Justice (Adliyyə Nazirliyi)** | `e-qanun.az` Legislative Acts | Public web portal. No public REST API feed. | **Unverified Crawling Rights.** | **AUTHORIZATION_UNVERIFIED (Gated)** |

---

## 9. Specialist Validation Backlog (CPA & Legal Sign-Off)

The following items are designated as requiring formal verification and written sign-off by a licensed Azerbaijani tax attorney and a certified auditor (MHMQ / IFRS certified) prior to production deployment:

1. **[VAL-01] 2026 PIT Reform Edge Cases:** Confirm tax treatment of multi-employer contracts and supplemental bonuses distributed in 2026 for fiscal year 2025 performance.
2. **[VAL-02] VAT Sub-Account Timing Offsets:** Confirm allowable grace period between vendor invoice payment and VAT deposit clearing transfer under Article 175.
3. **[VAL-03] Cashless Penalty Accruals:** Confirm whether ERP ledger should automatically accrue non-cash penalty provisions (Article 58.7) when monthly cashless ceilings are breached.
4. **[VAL-04] Fixed Asset Depreciation Methods:** Confirm tax allowable depreciation schedules under Tax Code Article 114 vs. IFRS component depreciation for commercial reporting.
5. **[VAL-05] Formal Scraping Authorization Request:** Prepare formal legal petition to the Ministry of Justice Legal Information Center regarding automated legislative change polling.
