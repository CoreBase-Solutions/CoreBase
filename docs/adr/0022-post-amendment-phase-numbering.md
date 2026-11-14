# ADR-0022 — Post-amendment phase numbering (Sales is Phase 4)

- **Status:** Accepted (2026-09-25)
- **Date:** 2026-09-25
- **Supersedes:** none (records the executed numbering after ADR-0019's sequencing amendment; does not alter §30 scope rows or their exit criteria)
- **Superseded by:** none

## Context

ARCHITECTURE.md v1.0 §30 numbered the business phases 2=CRM, 3=Sales,
4=Purchase, 5=Inventory. ADR-0019 (Accepted 2026-09-23) inserted the
Business Foundation as a new phase before CRM and executed CRM as Phase 3,
shifting every later §30 row by one. After the insertion, the canonical
sequence is:

> 2=Business Foundation, 3=CRM, **4=Sales**, 5=Purchase, 6=Inventory +
> Integration v1, 7=Finance/Invoicing + localization validation,
> 8=Accounting, 9=Automation engine, 10=AI foundation, 11=Signal,
> 12=industry-framework validation, 13+=packs/Studio/marketplace.

Historical documents are not rewritten (ADR-0001): §30's original table,
README's "2–5" glance row, ADR-0012's "Purchase (Phase 4)" rationale, and
the Phase 3 test comment ("§30 Phase 4 row" for Sales pricing) remain
historically accurate prose. The machine-checkable executed numbering lives
in the commit history and phase manifests.

## Decision

1. The post-amendment numbering above is the **executed roadmap numbering**:
   Sales is Phase 4 (§30 "3 — Sales" scope row, unchanged in content).
2. Every module manifest cites both the §30 row and the executed phase
   number for traceability (the Sales manifest description does so).
3. The next business-module phase after Phase 4 is **Purchase (executed
   Phase 5)**: vendors as Party-role projections, RFQs, purchase orders,
   and approvals via the Phase 1 primitive — the original §30 Phase 4 row.

## Consequences

Phase-number references in prose are unambiguous from this point: scope
rows come from §30 (never renumbered), executed numbers come from the
amended sequence. Future manifests, ledgers, and QA directives use the
executed numbering with the §30-row citation.

## Alternatives considered

- **Renumber §30 in place** (rejected: rewrites approved architecture
  history — ADR-0001 forbids it; §30's original numbering remains its
  record of v1.0 intent).
- **Treat "Purchase (Phase 4)" in ADR-0012 as binding** (rejected: that
  prose predates the ADR-0019 insertion; the amendment — and the executed
  Foundation/CRM phases — establish that inserted phases shift the
  sequence).
