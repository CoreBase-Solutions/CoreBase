"""JournalService business operations."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import NumberingService
from corebase_core import DEFAULT_LIMIT

from .errors import (
    DuplicateJournalCodeError,
    JournalNotFoundError,
)
from .models import (
    AccountingJournal,
)
from .schemas import (
    JournalCreateBody,
)


class JournalService:
    """Manages journal definitions and numbering setup."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_journal(
        self, *, tenant_id: UUID, body: JournalCreateBody
    ) -> AccountingJournal:
        # Check duplicate code
        dup = await self._session.execute(
            select(AccountingJournal).where(
                AccountingJournal.tenant_id == tenant_id,
                AccountingJournal.company_id == body.company_id,
                AccountingJournal.journal_code == body.journal_code,
            )
        )
        if dup.scalar_one_or_none() is not None:
            raise DuplicateJournalCodeError(
                f"Journal with code '{body.journal_code}' already exists in company"
            )

        journal = AccountingJournal(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            journal_code=body.journal_code,
            journal_name=body.journal_name,
            journal_type=body.journal_type,
            default_debit_account_id=body.default_debit_account_id,
            default_credit_account_id=body.default_credit_account_id,
            is_active=True,
        )
        self._session.add(journal)
        await self._session.flush()

        # Ensure document numbering series for this journal in company
        numbering = NumberingService(self._session)
        await numbering.ensure_series(
            tenant_id=tenant_id,
            company_id=body.company_id,
            doc_type=f"JOURNAL_{body.journal_code}",
            prefix=body.journal_code,
        )

        return journal

    async def get_journal(self, *, tenant_id: UUID, journal_id: UUID) -> AccountingJournal:
        res = await self._session.execute(
            select(AccountingJournal).where(
                AccountingJournal.tenant_id == tenant_id,
                AccountingJournal.id == journal_id,
            )
        )
        j = res.scalar_one_or_none()
        if j is None:
            raise JournalNotFoundError(f"Journal {journal_id} not found")
        return j

    async def list_journals(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[AccountingJournal]:
        stmt = select(AccountingJournal).where(AccountingJournal.tenant_id == tenant_id)
        if company_id is not None:
            stmt = stmt.where(AccountingJournal.company_id == company_id)
        stmt = (
            stmt.order_by(AccountingJournal.journal_code.asc(), AccountingJournal.id.asc())
            .limit(limit)
            .offset(offset)
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())
