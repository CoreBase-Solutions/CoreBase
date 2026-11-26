# Azerbaijan Localization Pack (`localization/az/`) — Official Sources & Compliance Posture

Per CoreBase invariant #8 (effective-dated localization, no invented government integrations):

## Verified Statutory Foundations
1. **Tax Code of the Republic of Azerbaijan** (Azərbaycan Respublikasının Vergi Məcəlləsi — State Tax Service / Dövlət Vergi Xidməti, `taxes.gov.az`):
   - **Standard VAT (ƏDV):** 18% (effective-dated rule `AZ_VAT_18`).
   - **Zero-Rated VAT (0%):** Exports and qualifying international supplies (`AZ_VAT_0`).
   - **VAT-Exempt:** Statutory exempt supplies (`AZ_VAT_EXEMPT`).
   - **Simplified Tax (Sadələşdirilmiş vergi):** 2% baseline rate for eligible taxpayers (`AZ_SIMPLIFIED_2`).
2. **Azerbaijan National Chart of Accounts (IFRS-aligned structure):**
   - Class 1: Long-term assets (`101`–`199`)
   - Class 2: Short-term assets (`201`–`299`, e.g. `205` Inventory, `211` Accounts Receivable, `221` Cash, `223` Bank Accounts, `241` Input VAT)
   - Class 3: Equity (`301` Share Capital, `341` Retained Earnings)
   - Class 4–5: Liabilities (`521` Tax / VAT Liabilities, `531` Accounts Payable)
   - Class 6: Revenue (`601` Sales Revenue)
   - Class 7: Expenses (`701` Cost of Sales, `721` Administrative Expenses)

## Government E-Document / e-Qaimə Posture
- **No fabricated endpoints:** Live transmission to `e-taxes.gov.az` / e-Qaimə or Asan İmza signing is intentionally **not** stubbed with fake URLs.
- Statutory exports and e-Qaimə integration will plug into `localization/az/` behind an explicit `EDocumentProvider` protocol once authorized operator credentials and official State Tax Service API specifications are verified in production onboarding.
