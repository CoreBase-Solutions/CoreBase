"""Strict Pydantic schemas for the Inventory module."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

ProductType = Literal["storable", "service", "consumable"]
ValuationMethod = Literal["avco", "fifo"]


def _pos_qty(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec <= 0:
        raise ValueError("Quantity must be positive.")
    return format(dec, "f")


def _non_neg_qty(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Value cannot be negative.")
    return format(dec, "f")


class ProductCategoryCreate(StrictInput):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    parent_id: UUID | None = None


class ProductCategoryOut(StrictOutput):
    id: UUID
    code: str
    name: str
    parent_id: UUID | None
    is_active: bool
    created_at: datetime


class ProductCreate(StrictInput):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="EA", min_length=1, max_length=24)
    product_type: ProductType = "storable"
    category_id: UUID | None = None
    barcode: str | None = Field(default=None, max_length=64)
    valuation_method: ValuationMethod = "avco"
    income_account_id: UUID | None = None
    expense_account_id: UUID | None = None
    inventory_account_id: UUID | None = None


class ProductUpdate(StrictInput):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    product_type: ProductType | None = None
    category_id: UUID | None = None
    barcode: str | None = Field(default=None, max_length=64)
    valuation_method: ValuationMethod | None = None
    income_account_id: UUID | None = None
    expense_account_id: UUID | None = None
    inventory_account_id: UUID | None = None
    is_active: bool | None = None


class ProductOut(StrictOutput):
    id: UUID
    sku: str
    name: str
    unit: str
    product_type: str
    category_id: UUID | None
    barcode: str | None
    valuation_method: str
    income_account_id: UUID | None
    expense_account_id: UUID | None
    inventory_account_id: UUID | None
    is_active: bool
    version: int
    created_at: datetime


class WarehouseCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)


class WarehouseOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    is_active: bool
    created_at: datetime


class StockMoveLineInput(StrictInput):
    product_id: UUID
    quantity: str
    unit_cost: str | None = None

    @field_validator("quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _pos_qty(v)

    @field_validator("unit_cost")
    @classmethod
    def _v_cost(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _non_neg_qty(v)


class StockMoveRequest(StrictInput):
    warehouse_id: UUID
    source_ref: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)
    lines: list[StockMoveLineInput] = Field(min_length=1, max_length=200)


class StockTransferRequest(StrictInput):
    from_warehouse_id: UUID
    to_warehouse_id: UUID
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=120)
    lines: list[StockMoveLineInput] = Field(min_length=1, max_length=200)


class StockCountRequest(StrictInput):
    warehouse_id: UUID
    product_id: UUID
    counted_quantity: str
    expected_movement_count: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=300)
    unit_cost: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("counted_quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _non_neg_qty(v)

    @field_validator("unit_cost")
    @classmethod
    def _v_cost(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _non_neg_qty(v)


class StockReservationRequest(StrictInput):
    warehouse_id: UUID
    product_id: UUID
    quantity_delta: str
    reason: str | None = Field(default=None, max_length=300)

    @field_validator("quantity_delta")
    @classmethod
    def _v_delta(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec == 0:
            raise ValueError("Reservation quantity_delta must be non-zero.")
        return format(dec, "f")


class ReorderPointUpsert(StrictInput):
    warehouse_id: UUID
    product_id: UUID
    min_quantity: str

    @field_validator("min_quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _non_neg_qty(v)


class LedgerEntryOut(StrictOutput):
    id: UUID
    document_id: UUID
    warehouse_id: UUID
    product_id: UUID
    movement_type: str
    quantity_delta: Decimal
    balance_after: Decimal
    unit_cost: Decimal
    total_cost: Decimal
    balance_value_after: Decimal
    created_at: datetime

    @field_serializer(
        "quantity_delta", "balance_after", "unit_cost", "total_cost", "balance_value_after"
    )
    def _ser_qty(self, v: Decimal) -> str:
        return format(v, "f")


class StockDocumentOut(StrictOutput):
    id: UUID
    company_id: UUID
    doc_type: str
    doc_number: str
    source_ref: str | None
    reversed_document_id: UUID | None
    notes: str | None
    created_at: datetime
    entries: list[LedgerEntryOut] = Field(default_factory=list)


class StockBalanceOut(StrictOutput):
    warehouse_id: UUID
    product_id: UUID
    sku: str
    product_name: str
    unit: str
    valuation_method: str = "avco"
    quantity_on_hand: Decimal
    reserved_quantity: Decimal = Decimal("0")
    available_to_promise: Decimal = Decimal("0")
    avg_unit_cost: Decimal = Decimal("0")
    total_value: Decimal = Decimal("0")
    movement_count: int
    min_quantity: Decimal | None = None
    below_reorder: bool = False

    @field_serializer(
        "quantity_on_hand",
        "reserved_quantity",
        "available_to_promise",
        "avg_unit_cost",
        "total_value",
        "min_quantity",
    )
    def _ser_qty(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None


class InventoryValuationRow(StrictOutput):
    warehouse_id: UUID
    warehouse_code: str
    warehouse_name: str
    product_id: UUID
    sku: str
    product_name: str
    unit: str
    valuation_method: str
    quantity_on_hand: Decimal
    avg_unit_cost: Decimal
    total_value: Decimal

    @field_serializer("quantity_on_hand", "avg_unit_cost", "total_value")
    def _ser_dec(self, v: Decimal) -> str:
        return format(v, "f")


class InventoryValuationOut(StrictOutput):
    company_id: UUID
    currency: str
    total_quantity: Decimal
    total_value: Decimal
    rows: list[InventoryValuationRow]

    @field_serializer("total_quantity", "total_value")
    def _ser_tot(self, v: Decimal) -> str:
        return format(v, "f")
