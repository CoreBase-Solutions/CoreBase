"""ReversalService business operations."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from corebase_business_foundation import NumberingService
from corebase_contracts import Actor
from corebase_core import AuditService

from .errors import (
    FiscalPeriodLockedError,
    FiscalPeriodNotFoundError,
    FiscalYearClosedError,
    JournalEntryNotDraftError,
    JournalEntryNotFoundError,
    MakerCheckerViolationError,
)
from .events import (
    emit_journal_entry_reversed,
)
from .journals import JournalService
from .models import (
    AccountingEntry,
    AccountingEntryLine,
    AccountingFiscalPeriod,
    AccountingFiscalYear,
)


class ReversalService:
    """Manages authorized compensating reversal transactions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def reverse_entry(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        actor: Actor,
        entry_id: UUID,
        reason: str,
        accounting_date: date | None = None,
    ) -> AccountingEntry:
        # Row-level lock on original entry to serialize concurrent reversals (INV-ACC-04)
        res = await self._session.execute(
            select(AccountingEntry)
            .options(selectinload(AccountingEntry.lines))
            .where(
                AccountingEntry.tenant_id == tenant_id,
                AccountingEntry.id == entry_id,
            )
            .with_for_update()
        )
        orig = res.scalar_one_or_none()
        if orig is None:
            raise JournalEntryNotFoundError(f"Journal entry {entry_id} not found")

        if orig.status != "POSTED":
            raise JournalEntryNotDraftError("Only POSTED entries can be reversed")

        if orig.created_by_user_id == user_id:
            raise MakerCheckerViolationError(
                "Original entry creator cannot authorize or execute its reversal"
            )

        rev_date = accounting_date or orig.entry_date

        # Resolve period for reversal date and verify it is OPEN (INV-ACC-05)
        period_res = await self._session.execute(
            select(AccountingFiscalPeriod)
            .where(
                AccountingFiscalPeriod.tenant_id == tenant_id,
                AccountingFiscalPeriod.company_id == orig.company_id,
                AccountingFiscalPeriod.start_date <= rev_date,
                AccountingFiscalPeriod.end_date >= rev_date,
            )
            .order_by(AccountingFiscalPeriod.id)
            .limit(2)
            .with_for_update()
        )
        periods = period_res.scalars().all()
        if not periods:
            raise FiscalPeriodNotFoundError("Fiscal period not found for reversal date")
        if len(periods) > 1:
            raise FiscalPeriodLockedError("Overlapping periods cover the reversal date")
        period = periods[0]
        if period.status != "OPEN":
            raise FiscalPeriodLockedError(
                f"Cannot post reversal into {period.status} fiscal period"
            )
        fiscal_year = await self._session.get(AccountingFiscalYear, period.fiscal_year_id)
        if fiscal_year is not None and fiscal_year.is_closed:
            raise FiscalYearClosedError("Fiscal year is closed against reversal")

        # Allocate new entry number for reversal
        numbering = NumberingService(self._session)
        journal = await JournalService(self._session).get_journal(
            tenant_id=tenant_id, journal_id=orig.journal_id
        )
        doc_type = f"JOURNAL_{journal.journal_code}"
        _, rev_number = await numbering.allocate(
            tenant_id=tenant_id, company_id=orig.company_id, doc_type=doc_type
        )

        # Create reversal entry as DRAFT first so lines can be attached safely
        rev_entry = AccountingEntry(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=orig.company_id,
            journal_id=orig.journal_id,
            period_id=period.id,
            entry_number=rev_number,
            entry_date=rev_date,
            status="DRAFT",
            source_document_type="REVERSAL",
            source_document_id=orig.id,
            reversal_of_entry_id=orig.id,
            reversal_reason=reason,
            memo=f"Reversal of {orig.entry_number}: {reason}",
            created_by_user_id=user_id,
            approved_by_user_id=user_id,
        )
        self._session.add(rev_entry)
        await self._session.flush()

        # Create swapped lines: debit becomes credit, credit becomes debit
        for line in orig.lines:
            rev_line = AccountingEntryLine(
                id=uuid4(),
                tenant_id=tenant_id,
                entry_id=rev_entry.id,
                account_id=line.account_id,
                party_id=line.party_id,
                line_number=line.line_number,
                currency=line.currency,
                amount_currency=line.amount_currency,
                fx_rate=line.fx_rate,
                debit_amount=line.credit_amount,
                credit_amount=line.debit_amount,
                cost_center=line.cost_center,
                project_code=line.project_code,
                branch_id=line.branch_id,
                description=f"Reversal: {line.description or ''}".strip(),
            )
            self._session.add(rev_line)
        await self._session.flush()

        # Now mark reversal entry as POSTED (locking entry and lines)
        rev_entry.status = "POSTED"
        rev_entry.posted_by_user_id = user_id
        rev_entry.posted_at = datetime.now(UTC)

        # Mark original entry as REVERSED
        orig.status = "REVERSED"
        orig.reversal_reason = reason
        await self._session.flush()

        # Audit and outbox
        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=str(user_id),
            action="accounting.journal_entry.reversed",
            resource_type="accounting_entry",
            resource_id=str(orig.id),
            context={
                "reversal_entry_id": str(rev_entry.id),
                "reversal_number": rev_entry.entry_number,
                "reason": reason,
            },
        )

        await emit_journal_entry_reversed(
            self._session,
            tenant_id=tenant_id,
            company_id=orig.company_id,
            actor=actor,
            original_entry_id=orig.id,
            reversal_entry_id=rev_entry.id,
            reason=reason,
        )

        return rev_entry
