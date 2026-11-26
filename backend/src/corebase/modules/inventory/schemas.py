"""Strict Pydantic schemas for the Inventory module."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput


def _pos_qty(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec <= 0:
        raise ValueError("Quantity must be positive.")
    return format(dec, "f")


def _non_neg_qty(value: str) -> str:
    dec = parse_exact_decimal(value)
    if dec < 0:
        raise ValueError("Quantity cannot be negative.")
    return format(dec, "f")


class ProductCreate(StrictInput):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="EA", min_length=1, max_length=24)


class ProductUpdate(StrictInput):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class ProductOut(StrictOutput):
    id: UUID
    sku: str
    name: str
    unit: str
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

    @field_validator("quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _pos_qty(v)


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
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("counted_quantity")
    @classmethod
    def _v_qty(cls, v: str) -> str:
        return _non_neg_qty(v)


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
    created_at: datetime

    @field_serializer("quantity_delta", "balance_after")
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
    quantity_on_hand: Decimal
    movement_count: int
    min_quantity: Decimal | None = None
    below_reorder: bool = False

    @field_serializer("quantity_on_hand", "min_quantity")
    def _ser_qty(self, v: Decimal | None) -> str | None:
        return format(v, "f") if v is not None else None
