"""Localization API routes for effective-dated tax rules and CoA templates."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import field_serializer

from corebase.core.policy import Actor
from corebase.core.router import get_current_actor
from corebase.core.schemas import StrictOutput
from corebase.localization.registry import get_country_pack, list_country_codes

localization_router = APIRouter(prefix="/api/v1/localization", tags=["localization"])


class TaxRuleOut(StrictOutput):
    code: str
    name: str
    rate_percent: Decimal
    effective_from: date
    effective_to: date | None
    citation: str

    @field_serializer("rate_percent")
    def _ser_rate(self, v: Decimal) -> str:
        return format(v, "f")


class CoATemplateRowOut(StrictOutput):
    code: str
    name: str
    account_type: str


@localization_router.get("/countries", response_model=list[str])
async def countries_list(_actor: Actor = Depends(get_current_actor)) -> list[str]:
    return list_country_codes()


@localization_router.get("/{country_code}/tax-rules", response_model=list[TaxRuleOut])
async def country_tax_rules(
    country_code: str,
    as_of: date | None = None,
    _actor: Actor = Depends(get_current_actor),
) -> list[TaxRuleOut]:
    pack = get_country_pack(country_code)
    cutoff = as_of or datetime.now(UTC).date()
    return [TaxRuleOut.model_validate(r) for r in pack.tax_rules(cutoff)]


@localization_router.get("/{country_code}/coa-template", response_model=list[CoATemplateRowOut])
async def country_coa_template(
    country_code: str,
    _actor: Actor = Depends(get_current_actor),
) -> list[CoATemplateRowOut]:
    pack = get_country_pack(country_code)
    return [CoATemplateRowOut.model_validate(a) for a in pack.coa_template()]
