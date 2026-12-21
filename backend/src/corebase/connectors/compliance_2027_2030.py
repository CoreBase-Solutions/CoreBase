"""Faza 5-6 Hub: AYNA E-ENQ, SAF-T XML, DataMatrix, ESG, 1C Migrator & CFO Copilot."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import Field, field_serializer, field_validator
from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.audit import AuditService
from corebase.core.db import Base, get_db
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.models import Company, Party
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput
from corebase.localization.az.tax_2026 import evaluate_vat_threshold
from corebase.localization.az.waybill_enq import (
    SaftAccount,
    SaftEntry,
    SaftEntryLine,
    SaftInvoice,
    build_eenq_xml,
    build_saft_xml,
)
from corebase.modules.accounting.models import Account, JournalEntry, JournalLine
from corebase.modules.banking.models import BankAccount
from corebase.modules.cash.models import CashRegister
from corebase.modules.hr.models import HrEmployee
from corebase.modules.inventory.models import Product
from corebase.modules.inventory.wms_router import InventoryLot
from corebase.modules.invoicing.models import Invoice
from corebase.modules.purchase.models import PurchaseBill

compliance_router = APIRouter(prefix="/api/v1/compliance", tags=["compliance"])

# Default GHG Protocol emission factors (kg CO2e per unit)
ESG_DEFAULT_FACTORS: dict[str, tuple[str, Decimal]] = {
    "fuel_diesel": ("L", Decimal("2.68")),
    "fuel_petrol": ("L", Decimal("2.31")),
    "natural_gas": ("m3", Decimal("2.02")),
    "electricity_grid": ("kWh", Decimal("0.42")),
}


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class TransportWaybill(Base):
    __tablename__ = "transport_waybills"
    __table_args__ = (
        UniqueConstraint("tenant_id", "company_id", "waybill_number", name="uq_waybill_num"),
        CheckConstraint(
            "status IN ('draft', 'issued', 'delivered', 'cancelled')", name="ck_waybill_status"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_waybill_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    waybill_number: Mapped[str] = mapped_column(String(48), nullable=False)
    dispatch_date: Mapped[date] = mapped_column(Date, nullable=False)
    driver_name: Mapped[str] = mapped_column(String(200), nullable=False)
    driver_license: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vehicle_plate: Mapped[str] = mapped_column(String(32), nullable=False)
    origin_address: Mapped[str] = mapped_column(String(300), nullable=False)
    destination_address: Mapped[str] = mapped_column(String(300), nullable=False)
    cargo_description: Mapped[str] = mapped_column(String(300), nullable=False)
    cargo_weight_kg: Mapped[Decimal] = mapped_column(
        Numeric(20, 4), nullable=False, default=Decimal("0")
    )
    linked_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="issued")
    xml_exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TrackTraceCode(Base):
    __tablename__ = "track_trace_codes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "datamatrix_code", name="uq_tt_datamatrix"),
        CheckConstraint(
            "status IN ('in_stock', 'sold', 'exported', 'written_off')", name="ck_tt_status"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_tt_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    datamatrix_code: Mapped[str] = mapped_column(String(160), nullable=False)
    gtin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    serial: Mapped[str | None] = mapped_column(String(64), nullable=True)
    batch_lot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_stock")
    linked_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EsgEmission(Base):
    __tablename__ = "esg_emissions"
    __table_args__ = (
        CheckConstraint("scope IN ('scope_1', 'scope_2')", name="ck_esg_scope"),
        CheckConstraint("period_month >= 1 AND period_month <= 12", name="ck_esg_month"),
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_esg_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="scope_1")
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    activity_amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    activity_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="kWh")
    emission_factor_kg_co2e: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    co2e_kg: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WaybillCreateIn(StrictInput):
    company_id: UUID
    dispatch_date: date
    driver_name: str = Field(min_length=1, max_length=200)
    driver_license: str | None = Field(default=None, max_length=64)
    vehicle_plate: str = Field(min_length=2, max_length=32)
    origin_address: str = Field(min_length=1, max_length=300)
    destination_address: str = Field(min_length=1, max_length=300)
    cargo_description: str = Field(min_length=1, max_length=300)
    cargo_weight_kg: str = "0"
    linked_invoice_id: UUID | None = None

    @field_validator("cargo_weight_kg")
    @classmethod
    def _v_wt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Cargo weight cannot be negative.")
        return format(dec, "f")


class WaybillOut(StrictOutput):
    id: UUID
    company_id: UUID
    waybill_number: str
    dispatch_date: date
    driver_name: str
    driver_license: str | None
    vehicle_plate: str
    origin_address: str
    destination_address: str
    cargo_description: str
    cargo_weight_kg: Decimal
    linked_invoice_id: UUID | None
    status: str
    xml_exported_at: datetime | None
    created_at: datetime

    @field_serializer("cargo_weight_kg")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class TrackTraceCreateIn(StrictInput):
    company_id: UUID
    product_id: UUID | None = None
    datamatrix_code: str = Field(min_length=4, max_length=160)
    gtin: str | None = Field(default=None, max_length=32)
    serial: str | None = Field(default=None, max_length=64)
    batch_lot: str | None = Field(default=None, max_length=64)


class TrackTraceStatusIn(StrictInput):
    status: Literal["in_stock", "sold", "exported", "written_off"]
    linked_invoice_id: UUID | None = None


class TrackTraceOut(StrictOutput):
    id: UUID
    company_id: UUID
    product_id: UUID | None
    datamatrix_code: str
    gtin: str | None
    serial: str | None
    batch_lot: str | None
    status: str
    linked_invoice_id: UUID | None
    created_at: datetime


class EsgCreateIn(StrictInput):
    company_id: UUID
    period_year: int = Field(ge=2024, le=2040)
    period_month: int = Field(ge=1, le=12)
    scope: Literal["scope_1", "scope_2"] = "scope_1"
    category: Literal["fuel_diesel", "fuel_petrol", "natural_gas", "electricity_grid"]
    activity_amount: str
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("activity_amount")
    @classmethod
    def _v_amt(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Activity amount must be positive.")
        return format(dec, "f")


class EsgOut(StrictOutput):
    id: UUID
    company_id: UUID
    period_year: int
    period_month: int
    scope: str
    category: str
    activity_amount: Decimal
    activity_unit: str
    emission_factor_kg_co2e: Decimal
    co2e_kg: Decimal
    notes: str | None
    created_at: datetime

    @field_serializer("activity_amount", "emission_factor_kg_co2e", "co2e_kg")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class EsgSummaryOut(StrictOutput):
    company_id: UUID
    year: int
    scope_1_kg_co2e: Decimal
    scope_2_kg_co2e: Decimal
    total_tonnes_co2e: Decimal
    record_count: int

    @field_serializer("scope_1_kg_co2e", "scope_2_kg_co2e", "total_tonnes_co2e")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class OneCAccountIn(StrictInput):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    account_type: Literal["asset", "liability", "equity", "revenue", "expense"]


class OneCPartyIn(StrictInput):
    name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=64)
    is_customer: bool = True
    is_vendor: bool = False


class OneCProductIn(StrictInput):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="EA", max_length=24)


class OneCMigrationIn(StrictInput):
    company_id: UUID
    accounts: list[OneCAccountIn] = Field(default_factory=list, max_length=500)
    parties: list[OneCPartyIn] = Field(default_factory=list, max_length=500)
    products: list[OneCProductIn] = Field(default_factory=list, max_length=500)


class OneCMigrationOut(StrictOutput):
    accounts_imported: int
    accounts_skipped: int
    parties_imported: int
    parties_skipped: int
    products_imported: int
    products_skipped: int


class ForecastBucketOut(StrictOutput):
    horizon_days: int
    expected_inflow: Decimal
    expected_outflow: Decimal
    net_cash_flow: Decimal
    projected_closing_balance: Decimal

    @field_serializer(
        "expected_inflow", "expected_outflow", "net_cash_flow", "projected_closing_balance"
    )
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class RiskAlertOut(StrictOutput):
    code: str
    severity: Literal["info", "warning", "critical"]
    title: str
    detail: str


class CfoCopilotOut(StrictOutput):
    company_id: UUID
    as_of: date
    currency: str
    current_cash_and_bank: Decimal
    open_ar_total: Decimal
    open_ap_total: Decimal
    active_employees: int
    forecast: list[ForecastBucketOut]
    alerts: list[RiskAlertOut]

    @field_serializer("current_cash_and_bank", "open_ar_total", "open_ap_total")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


# --- AYNA E-ENQ Waybills ---


@compliance_router.get("/waybills", response_model=list[WaybillOut])
async def waybills_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[WaybillOut]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(TransportWaybill.company_id.in_(allowed))
    rows = list(
        (
            await session.scalars(
                select(TransportWaybill)
                .where(*filters)
                .order_by(TransportWaybill.dispatch_date.desc())
            )
        ).all()
    )
    return [WaybillOut.model_validate(r) for r in rows]


@compliance_router.post("/waybills", response_model=WaybillOut, status_code=status.HTTP_201_CREATED)
async def waybills_create(
    body: WaybillCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> WaybillOut:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=body.company_id
    )
    if await session.get(Company, body.company_id) is None:
        raise NotFoundError("Company not found.")
    num = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=body.company_id, doc_type="ENQ"
    )
    wb = TransportWaybill(
        tenant_id=actor.tenant_id,
        company_id=body.company_id,
        waybill_number=num,
        dispatch_date=body.dispatch_date,
        driver_name=body.driver_name,
        driver_license=body.driver_license,
        vehicle_plate=body.vehicle_plate.upper(),
        origin_address=body.origin_address,
        destination_address=body.destination_address,
        cargo_description=body.cargo_description,
        cargo_weight_kg=parse_exact_decimal(body.cargo_weight_kg).quantize(Decimal("0.0001")),
        linked_invoice_id=body.linked_invoice_id,
        status="issued",
        created_by=actor.user_id,
    )
    session.add(wb)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="compliance.waybill.created",
        resource_type="transport_waybill",
        resource_id=wb.id,
        payload={"waybill_number": num, "plate": wb.vehicle_plate},
    )
    await session.commit()
    return WaybillOut.model_validate(wb)


@compliance_router.get("/waybills/{waybill_id}/eenq.xml")
async def waybill_export_xml(
    waybill_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    wb = await session.scalar(
        select(TransportWaybill).where(TransportWaybill.id == waybill_id).with_for_update()
    )
    if wb is None:
        raise NotFoundError("Waybill not found.")
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=wb.company_id)
    company = await session.get(Company, wb.company_id)
    xml_bytes = build_eenq_xml(
        waybill_number=wb.waybill_number,
        dispatch_date=wb.dispatch_date,
        shipper_voen=(company.tax_id or "") if company else "",
        shipper_name=(company.name or "") if company else "",
        driver_name=wb.driver_name,
        driver_license=wb.driver_license,
        vehicle_plate=wb.vehicle_plate,
        origin_address=wb.origin_address,
        destination_address=wb.destination_address,
        cargo_description=wb.cargo_description,
        cargo_weight_kg=wb.cargo_weight_kg,
    )
    wb.xml_exported_at = datetime.now(UTC)
    await session.commit()
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="eenq-{wb.waybill_number}.xml"'},
    )


# --- SAF-T 2.0 E-Audit XML ---


@compliance_router.get("/saft.xml")
async def export_saft_xml(
    company_id: UUID,
    date_from: date,
    date_to: date,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Export OECD SAF-T 2.0 XML audit file for DVX remote tax audits."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    accts = list(
        (
            await session.scalars(
                select(Account).where(Account.company_id == company_id).order_by(Account.code.asc())
            )
        ).all()
    )
    acct_code_by_id = {a.id: a.code for a in accts}

    entries = list(
        (
            await session.scalars(
                select(JournalEntry)
                .where(
                    JournalEntry.company_id == company_id,
                    JournalEntry.status == "posted",
                    JournalEntry.entry_date >= date_from,
                    JournalEntry.entry_date <= date_to,
                )
                .order_by(JournalEntry.entry_date.asc())
            )
        ).all()
    )
    e_ids = [e.id for e in entries]
    jlines = (
        list(
            (
                await session.scalars(
                    select(JournalLine)
                    .where(JournalLine.entry_id.in_(e_ids))
                    .order_by(JournalLine.line_no.asc())
                )
            ).all()
        )
        if e_ids
        else []
    )
    lines_by_e: dict[UUID, list[SaftEntryLine]] = {eid: [] for eid in e_ids}
    for jl in jlines:
        lines_by_e[jl.entry_id].append(
            SaftEntryLine(
                account_code=acct_code_by_id.get(jl.account_id, ""),
                description=jl.description or "",
                debit=jl.base_debit,
                credit=jl.base_credit,
            )
        )

    invs = list(
        (
            await session.scalars(
                select(Invoice)
                .where(
                    Invoice.company_id == company_id,
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= date_from,
                    Invoice.issue_date <= date_to,
                )
                .order_by(Invoice.issue_date.asc())
            )
        ).all()
    )

    xml_bytes = build_saft_xml(
        company_name=company.name,
        company_voen=company.tax_id or "",
        currency=company.currency,
        date_from=date_from,
        date_to=date_to,
        accounts=[SaftAccount(a.code, a.name, a.account_type) for a in accts],
        entries=[
            SaftEntry(
                entry_number=e.entry_number or str(e.id),
                entry_date=e.entry_date,
                memo=e.memo or "",
                lines=lines_by_e[e.id],
            )
            for e in entries
        ],
        invoices=[
            SaftInvoice(
                invoice_number=i.invoice_number or str(i.id),
                issue_date=i.issue_date or date_from,
                currency=i.currency,
                subtotal=i.subtotal,
                tax_total=i.tax_total,
                grand_total=i.grand_total,
            )
            for i in invs
        ],
    )
    fname = f"saft-{company.code}-{date_from.isoformat()}-{date_to.isoformat()}.xml"
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# --- DataMatrix Track & Trace ---


@compliance_router.get("/track-trace", response_model=list[TrackTraceOut])
async def track_trace_list(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[TrackTraceOut]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(TrackTraceCode.company_id.in_(allowed))
    rows = list(
        (
            await session.scalars(
                select(TrackTraceCode)
                .where(*filters)
                .order_by(TrackTraceCode.created_at.desc())
                .limit(100)
            )
        ).all()
    )
    return [TrackTraceOut.model_validate(r) for r in rows]


@compliance_router.post(
    "/track-trace", response_model=TrackTraceOut, status_code=status.HTTP_201_CREATED
)
async def track_trace_register(
    body: TrackTraceCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> TrackTraceOut:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=body.company_id
    )
    code = TrackTraceCode(
        tenant_id=actor.tenant_id,
        company_id=body.company_id,
        product_id=body.product_id,
        datamatrix_code=body.datamatrix_code.strip(),
        gtin=body.gtin,
        serial=body.serial,
        batch_lot=body.batch_lot,
        status="in_stock",
    )
    session.add(code)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("DataMatrix code is already registered.") from exc
    await session.commit()
    return TrackTraceOut.model_validate(code)


@compliance_router.patch("/track-trace/{code_id}/status", response_model=TrackTraceOut)
async def track_trace_update_status(
    code_id: UUID,
    body: TrackTraceStatusIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> TrackTraceOut:
    code = await session.get(TrackTraceCode, code_id)
    if code is None:
        raise NotFoundError("DataMatrix code not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=code.company_id
    )
    code.status = body.status
    if body.linked_invoice_id is not None:
        code.linked_invoice_id = body.linked_invoice_id
    await session.commit()
    return TrackTraceOut.model_validate(code)


# --- ESG Scope 1 & 2 Carbon Ledger ---


@compliance_router.get("/esg-emissions", response_model=list[EsgOut])
async def esg_list(
    company_id: UUID | None = None,
    year: int | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[EsgOut]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(EsgEmission.company_id.in_(allowed))
    if year is not None:
        filters.append(EsgEmission.period_year == year)
    rows = list(
        (
            await session.scalars(
                select(EsgEmission)
                .where(*filters)
                .order_by(EsgEmission.period_year.desc(), EsgEmission.period_month.desc())
            )
        ).all()
    )
    return [EsgOut.model_validate(r) for r in rows]


@compliance_router.post(
    "/esg-emissions", response_model=EsgOut, status_code=status.HTTP_201_CREATED
)
async def esg_record(
    body: EsgCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> EsgOut:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=body.company_id
    )
    unit, factor = ESG_DEFAULT_FACTORS[body.category]
    act = parse_exact_decimal(body.activity_amount).quantize(MONEY_SCALE)
    co2e = (act * factor).quantize(MONEY_SCALE)
    row = EsgEmission(
        tenant_id=actor.tenant_id,
        company_id=body.company_id,
        period_year=body.period_year,
        period_month=body.period_month,
        scope=body.scope,
        category=body.category,
        activity_amount=act,
        activity_unit=unit,
        emission_factor_kg_co2e=factor.quantize(MONEY_SCALE),
        co2e_kg=co2e,
        notes=body.notes,
        created_by=actor.user_id,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return EsgOut.model_validate(row)


@compliance_router.get("/esg-summary", response_model=EsgSummaryOut)
async def esg_summary(
    company_id: UUID,
    year: int,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> EsgSummaryOut:
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    rows = list(
        (
            await session.scalars(
                select(EsgEmission).where(
                    EsgEmission.company_id == company_id, EsgEmission.period_year == year
                )
            )
        ).all()
    )
    s1 = sum((r.co2e_kg for r in rows if r.scope == "scope_1"), Decimal("0")).quantize(MONEY_SCALE)
    s2 = sum((r.co2e_kg for r in rows if r.scope == "scope_2"), Decimal("0")).quantize(MONEY_SCALE)
    tonnes = ((s1 + s2) / Decimal("1000")).quantize(MONEY_SCALE)
    return EsgSummaryOut(
        company_id=company_id,
        year=year,
        scope_1_kg_co2e=s1,
        scope_2_kg_co2e=s2,
        total_tonnes_co2e=tonnes,
        record_count=len(rows),
    )


# --- 1C Bulk JSON Migration Importer ---


@compliance_router.post("/migrate-1c", response_model=OneCMigrationOut)
async def migrate_from_1c_json(
    body: OneCMigrationIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> OneCMigrationOut:
    """Idempotently bulk-import Accounts, Counterparties & Products from a 1C JSON export."""
    await PolicyService.require(
        session, actor, "accounting.setup.write", company_id=body.company_id
    )
    company = await session.get(Company, body.company_id)
    if company is None:
        raise NotFoundError("Company not found.")

    ex_accts = set(
        (
            await session.scalars(select(Account.code).where(Account.company_id == body.company_id))
        ).all()
    )
    a_imp = a_skip = 0
    for a in body.accounts:
        code = a.code.strip()
        if code in ex_accts:
            a_skip += 1
            continue
        session.add(
            Account(
                tenant_id=actor.tenant_id,
                company_id=body.company_id,
                code=code,
                name=a.name,
                account_type=a.account_type,
                currency=company.currency,
            )
        )
        ex_accts.add(code)
        a_imp += 1

    ex_parties = {
        (p.name.lower(), (p.tax_id or "").strip())
        for p in (await session.scalars(select(Party))).all()
    }
    p_imp = p_skip = 0
    for p in body.parties:
        key = (p.name.lower(), (p.tax_id or "").strip())
        if key in ex_parties:
            p_skip += 1
            continue
        session.add(
            Party(
                tenant_id=actor.tenant_id,
                party_type="organization",
                name=p.name,
                tax_id=p.tax_id,
                is_customer=p.is_customer,
                is_vendor=p.is_vendor,
            )
        )
        ex_parties.add(key)
        p_imp += 1

    ex_skus = set((await session.scalars(select(Product.sku))).all())
    pr_imp = pr_skip = 0
    for pr in body.products:
        sku = pr.sku.strip().upper()
        if sku in ex_skus:
            pr_skip += 1
            continue
        session.add(
            Product(
                tenant_id=actor.tenant_id,
                sku=sku,
                name=pr.name,
                unit=pr.unit,
            )
        )
        ex_skus.add(sku)
        pr_imp += 1

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="compliance.migrate_1c.completed",
        resource_type="company",
        resource_id=body.company_id,
        payload={"accounts": a_imp, "parties": p_imp, "products": pr_imp},
    )
    await session.commit()
    return OneCMigrationOut(
        accounts_imported=a_imp,
        accounts_skipped=a_skip,
        parties_imported=p_imp,
        parties_skipped=p_skip,
        products_imported=pr_imp,
        products_skipped=pr_skip,
    )


# --- CFO Copilot: 30/60/90-Day Cashflow Forecast & Proactive Risk Engine ---


@compliance_router.get("/cfo-copilot", response_model=CfoCopilotOut)
async def cfo_copilot_intelligence(
    company_id: UUID,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> CfoCopilotOut:
    """Compute 30/60/90-day cashflow forecast and proactive tax/compliance/risk alerts."""
    await PolicyService.require(session, actor, "accounting.entry.read", company_id=company_id)
    company = await session.get(Company, company_id)
    if company is None:
        raise NotFoundError("Company not found.")
    today = datetime.now(UTC).date()

    cash_sum = sum(
        (
            r.balance
            for r in (
                await session.scalars(
                    select(CashRegister).where(CashRegister.company_id == company_id)
                )
            ).all()
        ),
        Decimal("0"),
    )
    bank_sum = sum(
        (
            b.current_balance
            for b in (
                await session.scalars(
                    select(BankAccount).where(BankAccount.company_id == company_id)
                )
            ).all()
        ),
        Decimal("0"),
    )
    current_liq = quantize_currency(cash_sum + bank_sum, company.currency)

    open_invs = list(
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.doc_type == "invoice",
                    Invoice.status.in_(("issued", "partially_paid")),
                    Invoice.amount_due > 0,
                )
            )
        ).all()
    )
    open_bills = list(
        (
            await session.scalars(
                select(PurchaseBill).where(
                    PurchaseBill.company_id == company_id,
                    PurchaseBill.status.in_(("posted", "partially_paid")),
                    PurchaseBill.amount_due > 0,
                )
            )
        ).all()
    )

    open_ar = quantize_currency(
        sum((i.amount_due for i in open_invs), Decimal("0")), company.currency
    )
    open_ap = quantize_currency(
        sum((b.amount_due for b in open_bills), Decimal("0")), company.currency
    )

    forecast: list[ForecastBucketOut] = []
    for horizon in (30, 60, 90):
        cutoff = today + timedelta(days=horizon)
        inflow = quantize_currency(
            sum((i.amount_due for i in open_invs if (i.due_date or today) <= cutoff), Decimal("0")),
            company.currency,
        )
        outflow = quantize_currency(
            sum(
                (b.amount_due for b in open_bills if (b.due_date or today) <= cutoff), Decimal("0")
            ),
            company.currency,
        )
        net = quantize_currency(inflow - outflow, company.currency)
        forecast.append(
            ForecastBucketOut(
                horizon_days=horizon,
                expected_inflow=inflow,
                expected_outflow=outflow,
                net_cash_flow=net,
                projected_closing_balance=quantize_currency(current_liq + net, company.currency),
            )
        )

    alerts: list[RiskAlertOut] = []
    overdue_ar = [i for i in open_invs if i.due_date is not None and i.due_date < today]
    if overdue_ar:
        ov_sum = quantize_currency(
            sum((i.amount_due for i in overdue_ar), Decimal("0")), company.currency
        )
        alerts.append(
            RiskAlertOut(
                code="OVERDUE_AR",
                severity="warning",
                title=f"{len(overdue_ar)} overdue customer invoice(s)",
                detail=f"Total overdue receivables: {ov_sum:.2f} {company.currency}.",
            )
        )

    overdue_ap = [b for b in open_bills if b.due_date is not None and b.due_date < today]
    if overdue_ap:
        ap_sum = quantize_currency(
            sum((b.amount_due for b in overdue_ap), Decimal("0")), company.currency
        )
        alerts.append(
            RiskAlertOut(
                code="OVERDUE_AP",
                severity="critical",
                title=f"{len(overdue_ap)} overdue vendor bill(s)",
                detail=f"Total overdue payables: {ap_sum:.2f} {company.currency}.",
            )
        )

    # Rolling 12m VAT threshold alert
    yr_ago = today - timedelta(days=365)
    roll_invs = list(
        (
            await session.scalars(
                select(Invoice).where(
                    Invoice.company_id == company_id,
                    Invoice.doc_type == "invoice",
                    Invoice.status.in_(("issued", "partially_paid", "paid")),
                    Invoice.issue_date >= yr_ago,
                )
            )
        ).all()
    )
    roll_rev = sum((i.subtotal for i in roll_invs), Decimal("0"))
    vat_st = evaluate_vat_threshold(standard_turnover_azn=roll_rev)
    if vat_st.alert_level != "safe":
        alerts.append(
            RiskAlertOut(
                code="VAT_200K_THRESHOLD",
                severity="critical" if vat_st.alert_level == "exceeded_100" else "warning",
                title=f"200,000 AZN VAT threshold at {vat_st.percent_used}%",
                detail=f"Rolling 12m turnover: {vat_st.effective_turnover_azn:.2f} AZN.",
            )
        )

    # Micro-enterprise >= 3 employees check
    active_emps = int(
        (
            await session.scalar(
                select(func.count(HrEmployee.id)).where(
                    HrEmployee.company_id == company_id, HrEmployee.status == "active"
                )
            )
        )
        or 0
    )
    if active_emps < 3:
        alerts.append(
            RiskAlertOut(
                code="MICRO_RELIEF_HEADCOUNT",
                severity="info",
                title=f"Active HR headcount is {active_emps} (< 3)",
                detail=(
                    "AZ Tax Code Art. 106.1.20 requires >= 3 employees "
                    "for 75% micro profit tax relief."
                ),
            )
        )

    # Expiring WMS lots within 30 days
    exp_cutoff = today + timedelta(days=30)
    exp_lots = list(
        (
            await session.scalars(
                select(InventoryLot).where(
                    InventoryLot.company_id == company_id,
                    InventoryLot.quantity_on_hand > 0,
                    InventoryLot.expiry_date.is_not(None),
                    InventoryLot.expiry_date <= exp_cutoff,
                )
            )
        ).all()
    )
    if exp_lots:
        alerts.append(
            RiskAlertOut(
                code="EXPIRING_LOTS_30D",
                severity="warning",
                title=f"{len(exp_lots)} inventory lot(s) expiring within 30 days",
                detail="Prioritize FEFO dispatch or markdown to prevent stock write-off.",
            )
        )

    if any(b.projected_closing_balance < 0 for b in forecast):
        alerts.append(
            RiskAlertOut(
                code="NEGATIVE_CASHFLOW_FORECAST",
                severity="critical",
                title="Projected negative cash balance within 90 days",
                detail="Accelerate AR collections or reschedule vendor payments.",
            )
        )

    return CfoCopilotOut(
        company_id=company_id,
        as_of=today,
        currency=company.currency,
        current_cash_and_bank=current_liq,
        open_ar_total=open_ar,
        open_ap_total=open_ap,
        active_employees=active_emps,
        forecast=forecast,
        alerts=alerts,
    )
