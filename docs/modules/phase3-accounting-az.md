# Phase 3 Spec — Financial Core (Accounting) + Azerbaijan Localization Pack

> **Goal:** Turn operational revenue and purchasing into auditable, immutable double-entry books with separate-reviewer posting, locked fiscal periods, Trial Balance drill-down, and an effective-dated Azerbaijan country pack cleanly separated from `core/`.

## 1. Must-Have Day-1 User Flows

### Accounting Core (`modules/accounting/`)
- **Chart of Accounts:** Company-scoped accounts (`asset`, `liability`, `equity`, `revenue`, `expense`), active flag, and optional one-click seed from the company's country CoA template.
- **Fiscal Periods:** Company-scoped periods (`start_date`..`end_date`, `open` | `closed`). Closing a period blocks new postings or reversals dated inside it.
- **Journals:** Company-scoped journals (`general`, `sales`, `purchase`, `bank`, `cash`).
- **Double-Entry Journal Entries:**
  - Create **Draft** entry (balanced: `sum(debit) == sum(credit) > 0`, exact `NUMERIC(20,6)`, idempotent via `idempotency_key`).
  - **Post** by a **separate reviewer** (`posted_by != created_by`, enforced in both Python and PostgreSQL check constraint) into an open fiscal period, allocating `JE-00001`.
  - **Immutability:** PostgreSQL trigger blocks `UPDATE`/`DELETE` of posted journal lines and posted entry core fields.
  - **Compensating Reversal:** Creates a linked reversing entry (swapped debits/credits, unique `reversed_entry_id` so each entry reverses at most once) in an open period.
- **Reports:** Company-scoped **Trial Balance** (`as_of` date, exact decimals proving total debits == total credits) and **Account Activity** drill-down.

### Azerbaijan Localization Pack (`localization/az/`)
- Pure protocol-based country pack (`localization/protocols.py` + `localization/az/pack.py`) — **zero country logic in `core/`**.
- Effective-dated AZ tax rules (`TaxRuleProvider`: 18% standard VAT, 0% export/exempt, 2% simplified tax) and standard Azerbaijan National Chart of Accounts starter template.
- Verified source record in [docs/localization/az/SOURCES.md](../localization/az/SOURCES.md); e-Qaimə / government portal adapters are never invented without official API credentials and specs.

### Optional Accounting Draft Connectors (`connectors/accounting_drafts.py`)
- `POST /api/v1/invoicing/invoices/{id}/create-journal-draft` (mounted only when `invoicing` + `accounting` deployed) → creates balanced **draft** journal entry (`inv-je:<id>`).
- `POST /api/v1/purchase/bills/{id}/create-journal-draft` (mounted only when `purchase` + `accounting` deployed) → creates balanced **draft** journal entry (`bill-je:<id>`).
- Never silently auto-posts without separate human review.

## 2. Explicitly Out of Scope (Phase 3)
- No unverified government/e-Qaimə HTTP scraping or invented tax portal endpoints.
- No multi-currency FX revaluation or automated bank-statement reconciliation (Phase 4+ if requested).
