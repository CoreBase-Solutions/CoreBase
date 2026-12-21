"""Persisted Bank-Client FastAPI routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.policy import Actor
from corebase.core.query import read_upload_limited
from corebase.core.router import get_current_actor
from corebase.core.schemas import PaginatedResponse
from corebase.modules.banking import service
from corebase.modules.banking.schemas import (
    BankAccountCreate,
    BankAccountOut,
    BankFormat,
    BankStatementImportOut,
    BankTransactionOut,
)

banking_router = APIRouter(prefix="/api/v1/banking", tags=["banking"])
_MAX_CSV_BYTES = 5 * 1024 * 1024


@banking_router.get("/accounts", response_model=list[BankAccountOut])
async def accounts_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[BankAccountOut]:
    rows = await service.list_accounts(session, actor, company_id=company_id)
    return [BankAccountOut.model_validate(r) for r in rows]


@banking_router.post(
    "/accounts", response_model=BankAccountOut, status_code=status.HTTP_201_CREATED
)
async def accounts_create(
    body: BankAccountCreate,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BankAccountOut:
    return BankAccountOut.model_validate(await service.create_account(session, actor, body))


@banking_router.get("/transactions", response_model=PaginatedResponse[BankTransactionOut])
async def transactions_list(
    company_id: UUID | None = None,
    bank_account_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> PaginatedResponse[BankTransactionOut]:
    rows, total = await service.list_transactions(
        session,
        actor,
        company_id=company_id,
        bank_account_id=bank_account_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[BankTransactionOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@banking_router.post(
    "/accounts/{bank_account_id}/import-csv",
    response_model=BankStatementImportOut,
    status_code=status.HTTP_201_CREATED,
)
async def statement_import_csv(
    bank_account_id: UUID,
    bank_format: BankFormat = "generic",
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BankStatementImportOut:
    raw = await read_upload_limited(file, max_bytes=_MAX_CSV_BYTES, label="Bank statement CSV")
    stmt, imported, skipped, cur_bal = await service.import_csv_statement(
        session,
        actor,
        bank_account_id=bank_account_id,
        filename=file.filename or "statement.csv",
        raw_bytes=raw,
        bank_format=bank_format,
    )
    return BankStatementImportOut(
        statement_id=stmt.id,
        bank_account_id=bank_account_id,
        bank_format=bank_format,
        filename=stmt.filename,
        imported_count=imported,
        duplicate_skipped_count=skipped,
        current_balance=cur_bal,
    )


@banking_router.patch("/transactions/{tx_id}/ignore", response_model=BankTransactionOut)
async def transaction_ignore(
    tx_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> BankTransactionOut:
    return BankTransactionOut.model_validate(
        await service.ignore_transaction(session, actor, tx_id)
    )
