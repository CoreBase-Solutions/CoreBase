# Accounting

Accounting can run as a standalone module. Its browser workspace covers the chart of accounts, journals, fiscal years and periods, and manual journal entries. Posting records a balanced entry in the ledger. Corrections use a linked compensating entry.

## Set up a company ledger

1. Select and enable Accounting and grant tenant consent. Set up a company and currency in the company workspace.
2. In **Accounts**, create the accounts the ledger will use. Choose the type, class, normal balance, and currency for each account. The form suggests a class and balance direction based on the type. Set them to match your chart. An account manager can rename an account, change whether it is active, and enable or disable posting to it.
3. In **Journals**, add a General journal with a code and name. The code supplies the prefix for the journal's numbering series on first use.
4. In **Periods**, create a fiscal year and one or more dated periods. Periods within a company cannot overlap. Period managers can change a period's status. An open period is required for posting and reversing entries.

## Record, post and correct an entry

In **Entries**, choose a company and create a journal entry. The entry date narrows the period picker to periods covering that date. Select an active journal, an open period, and eligible accounts by name. The form accepts a single currency and positive amounts with up to 14 whole digits and six decimal places. Each line is either a debit or a credit. Exact totals must match before saving the draft in the browser.

A different teammate with posting permission opens the saved draft and confirms posting. The server checks balance, maker/checker separation and the saved period. If the period locks before posting, the draft stays in place. Draft creation uses a UUID request key. When the response is uncertain, the form freezes its fields and **Retry same draft** reopens the saved entry or completes the original request. Posting also uses a key, and the detail screen reloads the saved status after an uncertain response.

A teammate with reversal permission can open a posted entry, choose the reversal date and enter a reason. The reversal date must match an open period in the same company. The server locks the period during the transaction and creates an equal and opposite posted entry. The original and compensating entry link to one another. Both remain visible in history.

In **Entries**, search by reference or memo, set either date boundary, and combine the result with **Status**. Both dates are inclusive. Search matches literal text regardless of case. The current filters stay in place when you open an entry and return to the list. [Odoo reporting filters](https://www.odoo.com/documentation/19.0/applications/finance/accounting/reporting.html#report-filters-and-options)

With a company selected and journal read access, choose a **Journal** to limit the results to that journal. It combines with the other filters and clears when you change company.

The existing `GET /api/v1/accounting/entries` accepts optional `q`, `date_from` and `date_to`. It applies the filters within the caller's tenant and selected company before pagination. An inverted date range returns HTTP 422. These filters use the existing entry-read grant.

## Check account balances

Open **Balances**, select a company, and choose an as-of date. Each row shows posted debits, posted credits and the net balance in the company's ledger currency. A positive net balance is a debit and a negative one is a credit. The table includes unused and inactive accounts. Amounts are exact decimal strings, including when several entries add up to more than the maximum amount for one entry line.

Balances use entry dates. Drafts are excluded. A reversed original contributes from its original date, and the compensating entry contributes from its own date. To check a correction, select a date before the reversal and then the reversal date. The first view shows the original balance and the second includes the correction.

Select an account to see the posted lines behind its balance, using the same company and date. Select an entry reference to open the full journal entry. **Back to account activity** and **Back to balances** keep the selected date and page. Original entries and compensating reversals appear separately.

`GET /api/v1/accounting/balances` and `GET /api/v1/accounting/accounts/{account_id}/activity` require `company_id`, `as_of`, account read and entry read. Balances page by account code and activity pages by newest accounting date. Both are scoped to the tenant and company. The browser also requires tenancy read for the company picker. No migration is required.

## Access and limits

Account, journal, period and entry reads are independent. Setup writes use the corresponding manage grant. Entry creation, posting and reversal each have a separate permission. Named setup choices require tenancy read. The entry form also requires account, journal and period read. Entry readers without account read see the ledger amounts and restricted account labels. A module or role assignment does not bypass consent, tenant boundaries or maker/checker rules.

The browser workflow covers manual single currency entries. The existing API can hold other entry shapes, including imported drafts that require balancing before posting. Tax reporting, bank reconciliation, foreign currency conversion and Sales or Purchase posting connectors are outside this increment.

The bounded fiscal year list uses period read permission. The date filter on the period list and the related reversal filter use the existing read permissions. The existing idempotency table stores draft requests with the other keyed Accounting operations. An identical request by the same tenant and actor returns the existing entry, including its current status. A changed request with that key returns a conflict. Setup and journal actions record audit events in their transaction.

Shared review covers the App route and the browser's handling of Accounting's structured API errors. The checkpoint builds on the preceding local Sales, Purchase and Inventory checkpoints. Review those in order and rebase this Accounting change onto accepted main for separate review.

## Acceptance example

Start an Accounting-only application and set up a company, cash and revenue accounts, a General journal, and a fiscal period. Save a debit and credit for `99999999999999.000001`. Drop the save response and retry the same draft. Verify that it opens the original entry with the same exact totals. A different reviewer should be refused while the period is locked and able to post once it opens. Reverse the entry in an open period and verify that the original and compensating entry link both ways. A read-only account should have no posting or reversal action, and a reader without account permission should make no account lookup requests.
