"""Strict Pydantic schemas for Light MRP (BOM & Work Orders)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput


class BomLineIn(StrictInput):
    component_product_id: UUID
    quantity: str
    unit_cost_estimate: str = "0"

    @field_validator("quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Component quantity must be positive.")
        return format(dec, "f")

    @field_validator("unit_cost_estimate")
    @classmethod
    def _v_cost(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Unit cost cannot be negative.")
        return format(dec, "f")


class BomLineOut(StrictOutput):
    id: UUID
    component_product_id: UUID
    quantity: Decimal
    unit_cost_estimate: Decimal

    @field_serializer("quantity", "unit_cost_estimate")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class BomCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    finished_product_id: UUID
    output_quantity: str = "1"
    lines: list[BomLineIn] = Field(min_length=1, max_length=100)

    @field_validator("output_quantity")
    @classmethod
    def _v_out(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Output quantity must be positive.")
        return format(dec, "f")


class BomOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    finished_product_id: UUID
    output_quantity: Decimal
    is_active: bool
    created_at: datetime
    lines: list[BomLineOut] = Field(default_factory=list)

    @field_serializer("output_quantity")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class WorkOrderCreate(StrictInput):
    company_id: UUID
    bom_id: UUID
    warehouse_id: UUID
    cost_center_id: UUID | None = None
    planned_quantity: str

    @field_validator("planned_quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Planned quantity must be positive.")
        return format(dec, "f")


class WorkOrderOut(StrictOutput):
    id: UUID
    company_id: UUID
    order_number: str
    bom_id: UUID
    warehouse_id: UUID
    cost_center_id: UUID | None
    planned_quantity: Decimal
    produced_quantity: Decimal
    total_material_cost: Decimal
    unit_production_cost: Decimal
    status: str
    completed_at: datetime | None
    created_at: datetime

    @field_serializer(
        "planned_quantity", "produced_quantity", "total_material_cost", "unit_production_cost"
    )
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")
