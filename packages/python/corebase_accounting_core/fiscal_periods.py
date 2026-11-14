"""FiscalPeriodService business operations."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import DEFAULT_LIMIT

from .errors import (
    CompanyMismatchError,
    FiscalPeriodNotFoundError,
    FiscalPeriodOverlapError,
    FiscalYearClosedError,
    FiscalYearNotFoundError,
)
from .events import (
    emit_period_locked,
)
from .models import (
    AccountingFiscalPeriod,
    AccountingFiscalYear,
)
from .schemas import (
    FiscalPeriodCreateBody,
    FiscalYearCreateBody,
)


class FiscalPeriodService:
    """Manages fiscal years and accounting periods with concurrency-safe locking."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _lock_calendar(self, tenant_id: UUID, company_id: UUID) -> None:
        # Serialize the overlap check and insert even for an empty calendar.
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"corebase.accounting.calendar:{tenant_id}:{company_id}"},
        )

    async def create_fiscal_year(
        self, *, tenant_id: UUID, body: FiscalYearCreateBody
    ) -> AccountingFiscalYear:
        if body.start_date >= body.end_date:
            raise FiscalPeriodOverlapError("Fiscal year start_date must precede end_date")

        await self._lock_calendar(tenant_id, body.company_id)
        # Check overlapping dates for same company
        existing = await self._session.execute(
            select(AccountingFiscalYear)
            .where(
                AccountingFiscalYear.tenant_id == tenant_id,
                AccountingFiscalYear.company_id == body.company_id,
                AccountingFiscalYear.start_date <= body.end_date,
                AccountingFiscalYear.end_date >= body.start_date,
            )
            .limit(1)
        )
        if existing.scalar_one_or_none() is not None:
            raise FiscalPeriodOverlapError("Fiscal year dates overlap with an existing fiscal year")

        fy = AccountingFiscalYear(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            year_name=body.year_name,
            start_date=body.start_date,
            end_date=body.end_date,
            is_closed=False,
        )
        self._session.add(fy)
        await self._session.flush()
        return fy

    async def create_fiscal_period(
        self, *, tenant_id: UUID, body: FiscalPeriodCreateBody
    ) -> AccountingFiscalPeriod:
        await self._lock_calendar(tenant_id, body.company_id)
        # Check fiscal year
        fy_res = await self._session.execute(
            select(AccountingFiscalYear).where(
                AccountingFiscalYear.tenant_id == tenant_id,
                AccountingFiscalYear.id == body.fiscal_year_id,
            )
        )
        fy = fy_res.scalar_one_or_none()
        if fy is None:
            raise FiscalYearNotFoundError("Fiscal year not found")
        if fy.company_id != body.company_id:
            raise CompanyMismatchError("Period company does not match fiscal year company")
        if fy.is_closed:
            raise FiscalYearClosedError("Cannot add periods to a closed fiscal year")

        if body.start_date < fy.start_date or body.end_date > fy.end_date:
            raise FiscalPeriodOverlapError(
                "Period dates must lie entirely within fiscal year dates"
            )
        if body.start_date > body.end_date:
            raise FiscalPeriodOverlapError("Period start_date must precede or equal end_date")

        overlap = await self._session.scalar(
            select(AccountingFiscalPeriod.id)
            .where(
                AccountingFiscalPeriod.tenant_id == tenant_id,
                AccountingFiscalPeriod.company_id == body.company_id,
                AccountingFiscalPeriod.start_date <= body.end_date,
                AccountingFiscalPeriod.end_date >= body.start_date,
            )
            .limit(1)
        )
        if overlap is not None:
            raise FiscalPeriodOverlapError()

        period = AccountingFiscalPeriod(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            fiscal_year_id=body.fiscal_year_id,
            period_number=body.period_number,
            period_name=body.period_name,
            start_date=body.start_date,
            end_date=body.end_date,
            status="OPEN",
        )
        self._session.add(period)
        await self._session.flush()
        return period

    async def lock_period(
        self, *, tenant_id: UUID, period_id: UUID, status: str, user_id: UUID, actor: Actor
    ) -> AccountingFiscalPeriod:
        # Serialized row lock
        res = await self._session.execute(
            select(AccountingFiscalPeriod)
            .where(
                AccountingFiscalPeriod.tenant_id == tenant_id,
                AccountingFiscalPeriod.id == period_id,
            )
            .with_for_update()
        )
        period = res.scalar_one_or_none()
        if period is None:
            raise FiscalPeriodNotFoundError("Fiscal period not found")

        period.status = status
        period.locked_at = datetime.now(UTC)
        period.locked_by_user_id = user_id
        await self._session.flush()

        await emit_period_locked(
            self._session,
            tenant_id=tenant_id,
            company_id=period.company_id,
            actor=actor,
            period_id=period.id,
            status=status,
        )
        return period

    async def list_years(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[AccountingFiscalYear]:
        stmt = select(AccountingFiscalYear).where(AccountingFiscalYear.tenant_id == tenant_id)
        if company_id is not None:
            stmt = stmt.where(AccountingFiscalYear.company_id == company_id)
        rows = await self._session.scalars(
            stmt.order_by(AccountingFiscalYear.start_date.desc(), AccountingFiscalYear.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows)

    async def list_periods(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        on_date: date | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[AccountingFiscalPeriod]:
        stmt = select(AccountingFiscalPeriod).where(AccountingFiscalPeriod.tenant_id == tenant_id)
        if company_id is not None:
            stmt = stmt.where(AccountingFiscalPeriod.company_id == company_id)
        if on_date is not None:
            stmt = stmt.where(
                AccountingFiscalPeriod.start_date <= on_date,
                AccountingFiscalPeriod.end_date >= on_date,
            )
        stmt = (
            stmt.order_by(AccountingFiscalPeriod.start_date.asc(), AccountingFiscalPeriod.id.asc())
            .limit(limit)
            .offset(offset)
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())
