"""Strict Pydantic schemas for the CRM module."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

DealStage = Literal["new", "qualified", "proposal", "won", "lost"]
ActivityKind = Literal["note", "call", "meeting", "email"]


class DealCreate(StrictInput):
    party_id: UUID
    title: str = Field(min_length=1, max_length=200)
    stage: DealStage = "new"
    amount: str = "0"
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    expected_close_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("amount")
    @classmethod
    def _validate_amount(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Deal amount cannot be negative.")
        return format(dec, "f")

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, v: str) -> str:
        return normalize_currency(v)


class DealUpdate(StrictInput):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    stage: DealStage | None = None
    amount: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    expected_close_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("amount")
    @classmethod
    def _validate_amount(cls, v: str | None) -> str | None:
        if v is None:
            return None
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Deal amount cannot be negative.")
        return format(dec, "f")

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, v: str | None) -> str | None:
        return normalize_currency(v) if v is not None else None


class DealOut(StrictOutput):
    id: UUID
    party_id: UUID
    owner_id: UUID | None
    title: str
    stage: str
    amount: Decimal
    currency: str
    expected_close_date: date | None
    notes: str | None
    version: int
    created_at: datetime

    @field_serializer("amount")
    def _ser_amount(self, v: Decimal) -> str:
        return format(v, "f")


class ActivityCreate(StrictInput):
    party_id: UUID
    deal_id: UUID | None = None
    kind: ActivityKind = "note"
    summary: str = Field(min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=4000)


class ActivityOut(StrictOutput):
    id: UUID
    party_id: UUID
    deal_id: UUID | None
    author_id: UUID
    kind: str
    summary: str
    body: str | None
    created_at: datetime
