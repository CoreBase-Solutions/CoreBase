"""Accounting Core HTTP API — Phase 8.1 Specification.

Mounted by the composition root (main.py).
Security Conventions:
- Session auth through get_security_context
- Server-authoritative tenancy and user identity
- Closed extra="forbid" Pydantic schemas (INV-15)
- Every route authorizes through require_permission -> PolicyService (INV-21)
- Domain errors mapped via map_accounting_error (RFC 7807 problem details)
"""

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import (
    AuditService,
    Page,
    SecurityContext,
    get_security_context,
    get_settings,
    require_permission,
    tenant_session,
)

from .errors import map_accounting_error
from .models import (
    AccountingAccount,
    AccountingEntry,
    AccountingFiscalPeriod,
    AccountingFiscalYear,
    AccountingJournal,
)
from .schemas import (
    AccountActivityResponse,
    AccountBalanceResponse,
    AccountCreateBody,
    AccountResponse,
    AccountUpdateBody,
    FiscalPeriodCreateBody,
    FiscalPeriodLockBody,
    FiscalPeriodResponse,
    FiscalYearCreateBody,
    FiscalYearResponse,
    JournalCreateBody,
    JournalEntryCreateBody,
    JournalEntryResponse,
    JournalEntryReverseBody,
    JournalLineResponse,
    JournalResponse,
)
from .services import (
    AccountService,
    FiscalPeriodService,
    JournalService,
    PostingEngine,
    ReversalService,
)

ACCOUNTING_PREFIX = "/accounting"

router_accounting = APIRouter(prefix=ACCOUNTING_PREFIX, tags=["accounting"])


def _actor(ctx: SecurityContext) -> Actor:
    return ctx.actor


async def _audit_setup(
    session: AsyncSession,
    ctx: SecurityContext,
    *,
    resource: str,
    change: str,
    resource_id: UUID,
    company_id: UUID,
) -> None:
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action=f"accounting.{resource}.{change}",
        resource_type=f"accounting_{resource}",
        resource_id=str(resource_id),
        context={"company_id": str(company_id)},
    )


def _to_account_response(acc: AccountingAccount) -> AccountResponse:
    return AccountResponse(
        id=acc.id,
        tenant_id=acc.tenant_id,
        company_id=acc.company_id,
        account_code=acc.account_code,
        account_name=acc.account_name,
        account_class=acc.account_class,
        account_type=acc.account_type,
        normal_balance=acc.normal_balance,
        parent_account_id=acc.parent_account_id,
        currency=acc.currency,
        is_reconciliation=acc.is_reconciliation,
        is_active=acc.is_active,
        allow_posting=acc.allow_posting,
        created_at=acc.created_at,
        updated_at=acc.updated_at,
    )


def _to_fiscal_year_response(fy: AccountingFiscalYear) -> FiscalYearResponse:
    return FiscalYearResponse(
        id=fy.id,
        tenant_id=fy.tenant_id,
        company_id=fy.company_id,
        year_name=fy.year_name,
        start_date=fy.start_date,
        end_date=fy.end_date,
        is_closed=fy.is_closed,
        closed_at=fy.closed_at,
        closed_by_user_id=fy.closed_by_user_id,
        created_at=fy.created_at,
        updated_at=fy.updated_at,
    )


def _to_fiscal_period_response(p: AccountingFiscalPeriod) -> FiscalPeriodResponse:
    return FiscalPeriodResponse(
        id=p.id,
        tenant_id=p.tenant_id,
        company_id=p.company_id,
        fiscal_year_id=p.fiscal_year_id,
        period_number=p.period_number,
        period_name=p.period_name,
        start_date=p.start_date,
        end_date=p.end_date,
        status=p.status,
        locked_at=p.locked_at,
        locked_by_user_id=p.locked_by_user_id,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _to_journal_response(j: AccountingJournal) -> JournalResponse:
    return JournalResponse(
        id=j.id,
        tenant_id=j.tenant_id,
        company_id=j.company_id,
        journal_code=j.journal_code,
        journal_name=j.journal_name,
        journal_type=j.journal_type,
        default_debit_account_id=j.default_debit_account_id,
        default_credit_account_id=j.default_credit_account_id,
        is_active=j.is_active,
        created_at=j.created_at,
        updated_at=j.updated_at,
    )


def _to_entry_response(e: AccountingEntry) -> JournalEntryResponse:
    lines = [
        JournalLineResponse(
            id=line.id,
            entry_id=line.entry_id,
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
        for line in getattr(e, "lines", [])
    ]
    tot_debit = sum((line.debit_amount for line in lines), Decimal("0.000000"))
    tot_credit = sum((line.credit_amount for line in lines), Decimal("0.000000"))

    return JournalEntryResponse(
        id=e.id,
        tenant_id=e.tenant_id,
        company_id=e.company_id,
        journal_id=e.journal_id,
        period_id=e.period_id,
        entry_number=e.entry_number,
        entry_date=e.entry_date,
        status=e.status,
        total_debit=tot_debit,
        total_credit=tot_credit,
        memo=e.memo,
        source_document_type=e.source_document_type,
        source_document_id=e.source_document_id,
        reversal_of_entry_id=e.reversal_of_entry_id,
        reversal_reason=e.reversal_reason,
        created_by_user_id=e.created_by_user_id,
        approved_by_user_id=e.approved_by_user_id,
        posted_at=e.posted_at,
        posted_by_user_id=e.posted_by_user_id,
        created_at=e.created_at,
        updated_at=e.updated_at,
        lines=lines,
    )


# ==============================================================================
# Accounts Endpoints
# ==============================================================================


@router_accounting.get(
    "/accounts",
    response_model=list[AccountResponse],
    operation_id="listAccounts",
    dependencies=[Depends(require_permission("corebase.accounting.accounts.read"))],
)
async def list_accounts(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
    is_active: bool | None = None,
) -> list[AccountResponse]:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = AccountService(session)
            accounts = await service.list_accounts(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                is_active=is_active,
                limit=page.limit,
                offset=page.offset,
            )
            return [_to_account_response(acc) for acc in accounts]
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/accounts",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createAccount",
    dependencies=[Depends(require_permission("corebase.accounting.accounts.manage"))],
)
async def create_account(
    body: AccountCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> AccountResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = AccountService(session)
            account = await service.create_account(tenant_id=ctx.tenant_id, body=body)
            await _audit_setup(
                session,
                ctx,
                resource="account",
                change="created",
                resource_id=account.id,
                company_id=account.company_id,
            )
            return _to_account_response(account)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.get(
    "/accounts/{id}",
    response_model=AccountResponse,
    operation_id="getAccount",
    dependencies=[Depends(require_permission("corebase.accounting.accounts.read"))],
)
async def get_account(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> AccountResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = AccountService(session)
            account = await service.get_account(tenant_id=ctx.tenant_id, account_id=id)
            return _to_account_response(account)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.patch(
    "/accounts/{id}",
    response_model=AccountResponse,
    operation_id="updateAccount",
    dependencies=[Depends(require_permission("corebase.accounting.accounts.manage"))],
)
async def update_account(
    id: UUID,
    body: AccountUpdateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> AccountResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = AccountService(session)
            account = await service.update_account(
                tenant_id=ctx.tenant_id, account_id=id, body=body
            )
            await _audit_setup(
                session,
                ctx,
                resource="account",
                change="updated",
                resource_id=account.id,
                company_id=account.company_id,
            )
            return _to_account_response(account)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


# ==============================================================================
# Fiscal Years & Periods Endpoints
# ==============================================================================


@router_accounting.get(
    "/fiscal-years",
    response_model=list[FiscalYearResponse],
    operation_id="listFiscalYears",
    dependencies=[Depends(require_permission("corebase.accounting.periods.read"))],
)
async def list_fiscal_years(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
) -> list[FiscalYearResponse]:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            years = await FiscalPeriodService(session).list_years(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                limit=page.limit,
                offset=page.offset,
            )
            return [_to_fiscal_year_response(year) for year in years]
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/fiscal-years",
    response_model=FiscalYearResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createFiscalYear",
    dependencies=[Depends(require_permission("corebase.accounting.periods.manage"))],
)
async def create_fiscal_year(
    body: FiscalYearCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> FiscalYearResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = FiscalPeriodService(session)
            fy = await service.create_fiscal_year(tenant_id=ctx.tenant_id, body=body)
            await _audit_setup(
                session,
                ctx,
                resource="fiscal_year",
                change="created",
                resource_id=fy.id,
                company_id=fy.company_id,
            )
            return _to_fiscal_year_response(fy)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.get(
    "/fiscal-periods",
    response_model=list[FiscalPeriodResponse],
    operation_id="listFiscalPeriods",
    dependencies=[Depends(require_permission("corebase.accounting.periods.read"))],
)
async def list_fiscal_periods(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
    on_date: date | None = None,
) -> list[FiscalPeriodResponse]:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = FiscalPeriodService(session)
            periods = await service.list_periods(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                on_date=on_date,
                limit=page.limit,
                offset=page.offset,
            )
            return [_to_fiscal_period_response(p) for p in periods]
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/fiscal-periods",
    response_model=FiscalPeriodResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createFiscalPeriod",
    dependencies=[Depends(require_permission("corebase.accounting.periods.manage"))],
)
async def create_fiscal_period(
    body: FiscalPeriodCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> FiscalPeriodResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = FiscalPeriodService(session)
            period = await service.create_fiscal_period(tenant_id=ctx.tenant_id, body=body)
            await _audit_setup(
                session,
                ctx,
                resource="fiscal_period",
                change="created",
                resource_id=period.id,
                company_id=period.company_id,
            )
            return _to_fiscal_period_response(period)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/fiscal-periods/{id}/lock",
    response_model=FiscalPeriodResponse,
    operation_id="lockFiscalPeriod",
    dependencies=[Depends(require_permission("corebase.accounting.periods.manage"))],
)
async def lock_fiscal_period(
    id: UUID,
    body: FiscalPeriodLockBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> FiscalPeriodResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = FiscalPeriodService(session)
            period = await service.lock_period(
                tenant_id=ctx.tenant_id,
                period_id=id,
                status=body.status,
                user_id=ctx.user_id,
                actor=_actor(ctx),
            )
            await _audit_setup(
                session,
                ctx,
                resource="fiscal_period",
                change=period.status.lower(),
                resource_id=period.id,
                company_id=period.company_id,
            )
            return _to_fiscal_period_response(period)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


# ==============================================================================
# Journals Endpoints
# ==============================================================================


@router_accounting.get(
    "/journals",
    response_model=list[JournalResponse],
    operation_id="listJournals",
    dependencies=[Depends(require_permission("corebase.accounting.journals.read"))],
)
async def list_journals(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
) -> list[JournalResponse]:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = JournalService(session)
            journals = await service.list_journals(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                limit=page.limit,
                offset=page.offset,
            )
            return [_to_journal_response(j) for j in journals]
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/journals",
    response_model=JournalResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createJournal",
    dependencies=[Depends(require_permission("corebase.accounting.journals.manage"))],
)
async def create_journal(
    body: JournalCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> JournalResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            service = JournalService(session)
            journal = await service.create_journal(tenant_id=ctx.tenant_id, body=body)
            await _audit_setup(
                session,
                ctx,
                resource="journal",
                change="created",
                resource_id=journal.id,
                company_id=journal.company_id,
            )
            return _to_journal_response(journal)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.get(
    "/journals/{id}",
    response_model=JournalResponse,
    operation_id="getJournal",
    dependencies=[Depends(require_permission("corebase.accounting.journals.read"))],
)
async def get_journal(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> JournalResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            service = JournalService(session)
            journal = await service.get_journal(tenant_id=ctx.tenant_id, journal_id=id)
            return _to_journal_response(journal)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


# ==============================================================================
# Journal Entries Endpoints
# ==============================================================================


@router_accounting.get(
    "/balances",
    response_model=list[AccountBalanceResponse],
    operation_id="listAccountBalances",
    dependencies=[
        Depends(require_permission("corebase.accounting.accounts.read")),
        Depends(require_permission("corebase.accounting.entries.read")),
    ],
)
async def list_account_balances(
    company_id: UUID,
    as_of: date,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
) -> list[AccountBalanceResponse]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        return await AccountService(session).list_balances(
            tenant_id=ctx.tenant_id,
            company_id=company_id,
            as_of=as_of,
            limit=page.limit,
            offset=page.offset,
        )


@router_accounting.get(
    "/accounts/{account_id}/activity",
    response_model=list[AccountActivityResponse],
    operation_id="listAccountActivity",
    dependencies=[
        Depends(require_permission("corebase.accounting.accounts.read")),
        Depends(require_permission("corebase.accounting.entries.read")),
    ],
)
async def list_account_activity(
    account_id: UUID,
    company_id: UUID,
    as_of: date,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
) -> list[AccountActivityResponse]:
    async with tenant_session(get_settings(), ctx.tenant_id, commit=False) as session:
        return await AccountService(session).list_activity(
            tenant_id=ctx.tenant_id,
            company_id=company_id,
            account_id=account_id,
            as_of=as_of,
            limit=page.limit,
            offset=page.offset,
        )


@router_accounting.get(
    "/entries",
    response_model=list[JournalEntryResponse],
    operation_id="listEntries",
    dependencies=[Depends(require_permission("corebase.accounting.entries.read"))],
)
async def list_entries(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    page: Annotated[Page, Depends(Page)],
    company_id: UUID | None = None,
    journal_id: UUID | None = None,
    period_id: UUID | None = None,
    status: str | None = None,
    reversal_of_entry_id: UUID | None = None,
    q: Annotated[str, Query(max_length=160)] = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[JournalEntryResponse]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(422, "The start date must be on or before the end date.")
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            engine = PostingEngine(session)
            entries = await engine.list_entries(
                tenant_id=ctx.tenant_id,
                company_id=company_id,
                journal_id=journal_id,
                period_id=period_id,
                status=status,
                reversal_of_entry_id=reversal_of_entry_id,
                q=q,
                date_from=date_from,
                date_to=date_to,
                limit=page.limit,
                offset=page.offset,
            )
            return [_to_entry_response(e) for e in entries]
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/entries",
    response_model=JournalEntryResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createEntry",
    dependencies=[Depends(require_permission("corebase.accounting.entries.create"))],
)
async def create_entry(
    body: JournalEntryCreateBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> JournalEntryResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            engine = PostingEngine(session)
            entry = await engine.create_draft_entry(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                actor=_actor(ctx),
                body=body,
                idempotency_key=idempotency_key,
            )
            # Re-read with lines
            fresh = await engine.get_entry(tenant_id=ctx.tenant_id, entry_id=entry.id)
            return _to_entry_response(fresh)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.get(
    "/entries/{id}",
    response_model=JournalEntryResponse,
    operation_id="getEntry",
    dependencies=[Depends(require_permission("corebase.accounting.entries.read"))],
)
async def get_entry(
    id: UUID,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> JournalEntryResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=False) as session:
            engine = PostingEngine(session)
            entry = await engine.get_entry(tenant_id=ctx.tenant_id, entry_id=id)
            return _to_entry_response(entry)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/entries/{id}/post",
    response_model=JournalEntryResponse,
    operation_id="postEntry",
    dependencies=[Depends(require_permission("corebase.accounting.entries.post"))],
)
async def post_entry(
    id: UUID,
    response: Response,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JournalEntryResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            engine = PostingEngine(session)
            entry, status_code = await engine.post_entry(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                actor=_actor(ctx),
                entry_id=id,
                idempotency_key=idempotency_key,
            )
            response.status_code = status_code
            fresh = await engine.get_entry(tenant_id=ctx.tenant_id, entry_id=entry.id)
            return _to_entry_response(fresh)
    except Exception as exc:
        raise map_accounting_error(exc) from exc


@router_accounting.post(
    "/entries/{id}/reverse",
    response_model=JournalEntryResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="reverseEntry",
    dependencies=[Depends(require_permission("corebase.accounting.entries.reverse"))],
)
async def reverse_entry(
    id: UUID,
    body: JournalEntryReverseBody,
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
) -> JournalEntryResponse:
    settings = get_settings()
    try:
        async with tenant_session(settings, ctx.tenant_id, commit=True) as session:
            reversal = ReversalService(session)
            rev_entry = await reversal.reverse_entry(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                actor=_actor(ctx),
                entry_id=id,
                reason=body.reason,
                accounting_date=body.accounting_date,
            )
            engine = PostingEngine(session)
            fresh = await engine.get_entry(tenant_id=ctx.tenant_id, entry_id=rev_entry.id)
            return _to_entry_response(fresh)
    except Exception as exc:
        raise map_accounting_error(exc) from exc
