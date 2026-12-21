"""Accounting Core FastAPI routes (CoA, Cost Centers, Auto-GL Defaults, IAS 21 & Close)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.accounting import closing_service, reports_service, service
from corebase.modules.accounting.models import JournalEntry, JournalLine
from corebase.modules.accounting.schemas import (
    AccountActivityRow,
    AccountCreate,
    AccountOut,
    CloseFiscalYearRequest,
    CompanyAccountingDefaultsOut,
    CompanyAccountingDefaultsUpdate,
    CostCenterCreate,
    CostCenterOut,
    FinancialStatementsOut,
    FiscalPeriodCreate,
    FiscalPeriodOut,
    FxRateOut,
    FxRateUpsert,
    FxRevaluationRequest,
    JournalCreate,
    JournalEntryCreate,
    JournalEntryOut,
    JournalEntryUpdate,
    JournalLineOut,
    JournalOut,
    JournalReverseRequest,
    TrialBalanceOut,
)

accounting_router = APIRouter(prefix="/api/v1/accounting", tags=["accounting"])


def _entry_out(e: JournalEntry, lines: list[JournalLine]) -> JournalEntryOut:
    out = JournalEntryOut.model_validate(e)
    out.lines = [JournalLineOut.model_validate(ln) for ln in lines]
    return out


@accounting_router.get("/accounts", response_model=list[AccountOut])
async def accounts_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[AccountOut]:
    rows = await service.list_accounts(session, actor, company_id=company_id)
    return [AccountOut.model_validate(r) for r in rows]


@accounting_router.post("/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
async def accounts_create(
    body: AccountCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> AccountOut:
    return AccountOut.model_validate(await service.create_account(session, actor, body))


@accounting_router.get("/cost-centers", response_model=list[CostCenterOut])
async def cost_centers_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[CostCenterOut]:
    rows = await service.list_cost_centers(session, actor, company_id=company_id)
    return [CostCenterOut.model_validate(r) for r in rows]


@accounting_router.post(
    "/cost-centers", response_model=CostCenterOut, status_code=status.HTTP_201_CREATED
)
async def cost_centers_create(
    body: CostCenterCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CostCenterOut:
    return CostCenterOut.model_validate(await service.create_cost_center(session, actor, body))


@accounting_router.get("/defaults", response_model=CompanyAccountingDefaultsOut | None)
async def defaults_get(
    company_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CompanyAccountingDefaultsOut | None:
    row = await closing_service.get_defaults(session, actor, company_id)
    return CompanyAccountingDefaultsOut.model_validate(row) if row is not None else None


@accounting_router.put("/defaults", response_model=CompanyAccountingDefaultsOut)
async def defaults_upsert(
    body: CompanyAccountingDefaultsUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CompanyAccountingDefaultsOut:
    row = await closing_service.upsert_defaults(session, actor, body)
    return CompanyAccountingDefaultsOut.model_validate(row)


@accounting_router.post("/defaults/auto-configure", response_model=CompanyAccountingDefaultsOut)
async def defaults_auto_configure(
    company_id: UUID,
    auto_post_enabled: bool = True,
    auto_post_mode: str = "draft",
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CompanyAccountingDefaultsOut:
    row = await closing_service.auto_configure_defaults(
        session,
        actor,
        company_id,
        auto_post_enabled=auto_post_enabled,
        auto_post_mode=auto_post_mode,
    )
    return CompanyAccountingDefaultsOut.model_validate(row)


@accounting_router.put("/fx-rates", response_model=FxRateOut)
async def fx_rates_upsert(
    body: FxRateUpsert,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FxRateOut:
    row = await closing_service.upsert_fx_rate(session, actor, body)
    return FxRateOut.model_validate(row)


@accounting_router.get(
    "/accounts/{account_id}/activity",
    response_model=PaginatedResponse[AccountActivityRow],
)
async def account_activity_list(
    account_id: UUID,
    as_of: date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[AccountActivityRow]:
    rows, total = await service.account_activity(
        session, actor, account_id, as_of=as_of, limit=limit, offset=offset
    )
    return PaginatedResponse(items=rows, total=total, limit=limit, offset=offset)


@accounting_router.get("/periods", response_model=list[FiscalPeriodOut])
async def periods_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[FiscalPeriodOut]:
    rows = await service.list_periods(session, actor, company_id=company_id)
    return [FiscalPeriodOut.model_validate(r) for r in rows]


@accounting_router.post(
    "/periods", response_model=FiscalPeriodOut, status_code=status.HTTP_201_CREATED
)
async def periods_create(
    body: FiscalPeriodCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FiscalPeriodOut:
    return FiscalPeriodOut.model_validate(await service.create_period(session, actor, body))


@accounting_router.post("/periods/{period_id}/close", response_model=FiscalPeriodOut)
async def periods_close(
    period_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FiscalPeriodOut:
    return FiscalPeriodOut.model_validate(await service.close_period(session, actor, period_id))


@accounting_router.get("/journals", response_model=list[JournalOut])
async def journals_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[JournalOut]:
    rows = await service.list_journals(session, actor, company_id=company_id)
    return [JournalOut.model_validate(r) for r in rows]


@accounting_router.post("/journals", response_model=JournalOut, status_code=status.HTTP_201_CREATED)
async def journals_create(
    body: JournalCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalOut:
    return JournalOut.model_validate(await service.create_journal(session, actor, body))


@accounting_router.get("/entries", response_model=PaginatedResponse[JournalEntryOut])
async def entries_list(
    company_id: UUID | None = None,
    journal_id: UUID | None = None,
    entry_status: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[JournalEntryOut]:
    rows, total = await service.list_entries(
        session,
        actor,
        company_id=company_id,
        journal_id=journal_id,
        status=entry_status,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[_entry_out(e, lines) for e, lines in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@accounting_router.get("/entries/{entry_id}", response_model=JournalEntryOut)
async def entries_get(
    entry_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await service.get_entry(session, actor, entry_id)
    return _entry_out(e, lines)


@accounting_router.post(
    "/entries", response_model=JournalEntryOut, status_code=status.HTTP_201_CREATED
)
async def entries_create(
    body: JournalEntryCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await service.create_draft_entry(session, actor, body)
    return _entry_out(e, lines)


@accounting_router.patch("/entries/{entry_id}", response_model=JournalEntryOut)
async def entries_update(
    entry_id: UUID,
    body: JournalEntryUpdate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await service.update_draft_entry(session, actor, entry_id, body)
    return _entry_out(e, lines)


@accounting_router.delete("/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def entries_delete(
    entry_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> None:
    await service.delete_draft_entry(session, actor, entry_id)


@accounting_router.post("/entries/{entry_id}/post", response_model=JournalEntryOut)
async def entries_post(
    entry_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await service.post_entry(session, actor, entry_id)
    return _entry_out(e, lines)


@accounting_router.post(
    "/entries/{entry_id}/reverse",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def entries_reverse(
    entry_id: UUID,
    body: JournalReverseRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await service.reverse_entry(
        session, actor, entry_id, reversal_date=body.reversal_date, memo=body.memo
    )
    return _entry_out(e, lines)


@accounting_router.post(
    "/fx-revaluation",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def fx_revaluation_run(
    body: FxRevaluationRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await closing_service.run_fx_revaluation(session, actor, body)
    return _entry_out(e, lines)


@accounting_router.post(
    "/close-fiscal-year",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
async def fiscal_year_close(
    body: CloseFiscalYearRequest,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> JournalEntryOut:
    e, lines = await closing_service.close_fiscal_year(session, actor, body)
    return _entry_out(e, lines)


@accounting_router.get("/trial-balance", response_model=TrialBalanceOut)
async def get_trial_balance(
    company_id: UUID,
    as_of: date | None = None,
    currency: str | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> TrialBalanceOut:
    return await service.trial_balance(
        session, actor, company_id=company_id, as_of=as_of, currency=currency
    )


@accounting_router.get("/financial-statements", response_model=FinancialStatementsOut)
async def get_financial_statements(
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> FinancialStatementsOut:
    return await service.financial_statements(
        session, actor, company_id=company_id, date_from=date_from, date_to=date_to
    )


@accounting_router.get("/general-ledger", response_model=reports_service.GeneralLedgerOut)
async def get_general_ledger(
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> reports_service.GeneralLedgerOut:
    return await reports_service.general_ledger(
        session, actor, company_id=company_id, date_from=date_from, date_to=date_to
    )


@accounting_router.get("/cash-flow", response_model=reports_service.CashFlowOut)
async def get_cash_flow(
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> reports_service.CashFlowOut:
    return await reports_service.cash_flow_statement(
        session, actor, company_id=company_id, date_from=date_from, date_to=date_to
    )


@accounting_router.get("/reconciliation-act", response_model=reports_service.ReconciliationActOut)
async def get_reconciliation_act(
    company_id: UUID,
    party_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> reports_service.ReconciliationActOut:
    return await reports_service.reconciliation_act(
        session,
        actor,
        company_id=company_id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
    )


@accounting_router.get("/reconciliation-act.pdf")
async def get_reconciliation_act_pdf(
    company_id: UUID,
    party_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    act = await reports_service.reconciliation_act(
        session,
        actor,
        company_id=company_id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
    )
    pdf_bytes = reports_service.render_reconciliation_act_pdf(act)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="reconciliation-act.pdf"'},
    )


@accounting_router.get("/cost-center-pnl", response_model=reports_service.CostCenterPnlOut)
async def get_cost_center_pnl(
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> reports_service.CostCenterPnlOut:
    return await reports_service.cost_center_pnl(
        session, actor, company_id=company_id, date_from=date_from, date_to=date_to
    )
