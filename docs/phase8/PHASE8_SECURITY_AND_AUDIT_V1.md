# Phase 8 — Financial Security, Auditability & Fraud Controls V1

**Document Identifier:** `COREBASE-SEC-PHASE8-008`  
**Status:** PROPOSED — SECURITY & AUDIT ARCHITECTURE  
**Version:** 1.0.0  
**Effective Date:** 2026-10-15  
**Governing Invariants:** INV-03 (Tenant Isolation), INV-08 (Audited Critical State), INV-11 (External Adapters & Vaults), INV-18 (Append-Only Ledgers), INV-21 (PolicyService Choke Point)  

---

## 1. Threat Model & Financial Risk Surface

Financial accounting and tax filing systems are high-value targets for both external adversaries and malicious or negligent internal actors. CoreBase Phase 8 addresses six critical threat scenarios:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       FINANCIAL THREAT MATRIX & MITIGATIONS                 │
├───────────────────────────────────┬─────────────────────────────────────────┤
│ Threat Scenario                   │ CoreBase Architectural Mitigation       │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 1. Cross-Tenant Financial Leak    │ PostgreSQL RLS forced on every table;   │
│                                   │ composite FKs (ADR-0020); CI attack     │
│                                   │ test suite running real exploits.       │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 2. Internal Embezzlement / Fraud  │ Strict Maker-Checker segregation (SoD); │
│                                   │ creator cannot approve or post; audited │
│                                   │ state transitions; double-approval gates│
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 3. Retroactive Record Tampering   │ Immutable append-only tables; UPDATE/   │
│                                   │ DELETE revoked from app role; SHA-256   │
│                                   │ hash chaining in audit log.             │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 4. Unauthorized Tax Submission    │ Hard ban on silent auto-submission;     │
│                                   │ physical ASAN İmza PIN2 or SİMA bio-    │
│                                   │ metric authentication required.         │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 5. Concurrency Race Conditions    │ Database row locks (`SELECT FOR UPDATE`)│
│                                   │ on fiscal periods and invoices; unique  │
│                                   │ idempotency constraints.                │
├───────────────────────────────────┼─────────────────────────────────────────┤
│ 6. Compromised Gateway Secret     │ Secrets stored exclusively in Vault;    │
│                                   │ mTLS client certificates; IP whitelist  │
│                                   │ enforcement on outbound requests.       │
└───────────────────────────────────┴─────────────────────────────────────────┘
```

---

## 2. Segregation of Duties (SoD) & Maker-Checker Architecture

Under standard enterprise financial controls (COSO / SOC 1 / ISA 240), no individual may possess end-to-end authority over a financial transaction from initiation to cash disbursement or tax submission.

### 2.1 Role & Permission Decomposition

```
[Accounts Clerk / Data Entry] ────► [Creates Draft Journal Entry / Invoice]
                                                     │
                                                     ▼ (Blocked from Self-Approval)
[Chief Accountant / Manager]  ────► [Reviews, Approves & Posts to General Ledger]
                                                     │
                                                     ▼ (Requires Separate Legal Power)
[Authorized Signatory / CFO]  ────► [Approves e-Qaimə & Executes ASAN/SİMA Signature]
                                                     │
                                                     ▼
[Treasury / Cashier Specialist] ──► [Executes Bank Transfer / Physical Disbursement]
```

### 2.2 Discrete Permission Matrix

| Role | Permitted Actions | Strictly Prohibited Actions (Blocked by PolicyService) |
|---|---|---|
| **Bookkeeper / Junior Accountant** | `entries.create`, `invoices.create`, `reports.read` | Cannot post GL entries; cannot approve payments; cannot sign e-Qaimə. |
| **Chief Accountant** | `entries.post`, `invoices.post`, `periods.lock`, `reports.read` | Cannot disburse bank payments; cannot approve entries where `created_by_user_id == self`. |
| **Finance Director / CFO** | `approvals.decide`, `eqaime.sign`, `periods.close` | Cannot execute physical cash register payouts; cannot bypass audit log. |
| **Cashier / Treasury Officer** | `payments.create`, `payments.disburse`, `bank.reconcile` | Cannot create journal entries; cannot modify invoice pricing or terms. |
| **Statutory Auditor (Read-Only)** | `audit.read`, `reports.read`, `entries.read` | Zero mutating permissions across the entire schema. |

---

## 3. Database Layer Immutability & Anti-Tamper Controls

### 3.1 Revocation of Destructive SQL Operations (Invariant INV-18)
In production, the runtime application database user (`corebase_app`) connects with stripped privileges on financial ledger tables:
```sql
-- Revoke destructive verbs from runtime application role
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE 
    accounting_entries, 
    accounting_entry_lines, 
    accounting_tax_snapshots,
    accounting_eqaime_documents
FROM corebase_app;

-- Grant append-only and read privileges
GRANT SELECT, INSERT ON TABLE 
    accounting_entries, 
    accounting_entry_lines, 
    accounting_tax_snapshots,
    accounting_eqaime_documents
TO corebase_app;
```

### 3.2 Audit Log Cryptographic Hash Chaining (Invariant INV-08)
Every mutating event on financial records is written to the append-only `audit_events` table with a cryptographic hash chain:
$$H_n = \text{SHA256}(H_{n-1} \,\|\, \text{event\_id} \,\|\, \text{tenant\_id} \,\|\, \text{actor\_id} \,\|\, \text{action} \,\|\, \text{timestamp} \,\|\, \text{payload\_diff})$$

If a database administrator directly modifies a row using superuser credentials, the hash chain breaks, immediately triggering an automated alert during the scheduled integrity verification job.

---

## 4. Government Submission Security & Ban on Silent Auto-Filing

A critical compliance principle of CoreBase Accounting is:

> **PROHIBITION OF SILENT LEGAL ACTIONS:** CoreBase shall NEVER automatically, silently, or autonomously submit a legally binding tax declaration or electronic tax invoice to any government portal without explicit, authenticated human interaction.

1. **Explicit Legal Authorization Gate:**
   - Generating an e-Qaimə XML does not submit it.
   - An authorized user holding the `corebase.accounting.eqaime.sign` permission must actively trigger the signing ceremony.
   - The user must enter their **ASAN İmza PIN2** on their mobile device or complete **SİMA facial biometric verification**.
2. **Document Sealing:**
   - The resulting signed `.edoc` container holds the user's qualified X.509 certificate.
   - CoreBase stores the hash of the signed container, the signer's identity, and the exact certificate expiration date in the audit ledger.

---

## 5. Secret & Key Management (Invariant INV-11)

In compliance with ADR-0018 (§18.2):
- **Zero Plaintext Secrets:** ASAN İmza gateway API keys, SİMA mTLS certificates, and banking client certificates are stored in a dedicated HashiCorp Vault or AWS Secrets Manager backend.
- **Vault References:** Domain contracts carry only vault references (`vault://secrets/tax/az/cert_2026`), never embedded passwords or keys.
- **mTLS Network Egress:** Outbound communication with government gateways is executed only by dedicated adapter workers running on hardened subnets with static egress IPs registered on the government whitelist.
- **Credential Rotation Runbooks:** Automated key rotation alerts fire 30 days prior to certificate expiration.

---

## 6. Financial Concurrency & Race Condition Prevention

In high-concurrency environments (e.g. multi-user retail sales or automated batch invoicing), concurrent postings could breach fiscal period locks or create duplicate entry numbers.

CoreBase enforces strict concurrency controls:
1. **Row-Level Locking on Sequence Generation:**
   ```sql
   SELECT next_number FROM number_series 
   WHERE id = :series_id AND tenant_id = :tenant_id 
   FOR UPDATE;
   ```
2. **Transaction Isolation:** Financial posting transactions execute under `SERIALIZABLE` or `READ COMMITTED` with optimistic version checks.
3. **Idempotency Records Table:** Every financial transaction registers its `Idempotency-Key` within the same database transaction. Duplicate requests are immediately served the cached original response without re-executing accounting logic.
