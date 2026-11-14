"""PostingEngine business operations."""

import hashlib
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from corebase_business_foundation import NumberingService
from corebase_contracts import Actor
from corebase_core import DEFAULT_LIMIT, AuditService

from .errors import (
    AccountInactiveError,
    AccountNotFoundError,
    AccountPostingNotAllowedError,
    CompanyMismatchError,
    EntryDateOutsidePeriodError,
    FiscalPeriodLockedError,
    FiscalPeriodNotFoundError,
    FiscalYearClosedError,
    IdempotencyPayloadMismatchError,
    JournalEntryAlreadyPostedError,
    JournalEntryNotDraftError,
    JournalEntryNotFoundError,
    JournalInactiveError,
    JournalNotFoundError,
    MakerCheckerViolationError,
    UnbalancedJournalEntryError,
)
from .events import (
    emit_journal_entry_created,
    emit_journal_entry_posted,
)
from .models import (
    AccountingAccount,
    AccountingEntry,
    AccountingEntryLine,
    AccountingFiscalPeriod,
    AccountingFiscalYear,
    AccountingIdempotencyRecord,
    AccountingJournal,
)
from .schemas import (
    JournalEntryCreateBody,
)

_ZERO = Decimal("0.000000")


def _compute_hash(payload: dict[str, Any] | str) -> str:
    content = str(payload).encode("utf-8")
    return hashlib.sha256(content).hexdigest()


class PostingEngine:
    """Atomic double-entry posting engine enforcing financial invariants."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _idempotency_winner(
        self, tenant_id: UUID, user_id: UUID, key: str, request_hash: str
    ) -> AccountingEntry | None:
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"corebase.accounting.idempotency:{tenant_id}:{user_id}:{key}"},
        )
        record = await self._session.scalar(
            select(AccountingIdempotencyRecord).where(
                AccountingIdempotencyRecord.tenant_id == tenant_id,
                AccountingIdempotencyRecord.user_id == user_id,
                AccountingIdempotencyRecord.idempotency_key == key,
            )
        )
        if record is None:
            return None
        if record.request_hash != request_hash:
            raise IdempotencyPayloadMismatchError("Idempotency key payload mismatch")
        return await self.get_entry(tenant_id=tenant_id, entry_id=record.entry_id)

    async def create_draft_entry(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        actor: Actor,
        body: JournalEntryCreateBody,
        idempotency_key: UUID | None = None,
    ) -> AccountingEntry:
        request_hash = ""
        if idempotency_key is not None:
            request_hash = _compute_hash(f"accounting.draft.v1:{body.model_dump_json()}")
            existing = await self._idempotency_winner(
                tenant_id, user_id, str(idempotency_key), request_hash
            )
            if existing is not None:
                return existing

        # Validate lines count
        if len(body.lines) < 2:
            raise UnbalancedJournalEntryError("Journal entry must contain at least 2 lines")

        # Validate period
        period_res = await self._session.execute(
            select(AccountingFiscalPeriod).where(
                AccountingFiscalPeriod.tenant_id == tenant_id,
                AccountingFiscalPeriod.id == body.period_id,
            )
        )
        period = period_res.scalar_one_or_none()
        if period is None:
            raise FiscalPeriodNotFoundError("Fiscal period not found")
        if period.company_id != body.company_id:
            raise CompanyMismatchError("Period does not belong to the entry company")
        if not period.start_date <= body.entry_date <= period.end_date:
            raise EntryDateOutsidePeriodError()
        if period.status != "OPEN":
            raise FiscalPeriodLockedError(f"Cannot draft entry into {period.status} period")

        # Validate journal
        journal_res = await self._session.execute(
            select(AccountingJournal).where(
                AccountingJournal.tenant_id == tenant_id,
                AccountingJournal.id == body.journal_id,
            )
        )
        journal = journal_res.scalar_one_or_none()
        if journal is None:
            raise JournalNotFoundError("Journal not found")
        if journal.company_id != body.company_id:
            raise CompanyMismatchError("Journal does not belong to the entry company")
        if not journal.is_active:
            raise JournalInactiveError("Journal is inactive")

        # Validate accounts and lines
        total_debit = _ZERO
        total_credit = _ZERO

        # Fetch each referenced account once, rather than one round trip per
        # journal line. Preserve tenant and company validation for every line.
        account_rows = await self._session.execute(
            select(AccountingAccount).where(
                AccountingAccount.tenant_id == tenant_id,
                AccountingAccount.id.in_({line.account_id for line in body.lines}),
            )
        )
        accounts = {account.id: account for account in account_rows.scalars()}

        for line in body.lines:
            acc = accounts.get(line.account_id)
            if acc is None:
                raise AccountNotFoundError(f"Account {line.account_id} not found")
            if acc.company_id != body.company_id:
                raise CompanyMismatchError(
                    f"Account {acc.account_code} does not belong to entry company"
                )
            if not acc.is_active:
                raise AccountInactiveError(f"Account {acc.account_code} is inactive")
            if not acc.allow_posting:
                raise AccountPostingNotAllowedError(
                    f"Account {acc.account_code} does not allow direct posting"
                )

            if line.debit_amount > _ZERO and line.credit_amount > _ZERO:
                raise UnbalancedJournalEntryError(
                    "A line cannot contain both debit and credit amounts"
                )
            if line.debit_amount == _ZERO and line.credit_amount == _ZERO:
                raise UnbalancedJournalEntryError(
                    "A line must contain either a debit or credit amount"
                )

            total_debit += line.debit_amount
            total_credit += line.credit_amount

        # Number allocation
        numbering = NumberingService(self._session)
        doc_type = f"JOURNAL_{journal.journal_code}"
        await numbering.ensure_series(
            tenant_id=tenant_id,
            company_id=body.company_id,
            doc_type=doc_type,
            prefix=journal.journal_code,
        )
        _, entry_number = await numbering.allocate(
            tenant_id=tenant_id,
            company_id=body.company_id,
            doc_type=doc_type,
        )

        entry = AccountingEntry(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            journal_id=body.journal_id,
            period_id=body.period_id,
            entry_number=entry_number,
            entry_date=body.entry_date,
            status="DRAFT",
            source_document_type=body.source_document_type,
            source_document_id=body.source_document_id,
            memo=body.memo,
            created_by_user_id=user_id,
        )
        self._session.add(entry)
        await self._session.flush()

        # Add lines
        for line in body.lines:
            el = AccountingEntryLine(
                id=uuid4(),
                tenant_id=tenant_id,
                entry_id=entry.id,
                account_id=line.account_id,
                party_id=line.party_id,
                line_number=line.line_number,
                currency=line.currency,
                amount_currency=line.amount_currency,
                fx_rate=line.fx_rate,
                debit_amount=line.debit_amount,
                credit_amount=line.credit_amount,
                cost_center=line.cost_center,
                project_code=line.project_code,
                branch_id=line.branch_id,
                description=line.description,
            )
            self._session.add(el)

        await self._session.flush()

        if idempotency_key is not None:
            self._session.add(
                AccountingIdempotencyRecord(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    user_id=user_id,
                    idempotency_key=str(idempotency_key),
                    request_hash=request_hash,
                    entry_id=entry.id,
                )
            )

        await AuditService(self._session).record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=str(user_id),
            action="accounting.journal_entry.created",
            resource_type="accounting_entry",
            resource_id=str(entry.id),
            context={"company_id": str(entry.company_id)},
        )
        await emit_journal_entry_created(
            self._session,
            tenant_id=tenant_id,
            company_id=body.company_id,
            actor=actor,
            entry_id=entry.id,
            entry_number=entry.entry_number,
            entry_date=entry.entry_date.isoformat(),
            journal_id=entry.journal_id,
        )

        return entry

    async def post_entry(
        self,
        *,
        tenant_id: UUID,
        user_id: UUID,
        actor: Actor,
        entry_id: UUID,
        idempotency_key: str | None = None,
        request_payload: dict[str, Any] | None = None,
    ) -> tuple[AccountingEntry, int]:
        req_hash = _compute_hash(request_payload or str(entry_id))

        if idempotency_key:
            existing = await self._idempotency_winner(tenant_id, user_id, idempotency_key, req_hash)
            if existing is not None:
                return existing, 200

        # Row-level lock on the entry to serialize concurrent post operations
        # (INV-ACC-03, INV-ACC-07)
        res = await self._session.execute(
            select(AccountingEntry)
            .options(selectinload(AccountingEntry.lines))
            .where(
                AccountingEntry.tenant_id == tenant_id,
                AccountingEntry.id == entry_id,
            )
            .with_for_update()
        )
        locked_entry = res.scalar_one_or_none()
        if locked_entry is None:
            raise JournalEntryNotFoundError(f"Journal entry {entry_id} not found")
        entry = locked_entry

        if entry.status == "POSTED":
            raise JournalEntryAlreadyPostedError("Entry is already posted")
        if entry.status != "DRAFT":
            raise JournalEntryNotDraftError(f"Cannot post entry with status '{entry.status}'")

        # Maker-checker validation: creator cannot post
        if entry.created_by_user_id == user_id:
            raise MakerCheckerViolationError(
                "Creator of journal entry cannot post or approve it (maker-checker rule)"
            )

        # Period locking check with row-level lock
        p_res = await self._session.execute(
            select(AccountingFiscalPeriod)
            .where(
                AccountingFiscalPeriod.tenant_id == tenant_id,
                AccountingFiscalPeriod.id == entry.period_id,
            )
            .with_for_update()
        )
        period = p_res.scalar_one_or_none()
        if period is None or period.status != "OPEN":
            raise FiscalPeriodLockedError("Fiscal period is locked or closed against posting")
        if not period.start_date <= entry.entry_date <= period.end_date:
            raise EntryDateOutsidePeriodError()

        # Check fiscal year
        fy_res = await self._session.execute(
            select(AccountingFiscalYear).where(
                AccountingFiscalYear.tenant_id == tenant_id,
                AccountingFiscalYear.id == period.fiscal_year_id,
            )
        )
        fy = fy_res.scalar_one_or_none()
        if fy is not None and fy.is_closed:
            raise FiscalYearClosedError("Fiscal year is closed against posting")

        # Verify mathematical balance
        total_debit = sum((line.debit_amount for line in entry.lines), _ZERO)
        total_credit = sum((line.credit_amount for line in entry.lines), _ZERO)
        if total_debit != total_credit or total_debit <= _ZERO:
            raise UnbalancedJournalEntryError("Cannot post unbalanced journal entry")

        # Mark posted
        entry.status = "POSTED"
        entry.approved_by_user_id = user_id
        entry.posted_by_user_id = user_id
        entry.posted_at = datetime.now(UTC)
        await self._session.flush()

        # Record idempotency
        if idempotency_key:
            idem_rec = AccountingIdempotencyRecord(
                id=uuid4(),
                tenant_id=tenant_id,
                user_id=user_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                entry_id=entry.id,
            )
            self._session.add(idem_rec)
            await self._session.flush()

        # Audit log
        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=str(user_id),
            action="accounting.journal_entry.posted",
            resource_type="accounting_entry",
            resource_id=str(entry.id),
            context={
                "entry_number": entry.entry_number,
                "company_id": str(entry.company_id),
                "total_amount": str(total_debit),
            },
        )

        # Domain event
        await emit_journal_entry_posted(
            self._session,
            tenant_id=tenant_id,
            company_id=entry.company_id,
            actor=actor,
            entry_id=entry.id,
            entry_number=entry.entry_number,
            entry_date=entry.entry_date.isoformat(),
            total_debit=str(total_debit),
            total_credit=str(total_credit),
        )

        return entry, 200

    async def get_entry(self, *, tenant_id: UUID, entry_id: UUID) -> AccountingEntry:
        res = await self._session.execute(
            select(AccountingEntry)
            .options(selectinload(AccountingEntry.lines))
            .where(
                AccountingEntry.tenant_id == tenant_id,
                AccountingEntry.id == entry_id,
            )
        )
        entry = res.scalar_one_or_none()
        if entry is None:
            raise JournalEntryNotFoundError(f"Journal entry {entry_id} not found")
        return entry

    async def list_entries(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        journal_id: UUID | None = None,
        period_id: UUID | None = None,
        status: str | None = None,
        reversal_of_entry_id: UUID | None = None,
        q: str = "",
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[AccountingEntry]:
        stmt = (
            select(AccountingEntry)
            .options(selectinload(AccountingEntry.lines))
            .where(AccountingEntry.tenant_id == tenant_id)
        )
        if company_id is not None:
            stmt = stmt.where(AccountingEntry.company_id == company_id)
        if journal_id is not None:
            stmt = stmt.where(AccountingEntry.journal_id == journal_id)
        if period_id is not None:
            stmt = stmt.where(AccountingEntry.period_id == period_id)
        if status is not None:
            stmt = stmt.where(AccountingEntry.status == status)
        if reversal_of_entry_id is not None:
            stmt = stmt.where(AccountingEntry.reversal_of_entry_id == reversal_of_entry_id)
        q = q.strip()
        if q:
            stmt = stmt.where(
                or_(
                    func.strpos(func.lower(AccountingEntry.entry_number), func.lower(q)) > 0,
                    func.strpos(func.lower(AccountingEntry.memo), func.lower(q)) > 0,
                )
            )
        if date_from is not None:
            stmt = stmt.where(AccountingEntry.entry_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(AccountingEntry.entry_date <= date_to)
        stmt = (
            stmt.order_by(
                AccountingEntry.entry_date.desc(),
                AccountingEntry.entry_number.desc(),
                AccountingEntry.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())
