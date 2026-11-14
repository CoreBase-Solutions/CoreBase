# Phase 8 — UI/UX Information Architecture & User Experience V1

**Document Identifier:** `COREBASE-UI-PHASE8-009`  
**Status:** PROPOSED — UX & INFORMATION ARCHITECTURE SPECIFICATION  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Design Standards:** `ui-ux-pro-max` (Curated Typography & Surfaces) / `design-motion-principles` (Tactile Feedback & Micro-Motion)  
**Supported Languages:** Azerbaijani (`az-AZ`, Default) & English (`en-US`)  

---

## 1. Information Architecture & Progressive Navigation Model

To avoid visual clutter while providing immediate access to comprehensive financial operations, CoreBase employs a **hierarchical progressive disclosure navigation model**. 

Rather than overwhelming the user with ten permanent top-level menu tabs, the primary navigation is organized into **six core top-level domains**, with specialized sub-workspaces revealed progressively based on user role and operational context:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              TOP-LEVEL NAVIGATION BAR                                  │
│  [1. Dashboard]  │  [2. Sales & AR]  │  [3. Purchases & AP]  │  [4. Accounting & GL]  │
│  [5. Reports]    │  [6. Review & Approvals]                  │  [⚙ Settings & Tax]     │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

### 1.1 Navigation Domain Mapping

| Top-Level Domain | Sub-Workspaces & Features Included | Target User Roles |
|---|---|---|
| **1. Dashboard** | Executive Cash Flow, Real-time Trial Balance Widget, Due Dates, Statutory Tax Calendar, Recent Transactions. | Business Owner, CFO, Chief Accountant |
| **2. Sales & AR** | Customer Invoices, Credit Notes, Customer Receipts, **e-Qaimə Export & Sync**, Customer Aging Analysis. | AR Specialist, Billing Clerk, Accountant |
| **3. Purchases & AP** | Vendor Bills, Debit Notes, Vendor Payments, **Cashless Law Quota Monitor**, Vendor Aging Analysis. | AP Specialist, Procurement, Accountant |
| **4. Accounting & GL** | General Journal Entries, Chart of Accounts, Subledgers, **Bank & Cash Accounts**, **Payroll Journals**, Fixed Assets Register. | Chief Accountant, General Ledger Accountant |
| **5. Reports** | Trial Balance (*DQC*), Balance Sheet, P&L, Cash Flow, Tax Preparation Reports (VAT, Profit Tax), Audit Trail. | Chief Accountant, CFO, Auditor |
| **6. Review & Approvals** | **Maker-Checker Gatekeeper**, Pending GL Postings, e-Qaimə Signature Queue, Large Payment Authorizations. | Chief Accountant, Finance Director |
| **⚙ Configuration & Tax** | Fiscal Years & Period Locks, Currency Rates (CBAR), Tax Rules (VAT/Profit/Simplified), Bank Master Accounts. | Finance Admin, System Administrator |

---

## 2. Role-Based Workspaces & Persona Dashboards

Different stakeholders require fundamentally different information density and operational speed:

### 2.1 The Business Owner / Executive Persona
- **Goal:** Real-time visibility into solvency, profitability, and legal compliance without accounting jargon.
- **Key Visual Components:**
  - Net Working Capital card with trend graph.
  - Cash Balance Breakdown (Total in AZN, USD, EUR bank accounts and physical cash).
  - Monthly Cashless Law Compliance Bar (e.g. "Cash spend this month: 6,400 / 15,000 AZN — 42% utilized").
  - Upcoming Statutory Deadlines (e.g., "VAT Declaration & Payment due in 5 days").

### 2.2 The Chief Accountant Persona
- **Goal:** Operational precision, rapid review of journal batches, period closing control, and tax compliance.
- **Key Visual Components:**
  - Double-Entry Equilibrium Indicator (Green badge: "All Ledgers Balanced: 0.00 AZN variance").
  - Unposted Entries Queue with single-click batch review.
  - e-Qaimə Signature & Portal Sync status tracker.
  - Open Item Reconciliation widget.

### 2.3 The Accounts Payable / Receivable Specialist
- **Goal:** Fast, error-free document entry, matching, and payment processing.
- **Key Visual Components:**
  - Split-screen invoice validation (uploaded PDF document on the left, CoreBase form on the right).
  - VÖEN validation pill (Instantly validates format and active tax status).
  - Automatic VAT 18% calculation with manual override reason logging.

---

## 3. Visual States: Draft vs. Posted vs. Officially Registered

A critical UI requirement is eliminating ambiguity regarding the legal and financial status of any document. Documents display distinct, high-contrast visual badges:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          DOCUMENT STATUS BADGE SYSTEM                       │
├───────────────────┬───────────────────┬─────────────────────────────────────┤
│ Status            │ Visual Treatment  │ Meaning & Permitted Actions         │
├───────────────────┼───────────────────┼─────────────────────────────────────┤
│ 1. DRAFT          │ Amber / Muted     │ Unposted draft. Freely editable.    │
│    (Qaralama)     │ Bordered Badge    │ Zero financial or legal standing.   │
├───────────────────┼───────────────────┼─────────────────────────────────────┤
│ 2. POSTED         │ Emerald / Solid   │ Immutable financial record in GL.   │
│    (Təsdiqlənmiş) │ Green Badge       │ Cannot be edited; reversible only.  │
├───────────────────┼───────────────────┼─────────────────────────────────────┤
│ 3. SIGNED         │ Indigo Badge with │ Signed via ASAN İmza or SİMA.       │
│    (İmzalanmış)   │ Key Icon          │ Ready for portal submission.        │
├───────────────────┼───────────────────┼─────────────────────────────────────┤
│ 4. REGISTERED     │ Cyan Verified     │ Officially accepted by STS with     │
│    (Rəsmi Qeyd)   │ Shield Badge      │ Serie & Number (e.g., AA-1234567).  │
├───────────────────┼───────────────────┼─────────────────────────────────────┤
│ 5. REVERSED/VOID  │ Neutral Gray /    │ Cancelled or reversed. References   │
│    (Ləğv edilmiş) │ Strikethrough     │ offsetting reversing journal entry. │
└───────────────────┴───────────────────┴─────────────────────────────────────┘
```

---

## 4. Bilingual Localization & Terminology Standards

The UI natively supports both Azerbaijani (`az-AZ`) and English (`en-US`), using precise statutory terminology rather than automated translations:

| English Terminology (`en-US`) | Azerbaijani Statutory Terminology (`az-AZ`) | Context / Screen Usage |
|---|---|---|
| Chart of Accounts | *Hesablar Planı* | Configuration & General Ledger |
| General Ledger | *Baş Kitab* | Core Accounting Records |
| Journal Entry | *Mühasibat Qeydiyyatı / Jurnal Qeydi* | Ledger Entry Screen |
| Trial Balance | *Dövriyyə-Qalıq Cədvəli (DQC)* | Financial Statements Menu |
| Balance Sheet | *Mühasibat Balansı* | Statutory Financial Report |
| Profit & Loss Statement | *Mənfəət və Zərər haqqında Hesabat* | Financial Performance Report |
| Cash Flow Statement | *Pul Vəsaitlərinin Hərəkəti haqqında Hesabat* | Treasury & Liquidity Report |
| Electronic Tax Invoice | *Elektron Qaimə-Faktura (e-Qaimə)* | Customer Billing & Tax Menu |
| VAT Deposit Account | *ƏDV Depozit Hesabı* | Banking & Tax Payments |
| Non-Cash Settlement | *Nağdsız Hesablaşma* | Payment Disbursement Modal |
| Corporate Profit Tax | *Mənfəət Vergisi* | Tax Reporting Screen |
| Personal Income Tax | *Gəlir Vergisi* | Payroll Calculation Ledger |
| Mandatory Social Insurance | *Məcburi Dövlət Sosial Sığorta (MDSS)* | Payroll Deductions Ledger |
| Compulsory Medical Insurance | *İcbari Tibbi Sığorta (İTS)* | Payroll Deductions Ledger |
| Unemployment Insurance | *İşsizlikdən Sığorta* | Payroll Deductions Ledger |

---

## 5. Numerical, Currency & Date Formatting

In strict compliance with Azerbaijani standards:
- **Currency Format:** Azerbaijani Manat is displayed as `1,250.50 ₼` or `1 250,50 AZN` (customizable in tenant profile).
- **Decimal Precision:** Operational screens display 2 decimal places (*qəpiyədək*). Internal ledger calculations evaluate full 6-digit precision (`NUMERIC(20,6)`).
- **Date Format:** Standard statutory date representation is `DD.MM.YYYY` (e.g., `15.10.2026`). Internal API communications strictly utilize ISO 8601 (`YYYY-MM-DD`).
- **Number Input Fields:** Dedicated financial input component formatting thousands with spaces or commas while typing, automatically preventing float conversion errors.

---

## 6. Design System Tokens & Motion Guidelines

Adhering to `ui-ux-pro-max` and `design-motion-principles`:
- **Typography Scale:** Primary font family is **Inter** or **Plus Jakarta Sans**; tabular numerical figures strictly use monospace numerals (`font-variant-numeric: tabular-nums`).
- **Color Palette (Dark/Light):**
  - Surface Background: Dark Slate (`#0B0F17`) / Crisp Off-White (`#F8FAFC`).
  - Elevated Cards: Muted Dark Navy (`#111827`) / Pure White (`#FFFFFF`).
  - Primary Accent: Precision Electric Cobalt (`hsl(222, 89%, 60%)`).
  - Success/Posted: Subtle Emerald (`hsl(158, 64%, 45%)`).
  - Warning/Cashless Quota Alert: Warm Amber (`hsl(38, 92%, 50%)`).
  - Danger/Unbalanced Error: Crimson Red (`hsl(354, 70%, 54%)`).
- **Tactile Micro-Motion:**
  - Balance Verification: When a journal entry balances, the submit button transitions smoothly using cubic-bezier physics (`cubic-bezier(0.16, 1, 0.3, 1)`).
  - Modals & Drawers: Slide smoothly with hardware-accelerated transforms (`transform`, `opacity`). Full support for `@media (prefers-reduced-motion: reduce)`.
