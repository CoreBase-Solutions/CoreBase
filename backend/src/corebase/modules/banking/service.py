"""Persisted Bank-Client services: accounts, multi-bank CSV import with SHA-256 dedup."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.policy import Actor, PolicyService
from corebase.modules.banking.models import BankAccount, BankStatement, BankTransaction
from corebase.modules.banking.schemas import BankAccountCreate

MAX_PAGE_LIMIT = 100
_MAX_ROWS = 5_000


def _normalize_amount(raw: str) -> str:
    cleaned = raw.replace(" ", "").replace("\u00a0", "")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts) == 2 and len(parts[1]) <= 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    return cleaned


def _parse_date(raw: str) -> date:
    s = raw.strip()
    if not s:
        return datetime.now(UTC).date()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return datetime.now(UTC).date()


def _pick(row: dict[str, str], keys: tuple[str, ...]) -> str:
    for k in keys:
        if row.get(k):
            return row[k].strip()
    return ""


async def list_accounts(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[BankAccount]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(BankAccount.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(BankAccount)
                .where(*filters)
                .order_by(BankAccount.bank_name.asc(), BankAccount.iban.asc())
            )
        ).all()
    )


async def create_account(
    session: AsyncSession, actor: Actor, data: BankAccountCreate
) -> BankAccount:
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    acct = BankAccount(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        bank_name=data.bank_name,
        iban=data.iban.replace(" ", "").upper(),
        swift=data.swift.upper() if data.swift else None,
        currency=data.currency,
        gl_account_id=data.gl_account_id,
        current_balance=quantize_currency(parse_exact_decimal(data.opening_balance), data.currency),
    )
    session.add(acct)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Bank account IBAN '{acct.iban}' already exists.") from exc

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="banking.account.created",
        resource_type="bank_account",
        resource_id=acct.id,
        payload={"bank_name": acct.bank_name, "iban": acct.iban, "currency": acct.currency},
    )
    await session.commit()
    return acct


async def list_transactions(
    session: AsyncSession,
    actor: Actor,
    *,
    company_id: UUID | None = None,
    bank_account_id: UUID | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[BankTransaction], int]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    limit = max(1, min(limit, MAX_PAGE_LIMIT))
    offset = max(0, offset)
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(BankTransaction.company_id.in_(allowed))
    if bank_account_id is not None:
        filters.append(BankTransaction.bank_account_id == bank_account_id)
    if status:
        filters.append(BankTransaction.status == status)

    total = int((await session.scalar(select(func.count(BankTransaction.id)).where(*filters))) or 0)
    rows = list(
        (
            await session.scalars(
                select(BankTransaction)
                .where(*filters)
                .order_by(BankTransaction.tx_date.desc(), BankTransaction.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return rows, total


async def import_csv_statement(
    session: AsyncSession,
    actor: Actor,
    *,
    bank_account_id: UUID,
    filename: str,
    raw_bytes: bytes,
    bank_format: str = "generic",
) -> tuple[BankStatement, int, int, Decimal]:
    """Import Kapital/PASHA/ABB/Access/Respublika/generic CSV with SHA-256 deduplication."""
    acct = await session.scalar(
        select(BankAccount).where(BankAccount.id == bank_account_id).with_for_update()
    )
    if acct is None:
        raise NotFoundError("Bank account not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=acct.company_id
    )
    if not raw_bytes:
        raise ValidationError("Bank statement CSV file is empty.")
    try:
        text_data = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("Bank statement CSV must be UTF-8 encoded.") from exc

    lines = text_data.splitlines()
    first_line = lines[0] if lines else ""
    delim = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text_data), delimiter=delim)

    existing_hashes = set(
        (
            await session.scalars(
                select(BankTransaction.external_hash).where(
                    BankTransaction.bank_account_id == acct.id
                )
            )
        ).all()
    )

    stmt = BankStatement(
        tenant_id=actor.tenant_id,
        company_id=acct.company_id,
        bank_account_id=acct.id,
        bank_format=bank_format,
        filename=filename[:255],
        statement_date=datetime.now(UTC).date(),
        row_count=0,
        imported_by=actor.user_id,
    )
    session.add(stmt)
    await session.flush()

    imported = 0
    skipped = 0
    balance_delta = Decimal("0")

    for idx, raw_row in enumerate(reader, start=2):
        if idx - 1 > _MAX_ROWS:
            raise ValidationError(f"Bank statement exceeds maximum of {_MAX_ROWS} rows.")
        row = {
            (k or "").strip().lower().replace(" ", "_"): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None
        }

        credit_raw = _pick(row, ("credit", "kredit", "daxil_olma", "inflow"))
        debit_raw = _pick(row, ("debit", "debet", "məxaric", "mexaric", "outflow"))
        amt_raw = _pick(row, ("amount", "məbləğ", "mebleg"))

        direction = "credit"
        amount = Decimal("0")
        if credit_raw and _normalize_amount(credit_raw) not in ("", "0", "0.00"):
            amount = abs(parse_exact_decimal(_normalize_amount(credit_raw)))
            direction = "credit"
        elif debit_raw and _normalize_amount(debit_raw) not in ("", "0", "0.00"):
            amount = abs(parse_exact_decimal(_normalize_amount(debit_raw)))
            direction = "debit"
        elif amt_raw:
            signed = parse_exact_decimal(_normalize_amount(amt_raw))
            if signed == 0:
                continue
            direction = "credit" if signed > 0 else "debit"
            amount = abs(signed)
        else:
            continue

        amount = quantize_currency(amount, acct.currency).quantize(MONEY_SCALE)
        if amount <= 0:
            continue

        tx_date = _parse_date(_pick(row, ("date", "tarix", "payment_date", "value_date")))
        ref = _pick(row, ("reference", "description", "təyinat", "teyinat", "details", "memo"))[
            :500
        ]
        cp = _pick(
            row,
            ("counterparty", "partner", "payer", "qarşı_tərəf", "qarsi_teref", "sender"),  # noqa: RUF001
        )[:250]
        cur = (_pick(row, ("currency", "valyuta", "ccy")) or acct.currency).upper()[:3]

        hash_input = f"{acct.id}|{tx_date.isoformat()}|{direction}|{amount:.6f}|{cur}|{cp}|{ref}"
        ext_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
        if ext_hash in existing_hashes:
            skipped += 1
            continue
        existing_hashes.add(ext_hash)

        session.add(
            BankTransaction(
                tenant_id=actor.tenant_id,
                company_id=acct.company_id,
                bank_account_id=acct.id,
                statement_id=stmt.id,
                tx_date=tx_date,
                direction=direction,
                amount=amount,
                currency=cur,
                counterparty=cp,
                reference=ref,
                external_hash=ext_hash,
                status="unmatched",
            )
        )
        imported += 1
        balance_delta += amount if direction == "credit" else -amount

    stmt.row_count = imported
    acct.current_balance = quantize_currency(acct.current_balance + balance_delta, acct.currency)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="banking.statement.imported",
        resource_type="bank_statement",
        resource_id=stmt.id,
        payload={"imported": imported, "skipped": skipped, "bank_format": bank_format},
    )
    await session.commit()
    return stmt, imported, skipped, acct.current_balance


async def ignore_transaction(session: AsyncSession, actor: Actor, tx_id: UUID) -> BankTransaction:
    tx = await session.scalar(
        select(BankTransaction).where(BankTransaction.id == tx_id).with_for_update()
    )
    if tx is None:
        raise NotFoundError("Bank transaction not found.")
    await PolicyService.require(session, actor, "accounting.entry.draft", company_id=tx.company_id)
    if tx.status == "reconciled":
        raise ConflictError("Cannot ignore an already reconciled bank transaction.")
    tx.status = "ignored"
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="banking.transaction.ignored",
        resource_type="bank_transaction",
        resource_id=tx.id,
    )
    await session.commit()
    return tx
