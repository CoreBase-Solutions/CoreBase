"""CSV / Excel (.xlsx) bulk data onboarding imports with dry-run validation."""

from __future__ import annotations

import csv
import io
import itertools
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.connectors.exports import XLSX_MEDIA_TYPE, _write_table, _xlsx_response
from corebase.core import org_service
from corebase.core.db import get_db, set_tenant_context
from corebase.core.errors import ValidationError
from corebase.core.models import Party
from corebase.core.money import parse_exact_decimal
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import read_upload_limited
from corebase.core.router import get_current_actor
from corebase.core.schemas import PartyCreate, StrictOutput
from corebase.modules.inventory import service as inv_service
from corebase.modules.inventory.models import Product, Warehouse
from corebase.modules.inventory.schemas import (
    ProductCreate,
    StockMoveLineInput,
    StockMoveRequest,
)

core_imports_router = APIRouter(prefix="/api/v1/imports", tags=["imports"])
inventory_imports_router = APIRouter(prefix="/api/v1/imports", tags=["imports"])

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 2000


class ImportRowError(StrictOutput):
    row_number: int
    message: str


class ImportResultOut(StrictOutput):
    dry_run: bool
    total_rows: int
    valid_rows: int
    created_count: int
    skipped_count: int
    errors: list[ImportRowError]


def _parse_bool(raw: str | None, *, default: bool = False) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "y", "beli", "bəli", "hə")


def _parse_spreadsheet(filename: str, content: bytes) -> list[dict[str, str]]:
    if len(content) == 0:
        raise ValidationError("Uploaded file is empty.")
    if len(content) > MAX_IMPORT_BYTES:
        raise ValidationError("Import file exceeds 5 MB limit.")

    lower_name = (filename or "").lower()
    rows: list[dict[str, str]] = []
    if lower_name.endswith(".xlsx"):
        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            ws = wb.active
            if ws is None:
                return []
            raw_rows = list(itertools.islice(ws.iter_rows(values_only=True), MAX_IMPORT_ROWS + 2))
            wb.close()
        except Exception as exc:
            raise ValidationError(f"Could not read .xlsx file: {exc}") from exc
        if not raw_rows:
            return []
        headers = [str(h or "").strip().lower().replace(" ", "_") for h in raw_rows[0]]
        for raw_vals in raw_rows[1:]:
            if all(v is None or str(v).strip() == "" for v in raw_vals):
                continue
            item: dict[str, str] = {}
            for idx, key in enumerate(headers):
                if not key:
                    continue
                val = raw_vals[idx] if idx < len(raw_vals) else None
                item[key] = "" if val is None else str(val).strip()
            rows.append(item)
    else:
        try:
            text_data = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValidationError("CSV file must be UTF-8 encoded.") from exc
        first_line = text_data.splitlines()[0] if text_data.splitlines() else ""
        delim = ";" if first_line.count(";") > first_line.count(",") else ","
        reader = csv.DictReader(io.StringIO(text_data), delimiter=delim)
        for raw_row in reader:
            cleaned = {
                (k or "").strip().lower().replace(" ", "_"): (v or "").strip()
                for k, v in raw_row.items()
                if k is not None
            }
            if any(cleaned.values()):
                rows.append(cleaned)

    if len(rows) > MAX_IMPORT_ROWS:
        raise ValidationError(f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows per file.")
    return rows


@core_imports_router.get("/templates/{kind}.xlsx")
async def download_import_template(
    kind: Literal["parties", "products", "opening-stock"],
    _actor: Actor = Depends(get_current_actor),
) -> Response:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    if kind == "parties":
        ws.title = "Parties"
        _write_table(
            ws,
            [
                "name",
                "party_type",
                "code",
                "tax_id",
                "email",
                "phone",
                "legal_address",
                "bank_name",
                "iban",
                "swift",
                "is_customer",
                "is_vendor",
            ],
            [
                [
                    "Absheron Trade MMC",
                    "organization",
                    "CUST-001",
                    "1401234561",
                    "info@absheron.az",
                    "+994501112233",
                    "Nizami kuc. 10, Baki",
                    "Kapital Bank ASC",
                    "AZ21AIIB38010019441234567890",
                    "AIIBAZ2X",
                    "true",
                    "false",
                ]
            ],
        )
    elif kind == "products":
        ws.title = "Products"
        _write_table(
            ws,
            ["sku", "name", "unit"],
            [["SKU-001", "Thermal Receipt Paper 80mm", "ROLL"]],
        )
    else:
        ws.title = "Opening Stock"
        _write_table(
            ws,
            ["warehouse_code", "sku", "quantity"],
            [["MAIN", "SKU-001", "50"]],
        )
    assert XLSX_MEDIA_TYPE
    return _xlsx_response(wb, f"corebase-template-{kind}.xlsx")


@core_imports_router.post("/parties", response_model=ImportResultOut)
async def import_parties(
    dry_run: bool = Query(default=True),
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ImportResultOut:
    await PolicyService.require(session, actor, "core.party.write")
    content = await read_upload_limited(file, max_bytes=MAX_IMPORT_BYTES, label="Import file")
    rows = _parse_spreadsheet(file.filename or "parties.csv", content)

    existing = (await session.scalars(select(Party))).all()
    existing_names = {p.name.strip().lower() for p in existing}
    existing_codes = {p.code.strip().lower() for p in existing if p.code}

    errors: list[ImportRowError] = []
    valid_payloads: list[PartyCreate] = []
    skipped = 0

    for idx, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        if not name:
            errors.append(ImportRowError(row_number=idx, message="Missing required 'name'."))
            continue
        code = row.get("code", "").strip() or None
        if name.lower() in existing_names or (code and code.lower() in existing_codes):
            skipped += 1
            continue
        ptype_raw = (row.get("party_type") or "organization").strip().lower()
        ptype: Literal["organization", "person"] = (
            "person" if ptype_raw == "person" else "organization"
        )
        try:
            payload = PartyCreate(
                party_type=ptype,
                name=name,
                code=code,
                tax_id=row.get("tax_id") or row.get("voen") or None,
                email=row.get("email") or None,
                phone=row.get("phone") or None,
                legal_address=row.get("legal_address") or None,
                bank_name=row.get("bank_name") or None,
                iban=row.get("iban") or None,
                swift=row.get("swift") or None,
                is_customer=_parse_bool(row.get("is_customer"), default=True),
                is_vendor=_parse_bool(row.get("is_vendor"), default=False),
            )
        except Exception as exc:
            errors.append(ImportRowError(row_number=idx, message=str(exc)))
            continue
        existing_names.add(name.lower())
        if code:
            existing_codes.add(code.lower())
        valid_payloads.append(payload)

    created = 0
    if not dry_run and not errors:
        for payload in valid_payloads:
            await set_tenant_context(session, actor.tenant_id)
            await org_service.create_party(session, actor, payload)
            created += 1

    return ImportResultOut(
        dry_run=dry_run,
        total_rows=len(rows),
        valid_rows=len(valid_payloads),
        created_count=created,
        skipped_count=skipped,
        errors=errors,
    )


@inventory_imports_router.post("/products", response_model=ImportResultOut)
async def import_products(
    dry_run: bool = Query(default=True),
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ImportResultOut:
    await PolicyService.require(session, actor, "inventory.product.write")
    content = await read_upload_limited(file, max_bytes=MAX_IMPORT_BYTES, label="Import file")
    rows = _parse_spreadsheet(file.filename or "products.csv", content)

    existing_skus = {
        sku.strip().upper() for sku in (await session.scalars(select(Product.sku))).all()
    }
    errors: list[ImportRowError] = []
    valid_payloads: list[ProductCreate] = []
    skipped = 0

    for idx, row in enumerate(rows, start=2):
        sku = row.get("sku", "").strip().upper()
        name = row.get("name", "").strip()
        if not sku or not name:
            errors.append(
                ImportRowError(row_number=idx, message="Both 'sku' and 'name' are required.")
            )
            continue
        if sku in existing_skus:
            skipped += 1
            continue
        try:
            payload = ProductCreate(
                sku=sku,
                name=name,
                unit=(row.get("unit") or "EA").strip(),
            )
        except Exception as exc:
            errors.append(ImportRowError(row_number=idx, message=str(exc)))
            continue
        existing_skus.add(sku)
        valid_payloads.append(payload)

    created = 0
    if not dry_run and not errors:
        for payload in valid_payloads:
            await set_tenant_context(session, actor.tenant_id)
            await inv_service.create_product(session, actor, payload)
            created += 1

    return ImportResultOut(
        dry_run=dry_run,
        total_rows=len(rows),
        valid_rows=len(valid_payloads),
        created_count=created,
        skipped_count=skipped,
        errors=errors,
    )


@inventory_imports_router.post("/opening-stock", response_model=ImportResultOut)
async def import_opening_stock(
    dry_run: bool = Query(default=True),
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> ImportResultOut:
    await PolicyService.require(session, actor, "inventory.stock.write")
    content = await read_upload_limited(file, max_bytes=MAX_IMPORT_BYTES, label="Import file")
    rows = _parse_spreadsheet(file.filename or "opening-stock.csv", content)

    warehouses = {
        w.code.strip().upper(): w
        for w in (
            await session.scalars(select(Warehouse).where(Warehouse.is_active.is_(True)))
        ).all()
    }
    products = {
        p.sku.strip().upper(): p
        for p in (await session.scalars(select(Product).where(Product.is_active.is_(True)))).all()
    }

    errors: list[ImportRowError] = []
    by_wh: dict[uuid.UUID, list[StockMoveLineInput]] = {}
    valid_count = 0

    for idx, row in enumerate(rows, start=2):
        wh_code = row.get("warehouse_code", "").strip().upper()
        sku = row.get("sku", "").strip().upper()
        qty_raw = row.get("quantity", "").strip()

        wh = warehouses.get(wh_code)
        if wh is None:
            errors.append(
                ImportRowError(row_number=idx, message=f"Active warehouse '{wh_code}' not found.")
            )
            continue
        prod = products.get(sku)
        if prod is None:
            errors.append(
                ImportRowError(row_number=idx, message=f"Active product SKU '{sku}' not found.")
            )
            continue
        try:
            qty = parse_exact_decimal(qty_raw)
            if qty <= Decimal("0"):
                raise ValueError("Quantity must be positive.")
        except Exception as exc:
            errors.append(ImportRowError(row_number=idx, message=f"Invalid quantity: {exc}"))
            continue

        by_wh.setdefault(wh.id, []).append(
            StockMoveLineInput(product_id=prod.id, quantity=format(qty, "f"))
        )
        valid_count += 1

    created = 0
    if not dry_run and not errors:
        batch_id = uuid.uuid4().hex[:12]
        chunk_size = 200
        for wh_id, lines in by_wh.items():
            for chunk_idx in range(0, len(lines), chunk_size):
                chunk = lines[chunk_idx : chunk_idx + chunk_size]
                await set_tenant_context(session, actor.tenant_id)
                req = StockMoveRequest(
                    warehouse_id=wh_id,
                    source_ref=f"opening-import:{batch_id}",
                    notes="Opening stock bulk import",
                    idempotency_key=f"opening:{batch_id}:{wh_id}:{chunk_idx // chunk_size}",
                    lines=chunk,
                )
                await inv_service.receive_stock(session, actor, req)
                created += len(chunk)

    return ImportResultOut(
        dry_run=dry_run,
        total_rows=len(rows),
        valid_rows=valid_count,
        created_count=created,
        skipped_count=0,
        errors=errors,
    )
