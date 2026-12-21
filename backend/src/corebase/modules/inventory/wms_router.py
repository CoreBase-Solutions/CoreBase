"""WMS Lite (Lots/Serials/Bins/FEFO Expiry) & Customs YGB Landed Cost Allocation."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import Field, field_serializer, field_validator
from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from corebase.core.audit import AuditService
from corebase.core.db import Base, get_db
from corebase.core.errors import NotFoundError
from corebase.core.models import Company
from corebase.core.money import (
    MONEY_SCALE,
    normalize_currency,
    parse_exact_decimal,
    quantize_currency,
)
from corebase.core.numbering import allocate_number
from corebase.core.policy import Actor, PolicyService
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictInput, StrictOutput
from corebase.modules.inventory.models import Product, Warehouse

wms_router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class InventoryLot(Base):
    __tablename__ = "inventory_lots"
    __table_args__ = (
        CheckConstraint("quantity_on_hand >= 0", name="ck_inv_lot_qty"),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["inventory_warehouses.tenant_id", "inventory_warehouses.id"],
            name="fk_inv_lot_wh",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["inventory_products.tenant_id", "inventory_products.id"],
            name="fk_inv_lot_prod",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    lot_number: Mapped[str] = mapped_column(String(64), nullable=False)
    serial_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bin_location: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    quantity_on_hand: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InventoryLandedCost(Base):
    __tablename__ = "inventory_landed_costs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_inv_lc_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=_uuid)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    reference: Mapped[str] = mapped_column(String(48), nullable=False)
    customs_declaration_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    allocation_method: Mapped[str] = mapped_column(String(24), nullable=False, default="by_value")
    customs_duty: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    import_vat: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    freight_cost: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    broker_fee: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    total_landed_cost: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="AZN")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="allocated")
    allocations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LotCreateIn(StrictInput):
    company_id: UUID
    warehouse_id: UUID
    product_id: UUID
    lot_number: str = Field(min_length=1, max_length=64)
    serial_number: str | None = Field(default=None, max_length=64)
    bin_location: str | None = Field(default=None, max_length=64)
    expiry_date: date | None = None
    quantity_on_hand: str

    @field_validator("quantity_on_hand")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Quantity cannot be negative.")
        return format(dec, "f")


class LotOut(StrictOutput):
    id: UUID
    company_id: UUID
    warehouse_id: UUID
    product_id: UUID
    lot_number: str
    serial_number: str | None
    bin_location: str | None
    expiry_date: date | None
    quantity_on_hand: Decimal
    created_at: datetime

    @field_serializer("quantity_on_hand")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class LandedCostItemIn(StrictInput):
    sku: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=200)
    quantity: str
    goods_value: str

    @field_validator("quantity", "goods_value")
    @classmethod
    def _v_pos(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Quantity and goods_value must be positive.")
        return format(dec, "f")


class LandedCostCreateIn(StrictInput):
    company_id: UUID
    customs_declaration_no: str | None = Field(default=None, max_length=64)
    allocation_method: Literal["by_value", "by_quantity"] = "by_value"
    customs_duty: str = "0"
    import_vat: str = "0"
    freight_cost: str = "0"
    broker_fee: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    items: list[LandedCostItemIn] = Field(min_length=1, max_length=100)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("customs_duty", "import_vat", "freight_cost", "broker_fee")
    @classmethod
    def _v_non_neg(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Cost component cannot be negative.")
        return format(dec, "f")


class LandedCostOut(StrictOutput):
    id: UUID
    company_id: UUID
    reference: str
    customs_declaration_no: str | None
    allocation_method: str
    customs_duty: Decimal
    import_vat: Decimal
    freight_cost: Decimal
    broker_fee: Decimal
    total_landed_cost: Decimal
    currency: str
    status: str
    allocations_json: list[dict[str, Any]]
    created_at: datetime

    @field_serializer(
        "customs_duty", "import_vat", "freight_cost", "broker_fee", "total_landed_cost"
    )
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


@wms_router.get("/lots", response_model=list[LotOut])
async def list_lots_fefo(
    company_id: UUID | None = None,
    product_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[LotOut]:
    """List WMS lots/serials/bins sorted FEFO (First-Expired, First-Out)."""
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(InventoryLot.company_id.in_(allowed))
    if product_id is not None:
        filters.append(InventoryLot.product_id == product_id)
    rows = list(
        (
            await session.scalars(
                select(InventoryLot)
                .where(*filters)
                .order_by(
                    InventoryLot.expiry_date.asc().nulls_last(), InventoryLot.created_at.asc()
                )
            )
        ).all()
    )
    return [LotOut.model_validate(r) for r in rows]


@wms_router.post("/lots", response_model=LotOut, status_code=status.HTTP_201_CREATED)
async def create_lot(
    body: LotCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> LotOut:
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=body.company_id)
    if await session.get(Warehouse, body.warehouse_id) is None:
        raise NotFoundError("Warehouse not found.")
    if await session.get(Product, body.product_id) is None:
        raise NotFoundError("Product not found.")
    lot = InventoryLot(
        tenant_id=actor.tenant_id,
        company_id=body.company_id,
        warehouse_id=body.warehouse_id,
        product_id=body.product_id,
        lot_number=body.lot_number,
        serial_number=body.serial_number,
        bin_location=body.bin_location,
        expiry_date=body.expiry_date,
        quantity_on_hand=parse_exact_decimal(body.quantity_on_hand).quantize(MONEY_SCALE),
    )
    session.add(lot)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.lot.created",
        resource_type="inventory_lot",
        resource_id=lot.id,
        payload={"lot_number": lot.lot_number, "bin": lot.bin_location},
    )
    await session.commit()
    return LotOut.model_validate(lot)


@wms_router.get("/landed-costs", response_model=list[LandedCostOut])
async def list_landed_costs(
    company_id: UUID | None = None,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> list[LandedCostOut]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "inventory.stock.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(InventoryLandedCost.company_id.in_(allowed))
    rows = list(
        (
            await session.scalars(
                select(InventoryLandedCost)
                .where(*filters)
                .order_by(InventoryLandedCost.created_at.desc())
            )
        ).all()
    )
    return [LandedCostOut.model_validate(r) for r in rows]


@wms_router.post("/landed-costs", response_model=LandedCostOut, status_code=status.HTTP_201_CREATED)
async def create_landed_cost(
    body: LandedCostCreateIn,
    actor: Actor = Depends(get_current_actor),
    session: AsyncSession = Depends(get_db),
) -> LandedCostOut:
    """Allocate Customs YGB duty, freight & broker costs proportionally across imported goods."""
    await PolicyService.require(session, actor, "inventory.stock.write", company_id=body.company_id)
    if await session.get(Company, body.company_id) is None:
        raise NotFoundError("Company not found.")

    duty = quantize_currency(parse_exact_decimal(body.customs_duty), body.currency)
    imp_vat = quantize_currency(parse_exact_decimal(body.import_vat), body.currency)
    freight = quantize_currency(parse_exact_decimal(body.freight_cost), body.currency)
    broker = quantize_currency(parse_exact_decimal(body.broker_fee), body.currency)
    # Capitalizable landed cost (duty + freight + broker; import VAT tracked for Art. 175)
    cap_cost = quantize_currency(duty + freight + broker, body.currency)

    parsed_items = [
        (
            it.sku,
            it.description,
            parse_exact_decimal(it.quantity),
            parse_exact_decimal(it.goods_value),
        )
        for it in body.items
    ]
    total_basis = sum(
        (val if body.allocation_method == "by_value" else qty for _, _, qty, val in parsed_items),
        Decimal("0"),
    )

    allocations: list[dict[str, Any]] = []
    for sku, desc, qty, val in parsed_items:
        basis = val if body.allocation_method == "by_value" else qty
        share = (
            quantize_currency(cap_cost * basis / total_basis, body.currency)
            if total_basis > 0
            else Decimal("0")
        )
        landed_total = quantize_currency(val + share, body.currency)
        landed_unit = (landed_total / qty).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP)
        allocations.append(
            {
                "sku": sku,
                "description": desc,
                "quantity": format(qty, "f"),
                "goods_value": format(val, "f"),
                "allocated_cost": format(share, "f"),
                "landed_total_cost": format(landed_total, "f"),
                "landed_unit_cost": format(landed_unit, "f"),
            }
        )

    ref = await allocate_number(
        session, tenant_id=actor.tenant_id, company_id=body.company_id, doc_type="YGB"
    )
    lc = InventoryLandedCost(
        tenant_id=actor.tenant_id,
        company_id=body.company_id,
        reference=ref,
        customs_declaration_no=body.customs_declaration_no,
        allocation_method=body.allocation_method,
        customs_duty=duty,
        import_vat=imp_vat,
        freight_cost=freight,
        broker_fee=broker,
        total_landed_cost=cap_cost,
        currency=body.currency,
        status="allocated",
        allocations_json=allocations,
        created_by=actor.user_id,
    )
    session.add(lc)
    await session.flush()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="inventory.landed_cost.allocated",
        resource_type="inventory_landed_cost",
        resource_id=lc.id,
        payload={"reference": ref, "total_landed_cost": format(cap_cost, "f")},
    )
    await session.commit()
    return LandedCostOut.model_validate(lc)
