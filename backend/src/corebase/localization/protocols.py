"""Country localization pack protocols (zero country logic inside core/)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol

AccountType = Literal["asset", "liability", "equity", "revenue", "expense"]


@dataclass(frozen=True, slots=True)
class TaxRule:
    code: str
    name: str
    rate_percent: Decimal
    effective_from: date
    effective_to: date | None = None
    citation: str = ""


@dataclass(frozen=True, slots=True)
class CoAAccountTemplate:
    code: str
    name: str
    account_type: AccountType


class CountryPack(Protocol):
    country_code: str
    default_currency: str

    def tax_rules(self, as_of: date) -> tuple[TaxRule, ...]: ...

    def coa_template(self) -> tuple[CoAAccountTemplate, ...]: ...
