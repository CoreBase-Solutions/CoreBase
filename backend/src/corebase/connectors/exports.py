"""Styled Excel (.xlsx) report exports for invoices, aging, stock, and accounting."""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.connectors.accounting_drafts import (
    company_simplified_tax_summary,
    company_vat_summary,
)
from corebase.core.db import get_db
from corebase.core.models import Party
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.modules.accounting import service as acct_service
from corebase.modules.inventory import service as inventory_service
from corebase.modules.inventory.schemas import StockBalanceOut
from corebase.modules.invoicing import service as inv_service
from corebase.modules.invoicing.models import Invoice, InvoiceLine, Payment

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_EXPORT_ROWS = 10_000
_EXPORT_PAGE_SIZE = 100
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_HEADER_FILL = PatternFill(start_color="182433", end_color="182433", fill_type="solid")
_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_BOLD_FONT = Font(name="Calibri", size=11, bold=True)
_SECTION_FILL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
_MONEY_FMT = "#,##0.00"

invoicing_exports_router = APIRouter(prefix="/api/v1/exports", tags=["exports"])
inventory_exports_router = APIRouter(prefix="/api/v1/exports", tags=["exports"])
accounting_exports_router = APIRouter(prefix="/api/v1/exports", tags=["exports"])


def _sanitize_excel_text(text: str) -> str:
    """Neutralize spreadsheet formula injection payloads in untrusted text cells."""
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def _cell_val(value: object) -> str | int | Decimal | date | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, date)):
        return value
    if isinstance(value, str):
        return _sanitize_excel_text(value)
    return _sanitize_excel_text(str(value))


def _write_table(
    ws: Worksheet,
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
    *,
    numeric_cols: set[int] | None = None,
    bold_last_row: bool = False,
) -> None:
    ws.append(list(headers))
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(
            horizontal="right" if numeric_cols and col_idx in numeric_cols else "left",
            vertical="center",
        )
    ws.freeze_panes = "A2"

    for r_offset, row in enumerate(rows, start=2):
        ws.append([_cell_val(v) for v in row])
        is_last = bold_last_row and r_offset == len(rows) + 1
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_offset, column=col_idx)
            if is_last:
                cell.font = _BOLD_FONT
                cell.fill = _SECTION_FILL
            if numeric_cols and col_idx in numeric_cols:
                cell.number_format = _MONEY_FMT
                cell.alignment = Alignment(horizontal="right")

    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for r_idx in range(2, len(rows) + 2):
            val = ws.cell(row=r_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 44)


def _xlsx_response(wb: Workbook, filename: str) -> Response:
    buf = io.BytesIO()
    wb.save(buf)
    return Response(
        content=buf.getvalue(),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _load_parties_if_permitted(
    session: AsyncSession, actor: Actor, party_ids: set[UUID]
) -> dict[UUID, Party]:
    if not party_ids or not await PolicyService.can(session, actor, "core.party.read"):
        return {}
    rows = (await session.scalars(select(Party).where(Party.id.in_(party_ids)))).all()
    return {p.id: p for p in rows}


@invoicing_exports_router.get("/invoices.xlsx")
async def export_invoices_xlsx(
    company_id: UUID | None = None,
    status: str | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    all_rows: list[tuple[Invoice, list[InvoiceLine], list[Payment]]] = []
    offset = 0
    while len(all_rows) < MAX_EXPORT_ROWS:
        batch, total = await inv_service.list_invoices(
            session,
            actor,
            company_id=company_id,
            status=status,
            limit=_EXPORT_PAGE_SIZE,
            offset=offset,
        )
        if not batch:
            break
        all_rows.extend(batch)
        offset += len(batch)
        if offset >= total:
            break
    all_rows = all_rows[:MAX_EXPORT_ROWS]
    parties = await _load_parties_if_permitted(
        session, actor, {inv.party_id for inv, _, _ in all_rows}
    )

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Invoices"
    table_rows: list[list[object]] = []
    for inv, _, _ in all_rows:
        party = parties.get(inv.party_id)
        table_rows.append(
            [
                inv.invoice_number or "Draft",
                inv.doc_type,
                party.name if party else str(inv.party_id),
                party.tax_id if party else "",
                inv.status,
                inv.issue_date.isoformat() if inv.issue_date else "",
                inv.due_date.isoformat() if inv.due_date else "",
                inv.currency,
                inv.subtotal,
                inv.tax_total,
                inv.grand_total,
                inv.amount_paid,
                inv.amount_due,
            ]
        )
    _write_table(
        ws,
        [
            "Invoice #",
            "Type",
            "Customer",
            "VOEN",
            "Status",
            "Issue Date",
            "Due Date",
            "Currency",
            "Subtotal",
            "Tax",
            "Grand Total",
            "Paid",
            "Amount Due",
        ],
        table_rows,
        numeric_cols={9, 10, 11, 12, 13},
    )
    return _xlsx_response(wb, "corebase-invoices.xlsx")


@invoicing_exports_router.get("/aging.xlsx")
async def export_aging_xlsx(
    company_id: UUID | None = None,
    as_of: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    aging_rows = await inv_service.receivables_aging(
        session, actor, company_id=company_id, as_of=as_of
    )
    parties = await _load_parties_if_permitted(session, actor, {r.party_id for r in aging_rows})

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Receivables Aging"
    table_rows: list[list[object]] = []
    for r in aging_rows:
        party = parties.get(r.party_id)
        table_rows.append(
            [
                party.name if party else str(r.party_id),
                party.tax_id if party else "",
                r.currency,
                r.current_due,
                r.days_1_30,
                r.days_31_60,
                r.days_61_plus,
                r.total_due,
            ]
        )
    _write_table(
        ws,
        ["Customer", "VOEN", "Currency", "Current", "1-30 Days", "31-60 Days", "61+ Days", "Total"],
        table_rows,
        numeric_cols={4, 5, 6, 7, 8},
    )
    today_iso = (as_of or datetime.now(UTC).date()).isoformat()
    return _xlsx_response(wb, f"corebase-aging-{today_iso}.xlsx")


@inventory_exports_router.get("/stock.xlsx")
async def export_stock_xlsx(
    company_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    all_balances: list[StockBalanceOut] = []
    offset = 0
    while len(all_balances) < MAX_EXPORT_ROWS:
        batch, total = await inventory_service.list_balances(
            session,
            actor,
            company_id=company_id,
            warehouse_id=warehouse_id,
            limit=_EXPORT_PAGE_SIZE,
            offset=offset,
        )
        if not batch:
            break
        all_balances.extend(batch)
        offset += len(batch)
        if offset >= total:
            break
    all_balances = all_balances[:MAX_EXPORT_ROWS]
    warehouses = {
        w.id: f"{w.code} - {w.name}"
        for w in await inventory_service.list_warehouses(session, actor, company_id=company_id)
    }

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Stock Balances"
    table_rows: list[list[object]] = [
        [
            b.sku,
            b.product_name,
            warehouses.get(b.warehouse_id, str(b.warehouse_id)),
            b.unit,
            b.quantity_on_hand,
            b.min_quantity,
            "LOW" if b.below_reorder else "OK",
        ]
        for b in all_balances
    ]
    _write_table(
        ws,
        ["SKU", "Product", "Warehouse", "Unit", "On Hand", "Min Stock", "Status"],
        table_rows,
        numeric_cols={5, 6},
    )
    return _xlsx_response(wb, "corebase-stock.xlsx")


@accounting_exports_router.get("/trial-balance.xlsx")
async def export_trial_balance_xlsx(
    company_id: UUID,
    as_of: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    tb = await acct_service.trial_balance(session, actor, company_id=company_id, as_of=as_of)

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Trial Balance"
    table_rows: list[list[object]] = [
        [r.code, r.name, r.account_type, r.total_debit, r.total_credit, r.net_balance]
        for r in tb.rows
    ]
    table_rows.append(
        ["TOTAL", "", "", tb.total_debit, tb.total_credit, tb.total_debit - tb.total_credit]
    )
    _write_table(
        ws,
        ["Code", "Account", "Type", "Debit", "Credit", "Net Balance"],
        table_rows,
        numeric_cols={4, 5, 6},
        bold_last_row=True,
    )
    return _xlsx_response(wb, f"corebase-trial-balance-{tb.as_of.isoformat()}.xlsx")


@accounting_exports_router.get("/financial-statements.xlsx")
async def export_financial_statements_xlsx(
    company_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    fs = await acct_service.financial_statements(
        session, actor, company_id=company_id, date_from=date_from, date_to=date_to
    )
    pnl = fs.income_statement
    bs = fs.balance_sheet

    wb = Workbook()
    ws_pnl = wb.active
    assert ws_pnl is not None
    ws_pnl.title = "Profit & Loss"
    pnl_rows: list[list[object]] = []
    for ln in pnl.revenues:
        pnl_rows.append(["Revenue", ln.code, ln.name, ln.balance])
    pnl_rows.append(["Subtotal", "", "Total Revenue", pnl.total_revenue])
    for ln in pnl.expenses:
        pnl_rows.append(["Expense", ln.code, ln.name, ln.balance])
    pnl_rows.append(["Subtotal", "", "Total Expense", pnl.total_expense])
    pnl_rows.append(["NET INCOME", "", f"Net Income ({fs.currency})", pnl.net_income])
    _write_table(
        ws_pnl,
        ["Section", "Code", "Account", f"Amount ({fs.currency})"],
        pnl_rows,
        numeric_cols={4},
        bold_last_row=True,
    )

    ws_bs = wb.create_sheet("Balance Sheet")
    bs_rows: list[list[object]] = []
    for ln in bs.assets:
        bs_rows.append(["Asset", ln.code, ln.name, ln.balance])
    bs_rows.append(["TOTAL ASSETS", "", "Total Assets", bs.total_assets])
    for ln in bs.liabilities:
        bs_rows.append(["Liability", ln.code, ln.name, ln.balance])
    bs_rows.append(["Subtotal", "", "Total Liabilities", bs.total_liabilities])
    for ln in bs.equity:
        bs_rows.append(["Equity", ln.code, ln.name, ln.balance])
    bs_rows.append(["Equity", "", "Current Earnings", bs.current_earnings])
    bs_rows.append(
        [
            "TOTAL L+E",
            "",
            f"Total Liabilities & Equity ({fs.currency})",
            bs.total_liabilities_and_equity,
        ]
    )
    _write_table(
        ws_bs,
        ["Section", "Code", "Account", f"Balance ({fs.currency})"],
        bs_rows,
        numeric_cols={4},
        bold_last_row=True,
    )
    return _xlsx_response(
        wb,
        f"corebase-financial-statements-{pnl.date_from.isoformat()}-to-{pnl.date_to.isoformat()}.xlsx",
    )


@accounting_exports_router.get("/az-tax.xlsx")
async def export_az_tax_xlsx(
    company_id: UUID,
    start_date: date,
    end_date: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    vat_rows = await company_vat_summary(
        company_id=company_id,
        start_date=start_date,
        end_date=end_date,
        actor=actor,
        session=session,
    )
    simp_rows = await company_simplified_tax_summary(
        company_id=company_id,
        start_date=start_date,
        end_date=end_date,
        actor=actor,
        session=session,
    )

    wb = Workbook()
    ws_vat = wb.active
    assert ws_vat is not None
    ws_vat.title = "EDV (VAT 18%)"
    _write_table(
        ws_vat,
        [
            "Currency",
            "Sales Base",
            "Output EDV",
            "Purchase Base",
            "Input EDV",
            "Net EDV Payable",
        ],
        [
            [
                r.currency,
                r.sales_taxable_base,
                r.output_vat,
                r.purchase_taxable_base,
                r.input_vat,
                r.net_vat_payable,
            ]
            for r in vat_rows
        ],
        numeric_cols={2, 3, 4, 5, 6},
    )

    ws_simp = wb.create_sheet("Simplified Tax (2%)")
    _write_table(
        ws_simp,
        ["Currency", "Invoice Count", "Gross Turnover", "Rate (%)", "Simplified Tax Payable"],
        [
            [
                r.currency,
                r.invoice_count,
                r.gross_turnover,
                r.tax_rate_percent,
                r.simplified_tax_payable,
            ]
            for r in simp_rows
        ],
        numeric_cols={3, 4, 5},
    )
    return _xlsx_response(
        wb, f"corebase-az-tax-{start_date.isoformat()}-to-{end_date.isoformat()}.xlsx"
    )
