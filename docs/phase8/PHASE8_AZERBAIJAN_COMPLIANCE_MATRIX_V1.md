# Phase 8 — Azerbaijan Regulatory & Tax Compliance Matrix V1

**Document Identifier:** `COREBASE-REG-AZ-PHASE8-003`  
**Status:** PROPOSED — EVIDENCE-BACKED REGULATORY SPECIFICATION  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Primary Authorities:** State Tax Service (`taxes.gov.az`), Ministry of Finance (`maliyye.gov.az`), Central Bank (`cbar.az`), Official Legal Acts Database (`e-qanun.az`)  

---

## 1. Regulatory Context & Enterprise Classification

Azerbaijani statutory accounting and tax obligations are not uniform across all businesses. Under the **Law of the Republic of Azerbaijan "On Accounting"** (*Mühasibat uçotu haqqında Qanun*) and **Cabinet of Ministers Decision No. 556 dated December 21, 2018** ("Criteria for division of micro, small, medium and large business entities"), commercial entities are classified into four tiers based on annual turnover and average employee headcount (where the higher of the two indicators determines the enterprise category):

| Enterprise Category | Headcount Threshold | Annual Turnover Threshold | Applicable Financial Reporting Standards | Statutory Chart of Accounts (CoA) |
|---|---|---|---|---|
| **Micro Enterprise** (*Mikro sahibkarlıq*) | Up to 10 employees | $\le 200,000\text{ AZN}$ | Simplified Accounting Rules approved by Ministry of Finance | Simplified CoA or National Standards |
| **Small Enterprise** (*Kiçik sahibkarlıq*) | 11 – 50 employees | $200,001 – 3,000,000\text{ AZN}$ | National Accounting Standards for Small Entities (*KS MMUS*) or IFRS for SMEs | Single Chart of Accounts (*Vahid Hesablar Planı - VHP*) |
| **Medium Enterprise** (*Orta sahibkarlıq*) | 51 – 250 employees | $3,000,001 – 30,000,000\text{ AZN}$ | IFRS for SMEs (*MMSİ üzrə MMUS*) or Full IFRS | Single Chart of Accounts (*Vahid Hesablar Planı - VHP*) |
| **Large Enterprise & PIEs** (*İri və İƏQ*) | > 250 employees | $> 30,000,000\text{ AZN}$ | **Full International Financial Reporting Standards (IFRS / BMHS)** | Single Chart of Accounts (*Vahid Hesablar Planı - VHP*) |

*Public Interest Entities (PIEs / İctimai Əhəmiyyətli Qurumlar)*, including credit institutions, insurance companies, investment funds, and state-owned enterprises, are legally mandated to apply Full IFRS regardless of size. Under Decision No. 556, newly established entities are classified exclusively by employee headcount during their first operating year.

---

## 2. Authoritative Compliance Matrix

The following matrix records all verified material statutory accounting, tax, payroll, and banking requirements governing Azerbaijani legal entities, cross-referenced with CoreBase architecture and implementation controls.

```
LEGEND FOR EVIDENCE STATUS:
- [VERIFIED-STATUTE]: Verified against current enacted legislation on e-qanun.az or taxes.gov.az.
- [VERIFIED-AMENDMENT-2026]: Verified against enacted legislative amendments effective January 1, 2026.
- [VERIFIED-REGULATION]: Verified against published ministerial or Central Bank regulatory orders.
- [PENDING-PRACTICE-VALIDATION]: Enacted in law, but specific administrative filing nuance requires formal CPA validation.
```

---

### Category A: General Accounting & Recordkeeping Legislation

#### REQ-AZ-ACC-001: General Accounting & Double-Entry Principle
- **Description:** All commercial organizations in Azerbaijan must maintain accounting records using the double-entry bookkeeping system (*ikili yazılış sistemi*) based on documented economic transactions.
- **Applicable Legal Authority:** Law of the Republic of Azerbaijan "On Accounting" No. 716-IQ (with major revisions under No. 1140-VQD).
- **Source URL:** [https://e-qanun.az/framework/46944](https://e-qanun.az/framework/46944)
- **Relevant Article:** Articles 3, 4, and 8.
- **Applicable Business Category:** All legal entities (LLC/MMC, JSC/ASC/QSC, Cooperatives, Branches).
- **Effective Date:** Active (latest revision effective from 2019-01-01).
- **Modification/Repeal Status:** Fully in force.
- **Affected CoreBase Functionality:** `corebase_accounting` posting engine, journal line tables, debit/credit balancing validator.
- **Implementation Implications:** CoreBase must reject any unbalanced journal entry. Single-entry bookkeeping is strictly prohibited for corporate accounts.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Professional accountant review.

#### REQ-AZ-ACC-002: Single Chart of Accounts (Vahid Hesablar Planı - VHP)
- **Description:** Application of the unified 3-digit Chart of Accounts approved by the Ministry of Finance, structured into 9 asset, liability, equity, revenue, and expense classes.
- **Applicable Legal Authority:** Ministry of Finance Collegium Decision No. Q-01 on Approval of the Single Chart of Accounts.
- **Source URL:** [https://maliyye.gov.az/](https://maliyye.gov.az/) / [https://e-qanun.az/](https://e-qanun.az/)
- **Relevant Article:** Instructions on the Application of the Chart of Accounts.
- **Applicable Business Category:** Small, Medium, Large enterprises, and PIEs. Micro enterprises may use simplified CoA.
- **Effective Date:** Active (mandatory implementation phased since 2019).
- **Modification/Repeal Status:** Fully in force.
- **Affected CoreBase Functionality:** `corebase_accounting_az` seed templates, account hierarchy validation.
- **Implementation Implications:** Seed templates must populate Class 1 (Non-current assets), Class 2 (Current assets), Class 3 (Equity), Class 4 (Non-current liabilities), Class 5 (Current liabilities), Class 6 (Revenues), Class 7 (Expenses), Class 8 (Discontinued operations), and Class 9 (Off-balance sheet accounts).
- **Evidence Status:** `[VERIFIED-REGULATION]`
- **Remaining Legal Uncertainties:** Industry-specific sub-accounts (e.g. construction, agriculture) have specialized guidelines.
- **Required Specialist Validation:** Senior Azerbaijani Chief Accountant validation of account mapping.

#### REQ-AZ-ACC-003: Accounting Document Retention & Primary Documents
- **Description:** Primary accounting documents, register books, financial reports, and tax declarations must be retained in a readable, unalterable form for a minimum of 5 years following the reporting year.
- **Applicable Legal Authority:** Law on Accounting (Article 14) and Tax Code of the Republic of Azerbaijan (Article 57.1).
- **Source URL:** [https://e-qanun.az/framework/46944](https://e-qanun.az/framework/46944)
- **Relevant Article:** Article 14 (Accounting Law); Article 57.1 (Tax Code).
- **Applicable Business Category:** All taxpayers.
- **Effective Date:** Active.
- **Modification/Repeal Status:** Fully in force.
- **Affected CoreBase Functionality:** Storage service, database deletion policies, audit logs, backup retention.
- **Implementation Implications:** CoreBase must revoke hard deletes on posted financial documents and provide tamper-evident archives.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** Requirements for cloud-hosted data residency when physical documents are scanned.
- **Required Specialist Validation:** Legal counsel validation on electronic archiving standards.

---

### Category B: Value Added Tax (ƏDV) & Administration

#### REQ-AZ-TAX-001: Value Added Tax (VAT) Registration Threshold & Standard Rate
- **Description:** Mandatory registration as a VAT taxpayer when taxable transactions exceed 200,000 AZN in any consecutive 12-month period. Standard VAT rate is 18%.
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Article 155.1 (Registration threshold), Article 159 (Standard rate 18%), Article 160 (Reporting period).
- **Applicable Business Category:** Commercial entities exceeding threshold or voluntarily registered.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, invoice calculation, 12-month trailing turnover monitor.
- **Implementation Implications:** Continuous turnover calculation service warning tenant administrators as turnover approaches 200,000 AZN. Automated 18% calculation with rounding to nearest *qəpik*.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Tax specialist confirmation.

#### REQ-AZ-TAX-002: Mandatory VAT Deposit Account (ƏDV Depozit Hesabı)
- **Description:** For inter-business transactions between VAT payers, the VAT amount must be remitted directly to the counterparty's specific VAT deposit sub-account at the State Treasury. If VAT is not settled via the VAT deposit account, input VAT (*əvəzləşdirilən ƏDV*) cannot be offset/credited against output VAT.
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Article 175.1, 175.8.
- **Applicable Business Category:** All VAT-registered taxpayers.
- **Effective Date:** Active.
- **Modification/Repeal Status:** Fully in force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, banking/payment disbursement, vendor bill reconciliation.
- **Implementation Implications:** CoreBase must split vendor bill payments into two payment lines: (1) Base amount to vendor commercial IBAN; (2) VAT amount to vendor VAT sub-account at Treasury. Input VAT remains in account `241.2 (Unconfirmed Input VAT)` until Treasury payment confirmation is attached.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** CPA / Tax Advisor confirmation of journal entries.

#### REQ-AZ-TAX-003: VAT Zero-Rating and Statutory Exemptions
- **Description:** Certain transactions are taxed at 0% (exports of goods/services under Art. 165, international transit, diplomatic missions) or exempt from VAT (Art. 164: financial services, certain medical services, educational equipment).
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Articles 164 and 165.
- **Applicable Business Category:** Exporters, financial institutions, eligible service providers.
- **Effective Date:** Active (subject to annual statutory exemption list updates).
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, e-Qaimə document type determination.
- **Implementation Implications:** Tax rule provider must tag line items with specific Tax Code exemption codes for e-Qaimə XML serialization.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** Temporary agricultural and industrial park exemptions require periodic review.
- **Required Specialist Validation:** Annual tax schedule review.

---

### Category C: Corporate Profit Tax & Simplified Tax

#### REQ-AZ-TAX-004: Corporate Profit Tax (Mənfəət Vergisi)
- **Description:** Standard corporate profit tax rate is 20% on taxable profit (gross revenues minus allowable deductible business expenses under Chapter X of the Tax Code).
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Articles 103, 104, 105, 106, 108–119.
- **Applicable Business Category:** Legal entities under the general tax regime.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, P&L statement, tax closing entries, expense deductibility tagging.
- **Implementation Implications:** Accounting accounts must track non-deductible expenses (*vergitutma məqsədləri üçün nəzərə alınmayan xərclər*) separately (e.g. representation expenses above statutory norms, fines, undocumented cash payouts) to compute tax profit from accounting profit.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Senior Tax Consultant validation of permanent/temporary differences.

#### REQ-AZ-TAX-005: Quarterly Advance Corporate Tax Payments (Cari Vergi Ödəmələri)
- **Description:** Taxpayers must remit quarterly advance profit tax payments by the 15th of the month following each calendar quarter, based on previous year tax liability or current quarter turnover percentage.
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Article 151.
- **Applicable Business Category:** Corporate profit tax payers.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, tax calendar reminders, quarterly liability estimation.
- **Implementation Implications:** System provides calculation worksheet for advance payment method 1 (prior year ratio) vs method 2 (quarterly turnover).
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Tax accountant validation.

#### REQ-AZ-TAX-006: Simplified Tax Regime (Sadələşdirilmiş Vergi)
- **Description:** Non-VAT registered small businesses with annual turnover under 200,000 AZN pay a 2% turnover tax on gross receipts. Specific sectors (e.g., passenger/cargo transport, catering) have distinct fixed or percentage rates (8% for catering in Baku).
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/az/page/vergi-mecellesi](https://www.taxes.gov.az/az/page/vergi-mecellesi)
- **Relevant Article:** Articles 218, 219, 220, 221.
- **Applicable Business Category:** Eligible micro businesses and specific designated activities.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_tax_az`, quarterly simplified tax declaration generator.
- **Implementation Implications:** Replaces Profit Tax and VAT calculations when activated for a company; revenue accounts trigger 2% quarterly accrual.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** Ineligibility criteria (wholesalers, service providers to other taxpayers under Art. 218.5.10).
- **Required Specialist Validation:** Legal counsel validation of tenant eligibility settings.

---

### Category D: Payroll, Income Tax & Social Deductions (2026 Baseline)

#### REQ-AZ-PAY-001: Personal Income Tax on Employment (Article 101.1-1 Reform)
- **Description:** The 7-year total income tax exemption on non-oil/gas private sector monthly wages up to 8,000 AZN expired on December 31, 2025. Effective **January 1, 2026**, non-oil/gas private sector employment income is taxed under new statutory progressive tiers:
  - Monthly income up to 2,500 AZN: **3%** (with 200 AZN basic allowance under Article 102.1.6 applied strictly where monthly taxable income does not exceed 2,500 AZN at the primary workplace; if monthly income exceeds 2,500 AZN, the 200 AZN exemption is legally non-applicable).
  - Monthly income between 2,500.01 AZN and 8,000 AZN: **75 AZN + 10%** of the amount exceeding 2,500 AZN.
  - Monthly income exceeding 8,000 AZN: **625 AZN + 14%** of the amount exceeding 8,000 AZN.
  *(Oil/gas and public sector remains 14% up to 2,500 AZN; 350 AZN + 25% on excess).*
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan, Law on Amendments to the Tax Code effective 2026-01-01.
- **Source URL:** [https://www.taxes.gov.az/](https://www.taxes.gov.az/) / [https://e-qanun.az/](https://e-qanun.az/)
- **Relevant Article:** Article 101.1-1, Article 102.1.6.
- **Applicable Business Category:** All employers (distinguished by sector: non-oil private vs oil/public).
- **Effective Date:** **2026-01-01** (Next tier shifts: 5% in 2027; 7% in 2028).
- **Modification/Repeal Status:** Verified enacted amendment.
- **Affected CoreBase Functionality:** `corebase_payroll_az`, payroll tax calculation engine, effective-dating rules.
- **Implementation Implications:** Payroll engine must evaluate sector tag, primary workplace flag, and date interval. When gross salary exceeds 2,500 AZN, Article 102.1.6 basic exemption must be excluded from calculation. Historical 2025 calculations evaluate 0% up to 8,000 AZN, while 2026+ pay runs execute the progressive schedule.
- **Evidence Status:** `[VERIFIED-AMENDMENT-2026]`
- **Remaining Legal Uncertainties:** Exact documentation required for claiming additional personal exemptions under Article 102 (e.g. war veterans, dependents).
- **Required Specialist Validation:** Certified Azerbaijani Payroll Specialist verification.

#### REQ-AZ-PAY-002: Mandatory State Social Insurance (MDSS / DSMF)
- **Description:** Statutory contributions to the State Social Protection Fund on gross monthly salary:
  - *Non-oil/gas private sector:*
    - Up to 200 AZN: Employer pays **22%**, Employee pays **3%** (Total 25%).
    - 200.01 AZN to 8,000 AZN: Employee pays **6 AZN + 10%** of excess over 200 AZN; Employer pays **44 AZN + 15%** of excess over 200 AZN.
    - Exceeding 8,000 AZN (2026 reform): Employee pays **786 AZN + 10%** on excess; Employer pays **1,214 AZN + 11%** on excess.
  - *Oil/gas & public sector:* Employer 22%, Employee 3% across total salary.
- **Applicable Legal Authority:** Law of the Republic of Azerbaijan "On Social Insurance" No. 250-IQ.
- **Source URL:** [https://dsmf.gov.az/](https://dsmf.gov.az/) / [https://e-qanun.az/framework/46948](https://e-qanun.az/framework/46948)
- **Relevant Article:** Article 14.
- **Applicable Business Category:** All employers.
- **Effective Date:** Active (2026 tier adjustments enacted).
- **Modification/Repeal Status:** Verified enacted amendment.
- **Affected CoreBase Functionality:** `corebase_payroll_az`, GL payroll journal posting.
- **Implementation Implications:** Exact dual-liability calculation: Employer contribution debited to Salary Expense (711.1) and credited to Social Insurance Payable (534); Employee contribution deducted from gross salary and credited to 534.
- **Evidence Status:** `[VERIFIED-AMENDMENT-2026]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Payroll accountant sign-off.

#### REQ-AZ-PAY-003: Unemployment Insurance (İşsizlikdən Sığorta)
- **Description:** Mandatory contribution of **0.5%** by employer and **0.5%** by employee on gross payroll.
- **Applicable Legal Authority:** Law of the Republic of Azerbaijan "On Unemployment Insurance" No. 765-VQ.
- **Source URL:** [https://e-qanun.az/framework/35882](https://e-qanun.az/framework/35882)
- **Relevant Article:** Article 9.
- **Applicable Business Category:** All employers and employees.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_payroll_az`, GL journal postings.
- **Implementation Implications:** Separate liability account (535.1) tracking for monthly electronic settlement.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Standard payroll audit.

#### REQ-AZ-PAY-004: Compulsory Health Insurance (İcbari Tibbi Sığorta - İTS)
- **Description:** Mandatory medical insurance contributions:
  - *Non-oil/gas private sector:* **1%** employer and **1%** employee on monthly salary up to 8,000 AZN; **0.5%** each on the amount exceeding 8,000 AZN.
  - *Oil/gas & public sector:* **2%** employer and **2%** employee across full salary.
- **Applicable Legal Authority:** Law of the Republic of Azerbaijan "On Medical Insurance" No. 770-VQ.
- **Source URL:** [https://its.gov.az/](https://its.gov.az/) / [https://e-qanun.az/framework/46949](https://e-qanun.az/framework/46949)
- **Relevant Article:** Article 15-10.
- **Applicable Business Category:** All employers.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_payroll_az`, GL journal postings.
- **Implementation Implications:** Separate liability account (535.2) tracking for monthly electronic settlement.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Standard payroll audit.

---

### Category E: Cash & Banking Regulations

#### REQ-AZ-BNK-001: Law on Cashless Settlements (Nağdsız Hesablaşmalar) Limits
- **Description:** Physical cash settlements between legal entities or individual entrepreneurs are subject to strict monthly cumulative volume ceilings:
  - VAT-registered taxpayers and entities with average monthly turnover > 200,000 AZN: Maximum **15,000 AZN** per calendar month.
  - Other taxpayers (simplified tax payers): Maximum **30,000 AZN** per calendar month.
  - Mandatory cashless transactions: All salaries, tax and customs payments, utility fees, loans, and payments to non-registered individuals.
  - Financial sanctions under Tax Code Art. 58.7: 10% on first violation, 20% on second, 40% on third+.
- **Applicable Legal Authority:** Law of the Republic of Azerbaijan "On Cashless Settlements" No. 461-VQ; Tax Code Article 58.7.
- **Source URL:** [https://e-qanun.az/framework/34552](https://e-qanun.az/framework/34552)
- **Relevant Article:** Articles 3, 4 (Cashless Law); Article 58.7 (Tax Code).
- **Applicable Business Category:** All legal entities and individual entrepreneurs.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_accounting_az`, cash register (*kassa*) disbursement controls.
- **Implementation Implications:** Hard policy gatekeeper blocking cash disbursements that exceed the monthly 15,000 / 30,000 AZN quota; strict ban on cash salary payments in the payroll disbursement workflow.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** Specific retail exceptions (e.g. agricultural market procurement).
- **Required Specialist Validation:** Legal counsel validation.

#### REQ-AZ-BNK-002: Official Central Bank Daily Exchange Rates (CBAR FX)
- **Description:** Financial statements, tax calculations, and foreign-currency accounting must reflect official exchange rates published by the Central Bank of the Republic of Azerbaijan (*Azərbaycan Respublikasının Mərkəzi Bankı - CBAR*) for the transaction date.
- **Applicable Legal Authority:** Law "On Central Bank", Tax Code Article 68, Law on Accounting.
- **Source URL:** [https://www.cbar.az/](https://www.cbar.az/) / Public XML feed: `https://cbar.az/currencies/DD.MM.YYYY.xml`
- **Relevant Article:** Article 68 (Tax Code).
- **Applicable Business Category:** All entities executing foreign currency transactions.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_government_integrations_az`, multi-currency revaluation engine.
- **Implementation Implications:** Daily automated sync pulling official rates for USD, EUR, GBP, RUB, TRY, CNY; fall back to previous working day rate on non-banking days.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** None.
- **Required Specialist Validation:** Banking operations verification.

---

### Category F: Electronic Invoicing & Digital Signatures

#### REQ-AZ-EIN-001: Mandatory Electronic Tax Invoicing (e-Qaimə Faktura)
- **Description:** Goods shipments, service deliveries, and advance payments between taxpayers must be documented by an electronic tax invoice (*e-Qaimə faktura*) issued through the State Tax Service system within 5 days of delivery.
- **Applicable Legal Authority:** Tax Code of the Republic of Azerbaijan.
- **Source URL:** [https://www.taxes.gov.az/](https://www.taxes.gov.az/) / [https://e-taxes.gov.az/](https://e-taxes.gov.az/)
- **Relevant Article:** Article 71-1, Article 58.13 (Penalties for non-issuance).
- **Applicable Business Category:** All taxpayers engaged in commercial delivery of goods or services.
- **Effective Date:** Active.
- **Modification/Repeal Status:** In force.
- **Affected CoreBase Functionality:** `corebase_einvoice_az`, invoice lifecycle, audit trail.
- **Implementation Implications:** Dedicated e-Qaimə lifecycle managing drafting, XML generation, offline signing, portal upload, and confirmation status.
- **Evidence Status:** `[VERIFIED-STATUTE]`
- **Remaining Legal Uncertainties:** Official technical API availability (detailed in Document 004).
- **Required Specialist Validation:** Tax specialist and e-Taxes workflow review.

---

## 3. Compliance Verification Backlog

The following areas represent active legislative discussions or administrative practices that require specialized written legal/tax opinions prior to production release:

1. **Non-Resident Digital Services VAT Withholding (Reverse Charge):** Exact mechanism for automated reverse charge accounting on international SaaS subscriptions (e.g. AWS, GitHub, OpenAI) under Tax Code Article 169.
2. **Transfer Pricing Documentation Thresholds (Article 14-1):** Multi-entity cross-border pricing documentation rules for intercompany transactions exceeding 500,000 AZN annually.
3. **Electronic Signature Legal Equivalency of Cloud SİMA vs Hardware Token ASAN İmza:** Verifying whether SİMA signatures are accepted universally across all State Tax Service declaration portals without exception.
