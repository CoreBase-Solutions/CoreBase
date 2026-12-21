"""Strict Pydantic schemas for Fixed Assets & Depreciation."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, field_serializer, field_validator

from corebase.core.money import normalize_currency, parse_exact_decimal
from corebase.core.schemas import StrictInput, StrictOutput

AssetCategory = Literal["buildings_7", "machinery_20", "vehicles_25", "computers_25", "other_10"]


class FixedAssetCreate(StrictInput):
    company_id: UUID
    asset_code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    category: AssetCategory = "machinery_20"
    acquisition_date: date
    acquisition_cost: str
    salvage_value: str = "0"
    useful_life_months: int = Field(default=60, ge=1, le=600)
    currency: str = Field(default="AZN", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _v_cur(cls, v: str) -> str:
        return normalize_currency(v)

    @field_validator("acquisition_cost")
    @classmethod
    def _v_cost(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec <= 0:
            raise ValueError("Acquisition cost must be positive.")
        return format(dec, "f")

    @field_validator("salvage_value")
    @classmethod
    def _v_salvage(cls, v: str) -> str:
        dec = parse_exact_decimal(v)
        if dec < 0:
            raise ValueError("Salvage value cannot be negative.")
        return format(dec, "f")


class FixedAssetOut(StrictOutput):
    id: UUID
    company_id: UUID
    asset_code: str
    name: str
    category: str
    acquisition_date: date
    acquisition_cost: Decimal
    salvage_value: Decimal
    useful_life_months: int
    tax_rate_percent: Decimal
    ifrs_accum_dep: Decimal
    ifrs_nbv: Decimal
    tax_accum_dep: Decimal
    tax_nbv: Decimal
    currency: str
    status: str
    disposal_date: date | None
    created_at: datetime

    @field_serializer(
        "acquisition_cost",
        "salvage_value",
        "tax_rate_percent",
        "ifrs_accum_dep",
        "ifrs_nbv",
        "tax_accum_dep",
        "tax_nbv",
    )
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class DepreciationRunIn(StrictInput):
    company_id: UUID
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)


class DepreciationEntryOut(StrictOutput):
    id: UUID
    asset_id: UUID
    year: int
    month: int
    ifrs_amount: Decimal
    tax_amount: Decimal
    ifrs_nbv_after: Decimal
    tax_nbv_after: Decimal
    created_at: datetime

    @field_serializer("ifrs_amount", "tax_amount", "ifrs_nbv_after", "tax_nbv_after")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")


class DepreciationRunOut(StrictOutput):
    year: int
    month: int
    assets_depreciated: int
    total_ifrs_depreciation: Decimal
    total_tax_depreciation: Decimal
    entries: list[DepreciationEntryOut]

    @field_serializer("total_ifrs_depreciation", "total_tax_depreciation")
    def _ser(self, v: Decimal) -> str:
        return format(v, "f")
