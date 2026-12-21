"""Azerbaijan CBAR daily FX rates & CSV bank statement invoice reconciliation preview."""

from __future__ import annotations

import csv
import io
from collections import OrderedDict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

import defusedxml.ElementTree as ET  # noqa: N817
import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import field_serializer
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.db import get_db
from corebase.core.errors import ValidationError
from corebase.core.models import Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import read_upload_limited
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictOutput
from corebase.modules.accounting.models import CbarRate
from corebase.modules.invoicing.models import Invoice

az_fx_router = APIRouter(prefix="/api/v1/localization/AZ", tags=["localization"])
bank_reconcile_router = APIRouter(prefix="/api/v1/invoicing", tags=["invoicing"])

_MAX_CBAR_CACHE = 64
_MAX_BANK_CSV_BYTES = 5 * 1024 * 1024
_MAX_BANK_CSV_ROWS = 5_000
_CBAR_CACHE: OrderedDict[date, CbarRatesOut] = OrderedDict()


class FxRateRow(StrictOutput):
    code: str
    name: str
    nominal: int
    value_azn: Decimal
    rate_per_unit: Decimal

    @field_serializer("value_azn", "rate_per_unit")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class CbarRatesOut(StrictOutput):
    as_of: date
    source: str
    rates: list[FxRateRow]


class BankStatementMatchOut(StrictOutput):
    row_number: int
    transaction_date: str
    reference: str
    counterparty: str
    currency: str
    amount: Decimal
    matched_invoice_id: UUID | None = None
    matched_invoice_number: str | None = None
    matched_party_name: str | None = None
    match_confidence: str = "unmatched"
    match_reason: str | None = None

    @field_serializer("amount")
    def _ser_amt(self, v: Decimal) -> str:
        return format(v, "f")


def parse_cbar_xml(xml_text: str, *, fallback_date: date | None = None) -> CbarRatesOut:
    """Parse official Central Bank of Azerbaijan XML exchange-rate bulletin."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValidationError(f"Invalid CBAR XML payload: {exc}") from exc

    raw_date = (root.attrib.get("Date") or "").strip()
    if raw_date and len(raw_date) == 10 and "." in raw_date:
        day, month, year = raw_date.split(".")
        as_of = date(int(year), int(month), int(day))
    else:
        as_of = fallback_date or datetime.now(UTC).date()

    rates: list[FxRateRow] = []
    for val_type in root.findall("ValType"):
        if "valyuta" not in (val_type.attrib.get("Type") or "").lower():
            continue
        for valute in val_type.findall("Valute"):
            code = (valute.attrib.get("Code") or "").strip().upper()
            if not code:
                continue
            nom_text = (valute.findtext("Nominal") or "1").strip()
            name = (valute.findtext("Name") or code).strip()
            val_text = (valute.findtext("Value") or "0").strip()
            try:
                nominal = max(1, int(Decimal(nom_text)))
                value_azn = parse_exact_decimal(val_text).quantize(MONEY_SCALE)
            except Exception:
                continue
            rate_per_unit = (value_azn / Decimal(nominal)).quantize(
                MONEY_SCALE, rounding=ROUND_HALF_UP
            )
            rates.append(
                FxRateRow(
                    code=code,
                    name=name,
                    nominal=nominal,
                    value_azn=value_azn,
                    rate_per_unit=rate_per_unit,
                )
            )
    rates.sort(key=lambda r: (0 if r.code in ("USD", "EUR", "GBP", "TRY", "RUB") else 1, r.code))
    return CbarRatesOut(
        as_of=as_of,
        source=f"https://www.cbar.az/currencies/{as_of.strftime('%d.%m.%Y')}.xml",
        rates=rates,
    )


async def persist_cbar_rates(session: AsyncSession, bulletin: CbarRatesOut) -> int:
    """Persist a parsed CBAR rate bulletin into the ``cbar_rates`` table."""
    if not bulletin.rates:
        return 0
    now = datetime.now(UTC)
    for row in bulletin.rates:
        stmt = (
            pg_insert(CbarRate)
            .values(
                rate_date=bulletin.as_of,
                currency_code=row.code,
                nominal=row.nominal,
                value_azn=row.value_azn,
                rate_per_unit=row.rate_per_unit,
                fetched_at=now,
            )
            .on_conflict_do_update(
                index_elements=["rate_date", "currency_code"],
                set_={
                    "nominal": row.nominal,
                    "value_azn": row.value_azn,
                    "rate_per_unit": row.rate_per_unit,
                    "fetched_at": now,
                },
            )
        )
        await session.execute(stmt)
    await session.commit()
    return len(bulletin.rates)


async def _load_stored_cbar_rates(session: AsyncSession, target: date) -> CbarRatesOut | None:
    """Load the latest persisted CBAR bulletin on or before ``target`` (holiday fallback)."""
    latest_date = await session.scalar(
        select(CbarRate.rate_date)
        .where(CbarRate.rate_date <= target)
        .order_by(CbarRate.rate_date.desc())
        .limit(1)
    )
    if latest_date is None:
        return None
    db_rows = list(
        (await session.scalars(select(CbarRate).where(CbarRate.rate_date == latest_date))).all()
    )
    if not db_rows:
        return None
    rates = [
        FxRateRow(
            code=r.currency_code,
            name=r.currency_code,
            nominal=r.nominal,
            value_azn=r.value_azn,
            rate_per_unit=r.rate_per_unit,
        )
        for r in db_rows
    ]
    rates.sort(key=lambda r: (0 if r.code in ("USD", "EUR", "GBP", "TRY", "RUB") else 1, r.code))
    return CbarRatesOut(
        as_of=latest_date,
        source=f"cbar_rates:{latest_date.isoformat()}",
        rates=rates,
    )


@az_fx_router.get("/fx-rates", response_model=CbarRatesOut)
async def get_az_cbar_fx_rates(
    as_of: date | None = None,
    _actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CbarRatesOut:
    """Fetch official daily CBAR exchange rates (persists to DB & falls back to last stored day)."""
    target = as_of or datetime.now(UTC).date()
    if target in _CBAR_CACHE:
        return _CBAR_CACHE[target]

    url = f"https://www.cbar.az/currencies/{target.strftime('%d.%m.%Y')}.xml"
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            parsed = parse_cbar_xml(resp.text, fallback_date=target)
        await persist_cbar_rates(session, parsed)
    except Exception as exc:
        stored = await _load_stored_cbar_rates(session, target)
        if stored is not None:
            return stored
        raise HTTPException(
            status_code=502,
            detail=f"Could not fetch CBAR daily rates from {url}: {exc}",
        ) from exc

    _CBAR_CACHE[target] = parsed
    _CBAR_CACHE.move_to_end(target)
    while len(_CBAR_CACHE) > _MAX_CBAR_CACHE:
        _CBAR_CACHE.popitem(last=False)
    return parsed


@az_fx_router.post("/fx-rates/sync", response_model=CbarRatesOut)
async def sync_az_cbar_fx_rates(
    as_of: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CbarRatesOut:
    """Explicitly sync and persist CBAR official daily exchange rates into ``cbar_rates``."""
    await PolicyService.require(session, actor, "accounting.setup.write")
    target = as_of or datetime.now(UTC).date()
    _CBAR_CACHE.pop(target, None)
    return await get_az_cbar_fx_rates(as_of=target, _actor=actor, session=session)


def _normalize_bank_amount(raw: str) -> str:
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


def _pick(row: dict[str, str], keys: tuple[str, ...]) -> str:
    for k in keys:
        if row.get(k):
            return row[k].strip()
    return ""


@bank_reconcile_router.post(
    "/bank-statement-preview",
    response_model=list[BankStatementMatchOut],
)
async def preview_bank_statement_matches(
    company_id: UUID | None = None,
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[BankStatementMatchOut]:
    """Parse ABB/Kapital/PASHA Bank CSV statements and suggest matches against open invoices."""
    allowed_companies = await PolicyService.allowed_company_ids(
        session, actor, "invoicing.invoice.read", company_id=company_id
    )
    raw = await read_upload_limited(file, max_bytes=_MAX_BANK_CSV_BYTES, label="Bank statement CSV")
    if not raw:
        raise ValidationError("Bank statement CSV file is empty.")
    try:
        text_data = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("Bank statement CSV must be UTF-8 encoded.") from exc

    first_line = text_data.splitlines()[0] if text_data.splitlines() else ""
    delim = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text_data), delimiter=delim)

    inv_filters = [
        Invoice.doc_type == "invoice",
        Invoice.status.in_(("issued", "partially_paid")),
        Invoice.amount_due > Decimal("0"),
    ]
    if allowed_companies is not None:
        inv_filters.append(Invoice.company_id.in_(allowed_companies))
    open_invoices = list((await session.scalars(select(Invoice).where(*inv_filters))).all())
    can_parties = await PolicyService.can(session, actor, "core.party.read")
    inv_party_ids = {inv.party_id for inv in open_invoices}
    parties = (
        {
            p.id: p
            for p in (await session.scalars(select(Party).where(Party.id.in_(inv_party_ids)))).all()
        }
        if can_parties and inv_party_ids
        else {}
    )

    results: list[BankStatementMatchOut] = []
    for idx, raw_row in enumerate(reader, start=2):
        if idx - 1 > _MAX_BANK_CSV_ROWS:
            raise ValidationError(f"Bank statement exceeds maximum of {_MAX_BANK_CSV_ROWS} rows.")
        row = {
            (k or "").strip().lower().replace(" ", "_"): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None
        }
        amt_raw = _pick(row, ("amount", "credit", "məbləğ", "mebleg", "kredit"))
        if not amt_raw:
            continue
        amt_clean = _normalize_bank_amount(amt_raw)
        try:
            amount = parse_exact_decimal(amt_clean).quantize(MONEY_SCALE)
        except Exception:
            continue
        if amount <= Decimal("0"):
            continue

        tx_date = (
            _pick(row, ("date", "tarix", "payment_date", "value_date"))
            or datetime.now(UTC).date().isoformat()
        )
        ref = _pick(row, ("reference", "description", "təyinat", "teyinat", "details", "memo"))
        cp = _pick(
            row,
            ("counterparty", "partner", "payer", "qarşı_tərəf", "qarsi_teref", "sender"),  # noqa: RUF001
        )
        cur = (_pick(row, ("currency", "valyuta", "ccy")) or "AZN").upper()

        ref_up = ref.upper()
        cp_low = cp.lower()
        best: Invoice | None = None
        confidence = "unmatched"
        reason: str | None = None

        # 1. High-confidence match: invoice number or E-qaimə number inside bank reference
        for inv in open_invoices:
            if inv.currency != cur:
                continue
            if inv.invoice_number and inv.invoice_number.upper() in ref_up:
                best = inv
                confidence = "high"
                reason = f"Reference matches {inv.invoice_number}"
                break
            if inv.eqaime_number and inv.eqaime_number.upper() in ref_up:
                best = inv
                confidence = "high"
                reason = f"Reference matches E-qaimə {inv.eqaime_number}"
                break

        # 2. Medium-confidence match: exact amount due (+ optional counterparty name/VÖEN)
        if best is None:
            exact_amt = [
                inv for inv in open_invoices if inv.currency == cur and inv.amount_due == amount
            ]
            if len(exact_amt) == 1:
                best = exact_amt[0]
                confidence = "medium"
                reason = "Exact open balance match"
            elif len(exact_amt) > 1 and cp_low:
                for inv in exact_amt:
                    party = parties.get(inv.party_id)
                    if party and (
                        party.name.lower() in cp_low
                        or cp_low in party.name.lower()
                        or (party.tax_id and party.tax_id in ref)
                    ):
                        best = inv
                        confidence = "medium"
                        reason = "Exact balance + counterparty match"
                        break

        matched_party = parties.get(best.party_id) if best else None
        results.append(
            BankStatementMatchOut(
                row_number=idx,
                transaction_date=tx_date,
                reference=ref,
                counterparty=cp,
                currency=cur,
                amount=amount,
                matched_invoice_id=best.id if best else None,
                matched_invoice_number=best.invoice_number if best else None,
                matched_party_name=matched_party.name if matched_party else None,
                match_confidence=confidence,
                match_reason=reason,
            )
        )
    return results
