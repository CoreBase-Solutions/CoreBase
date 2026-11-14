# Phase 8 — Azerbaijani Electronic Invoicing (e-Qaimə) Lifecycle Specification V1

**Document Identifier:** `COREBASE-EQAIME-PHASE8-005`  
**Status:** PROPOSED — READY FOR TECHNICAL & TAX COMPLIANCE REVIEW  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing Statute:** Tax Code of the Republic of Azerbaijan (Articles 71-1, 71-2, 58.13)  
**Target Package:** `corebase_einvoice_az`  

---

## 1. Domain Overview & Statutory Foundation

Under Article 71-1 of the Tax Code of the Republic of Azerbaijan, all legal entities and individual entrepreneurs engaged in commercial supplies of goods, provision of works, or rendering of services must generate and issue an official electronic tax invoice (**Elektron Qaimə-Faktura / e-Qaimə**).

Key statutory rules:
- **Mandatory Issuance Deadline:** An e-Qaimə must be presented to the buyer no later than **5 calendar days** from the date the goods are shipped or services are rendered (Article 71-1.3). For advance payments, it must be issued on the date the advance funds are received.
- **Financial Penalties for Non-Compliance (Article 58.13):**
  - First offense within a calendar year: **10%** of the transaction amount.
  - Second offense: **20%** of the transaction amount.
  - Third and subsequent offenses: **40%** of the transaction amount.
- **Deductibility Requirement (Article 109):** Expenses without an attached and verified e-Qaimə cannot be deducted from gross revenues for Corporate Profit Tax purposes.
- **VAT Creditability Requirement (Article 175):** Input VAT is non-creditable unless documented by a valid e-Qaimə and settled via the State Treasury VAT Deposit Account.

---

## 2. Official e-Qaimə Document Types

`corebase_einvoice_az` models and validates all nine statutory e-Qaimə document types defined by the State Tax Service:

| Type Code | Statutory Name in Azerbaijani | English Description | Typical Accounting Trigger in CoreBase |
|---|---|---|---|
| **EQ-01** | *Malların təqdim edilməsi* | Delivery / Supply of Goods | Triggered by Sales Delivery fulfillment (`corebase.inventory.stock.moved`). |
| **EQ-02** | *İşlərin görülməsi və xidmətlərin göstərilməsi* | Performance of Works & Services | Triggered by Sales Service completion or periodic project billing. |
| **EQ-03** | *ƏDV-nin sıfır (0) dərəcəsi ilə cəlb edilən əməliyyatlar* | Zero-Rated (0%) VAT Transactions | Triggered by International Export deliveries or diplomatic contracts (Art. 165). |
| **EQ-04** | *ƏDV-dən azad edilən əməliyyatlar* | VAT-Exempt Transactions | Triggered by transactions falling under statutory exemption lists (Art. 164). |
| **EQ-05** | *Əvvəlcədən gələn vəsaitlər üzrə (Avans)* | Advance Payment Receipt | Triggered by customer prepayment prior to goods shipment or service performance. |
| **EQ-06** | *Dəqiqləşdirilmiş (Düzəliş) e-Qaimə* | Adjustment / Correction Invoice | Corrects price, quantity, or tax calculation on an already accepted e-Qaimə. |
| **EQ-07** | *Ləğv edilmiş e-Qaimə* | Cancellation Invoice | Legally voids an issued e-Qaimə prior to or following buyer rejection. |
| **EQ-08** | *Malların qaytarılması* | Return of Delivered Goods | Triggered by customer RMA / inventory receipt of returned goods. |
| **EQ-09** | *Agent / Komissiya əməliyyatları* | Agency & Commission Transactions | Special billing for intermediary and commission-based commercial flows. |

---

## 3. The End-to-End e-Qaimə State Lifecycle

To ensure mathematical consistency, fraud prevention, and strict audit compliance, the lifecycle of an e-Qaimə is governed by a finite state machine:

```
[Draft Accounting Invoice in Sales Module]
                   │
                   ▼
       [1. DRAFT_EQAIME_GENERATED]
                   │
                   ▼ (Validation Engine)
          [2. SCHEMA_VALIDATED]
                   │
                   ▼ (Maker-Checker Approval)
          [3. APPROVED_FOR_SIGNING]
                   │
                   ▼ (ASAN İmza / SİMA Push or AsanDoc Client)
               [4. SIGNED]
                   │
                   ├──────────────────────────────────┐
                   ▼ (Offline Export Mode)            ▼ (Direct Gateway Mode - Future)
       [5A. EXPORTED_FOR_PORTAL]            [5B. DISPATCHED_TO_GATEWAY]
                   │                                  │
                   ▼ (Portal Batch Upload)            ▼ (Synchronous ACK)
         [6. SUBMITTED_TO_STS] ◄──────────────────────┘
                   │
                   ▼ (Official Registration & Series Allocation)
       [7. OFFICIALLY_REGISTERED (Serie & Number Assigned)]
                   │
         ┌─────────┴────────────────────────┐
         ▼                                  ▼
[8A. ACCEPTED_BY_BUYER]           [8B. REJECTED_BY_BUYER]
         │                                  │
         ▼ (If discrepancy discovered)      ▼
[9. ADJUSTMENT_REQUESTED]         [10. CANCELLED_BY_SELLER]
         │
         ▼
[10. DƏQİQLƏŞDİRİLMİŞ (EQ-06)]
```

### 3.1 Lifecycle States & Permitted Transitions

| State Code | State Name | Meaning / System Condition | Permitted Next States |
|---|---|---|---|
| `DRAFT` | Draft | Auto-derived from internal Customer Invoice. Line items editable. No legal standing. | `VALIDATED`, `VOID` |
| `VALIDATED` | Schema Validated | Passed XSD schema syntax, VÖEN checksum, commodity code validation, and tax math. | `PENDING_APPROVAL`, `DRAFT` |
| `PENDING_APPROVAL` | Pending Approval | Awaiting chief accountant / finance manager approval under maker-checker rules. | `APPROVED`, `REJECTED_INTERNAL` |
| `APPROVED` | Approved for Signing | Document frozen. Cryptographic SHA-256 hash calculated. Ready for signature. | `PENDING_SIGNATURE`, `CANCELLED` |
| `PENDING_SIGNATURE` | Signature Dispatched | Awaiting out-of-band ASAN İmza USSD PIN2 input or SİMA mobile biometric approval. | `SIGNED`, `SIGNATURE_FAILED` |
| `SIGNED` | Cryptographically Signed | Enclosed in valid X.509 signature container (`.edoc` / `.adoc`). Line items immutable. | `EXPORTED`, `DISPATCHED` |
| `EXPORTED` | Exported for Portal | Downloaded in official XML / AsanDoc format for batch upload to `e-taxes.gov.az`. | `SUBMITTED`, `EXPIRED` |
| `SUBMITTED` | Submitted to Portal | Uploaded to Internet Tax Office (*İnternet Vergi İdarəsi*); awaiting registration. | `REGISTERED`, `STS_REJECTED` |
| `REGISTERED` | Officially Registered | Assigned official Serie (e.g. `AA`) and unique Document Number by State Tax Service. | `ACCEPTED`, `BUYER_REJECTED` |
| `ACCEPTED` | Accepted by Buyer | Counterparty accepted the e-Qaimə in their tax portal. VAT input credit becomes active. | `ADJUSTED`, `RETURNED` |
| `BUYER_REJECTED` | Rejected by Buyer | Counterparty rejected the e-Qaimə citing reason code (e.g., pricing discrepancy). | `CANCELLED`, `DRAFT_CORRECTION` |
| `CANCELLED` | Cancelled / Void | Legally cancelled in the STS system. Triggers reversing journal entry in CoreBase GL. | Terminal State |

---

## 4. Required Field Specifications & XML Schema Mapping

Every e-Qaimə XML document generated by `corebase_einvoice_az` must conform strictly to the State Tax Service specification:

### 4.1 Document Header Elements
- `DocType`: Document type code (`EQ-01` through `EQ-09`).
- `SellerTIN`: 10-digit VÖEN of the issuing company (must match legal entity profile).
- `SellerName`: Registered legal entity name in the state tax registry.
- `SellerBankDetails`: Bank code, IBAN, and VAT deposit sub-account code.
- `BuyerTIN`: 10-digit VÖEN of the recipient company (or 7-character FIN for individual consumers).
- `BuyerName`: Legal name of the buyer.
- `BuyerBankDetails`: Buyer IBAN and VAT sub-account.
- `ContractNumber`: Commercial agreement identifier.
- `ContractDate`: Date of agreement in `YYYY-MM-DD` format.
- `IssueDate`: Timestamp of invoice emission.
- `OperationDate`: Date goods were physically dispatched or services rendered.

### 4.2 Line Item Elements (Per Table Row)
- `LineNumber`: Integer sequence index (1, 2, ...).
- `CommodityCode` (*XİF FEA kodu / Malın kodu*): 10-digit or 6-digit Harmonized Commodity Description and Coding System (HS) code.
- `CommodityName`: Clear text description of the product or service.
- `UnitOfMeasure` (*Ölçü vahidi*): Official state statistical unit code (e.g. `ədəd` [piece], `kq` [kilogram], `m` [meter], `litr` [liter], `saat` [hour]).
- `Quantity`: Decimal quantity delivered.
- `UnitPrice`: Unit price in AZN, strictly excluding VAT.
- `TotalValue`: Base amount ($\text{Quantity} \times \text{UnitPrice}$).
- `ExciseRate` / `ExciseAmount`: Applicable excise duty (if goods are excisable).
- `VATRate`: Statutory rate (`18%`, `0%`, or `EXEMPT`).
- `VATAmount`: Exact VAT calculated to nearest *qəpik* ($\text{TotalValue} \times \text{VATRate}$).
- `TotalAmountWithVAT`: Gross payable ($\text{TotalValue} + \text{VATAmount} + \text{ExciseAmount}$).

---

## 5. Sample Official XML Payload Structure

```xml
<?xml version="1.0" encoding="UTF-8"?>
<EquaFactura xmlns="http://taxes.gov.az/schema/equafactura/v1" 
             xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
             version="1.4">
  <Header>
    <DocType>EQ-01</DocType>
    <DocumentId>b4e87002-3c1a-4d22-8b35-7c01289a0001</DocumentId>
    <IssueDate>2026-10-15T11:00:00+04:00</IssueDate>
    <OperationDate>2026-10-15</OperationDate>
    <Contract>
      <Number>CB-2026-AZ-042</Number>
      <Date>2026-09-01</Date>
    </Contract>
  </Header>
  <Seller>
    <TIN>1234567891</TIN>
    <Name>COREBASE AZERBAIJAN MMC</Name>
    <Address>Bakı şəhəri, Nəsimi rayonu, Nizami küçəsi 142</Address>
    <BankDetails>
      <BankCode>000001</BankCode>
      <BankName>PASHA Bank ASC</BankName>
      <IBAN>AZ12PASHA0000001234567890123</IBAN>
      <VatSubAccount>AZ98TREAS0000009876543210987</VatSubAccount>
    </BankDetails>
  </Seller>
  <Buyer>
    <TIN>9876543211</TIN>
    <Name>ALFA LOGISTICS QSC</Name>
    <Address>Bakı şəhəri, Səbail rayonu, Neftçilər prospekti 24</Address>
    <BankDetails>
      <BankCode>000002</BankCode>
      <BankName>Kapital Bank ASC</BankName>
      <IBAN>AZ34KAPITAL0000009876543210987</IBAN>
      <VatSubAccount>AZ76TREAS0000001234567890123</VatSubAccount>
    </BankDetails>
  </Buyer>
  <Items>
    <Item>
      <LineNumber>1</LineNumber>
      <CommodityCode>8471300000</CommodityCode>
      <CommodityName>Server Təchizatı Model CB-Enterprise</CommodityName>
      <UnitOfMeasure>ədəd</UnitOfMeasure>
      <Quantity>2.000</Quantity>
      <UnitPrice>5000.00</UnitPrice>
      <TotalValue>10000.00</TotalValue>
      <VatRate>18</VatRate>
      <VatAmount>1800.00</VatAmount>
      <TotalAmountWithVat>11800.00</TotalAmountWithVat>
    </Item>
  </Items>
  <Summary>
    <TotalItemsCount>1</TotalItemsCount>
    <TotalBaseAmount>10000.00</TotalBaseAmount>
    <TotalVatAmount>1800.00</TotalVatAmount>
    <TotalInvoiceAmount>11800.00</TotalInvoiceAmount>
    <Currency>AZN</Currency>
  </Summary>
</EquaFactura>
```

---

## 6. Adjustments, Corrections & Cancellations

### 6.1 Adjustment (Dəqiqləşdirilmiş / Düzəliş e-Qaimə - EQ-06)
When an e-Qaimə has already been accepted by the buyer, but an error in price, quantity, or VAT calculation is subsequently discovered:
1. The original e-Qaimə cannot be edited or deleted.
2. An **Adjustment e-Qaimə (EQ-06)** is issued referencing the original Serie, Number, and Registration Date.
3. The adjustment specifies the delta ($\pm \Delta$) in base amount and VAT amount.
4. CoreBase automatically creates an adjustment journal entry:
   - If positive adjustment: Additional Dr AR, Cr Revenue, Cr VAT.
   - If negative adjustment: Dr Revenue / Sales Return, Dr VAT Output (reversal), Cr AR.

### 6.2 Cancellation (Ləğv Edilmiş e-Qaimə - EQ-07)
1. If the buyer rejects the invoice, or the transaction is fully annulled before statutory deadlines, the seller submits an official cancellation request.
2. Once the cancellation is confirmed in `e-taxes.gov.az`, CoreBase updates the e-Qaimə status to `CANCELLED`.
3. The accounting system generates a **reversing journal entry** strictly referencing the original posted entry ID (satisfying Invariant INV-18).

---

## 7. Resilience, Idempotency & Duplicate Prevention

To ensure fault tolerance under network timeouts, portal slowdowns, and retries:
1. **Deterministic Idempotency Key:** Every e-Qaimə record carries an immutable idempotency key derived from:
   $$\text{IdempotencyKey} = \text{SHA256}(\text{tenant\_id} + \text{company\_id} + \text{invoice\_id} + \text{version})$$
2. **Locking Against Concurrent Dispatch:** When an e-Qaimə is submitted for signing or export, the row is locked with a transition timestamp. Secondary attempts to submit the same invoice are rejected by the API layer.
3. **Portal Duplicate Prevention:** CoreBase verifies that the internal invoice has not already received an official STS Serie and Number before generating any new batch export package.
