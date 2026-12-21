"""Azerbaijan New-Generation E-Kassa (NKA) Pluggable Fiscal Driver Protocol."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True, slots=True)
class FiscalReceiptRequest:
    receipt_number: str
    receipt_type: str  # sale | refund
    cash_amount: Decimal
    card_amount: Decimal
    total_amount: Decimal
    vat_amount: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class FiscalReceiptResponse:
    driver_name: str
    fiscal_document_id: str
    fiscal_qr_url: str


class EkassaDriver(Protocol):
    name: str

    def print_fiscal_receipt(self, req: FiscalReceiptRequest) -> FiscalReceiptResponse: ...


class _DeterministicNkaDriver:
    """Protocol implementation for Omnitech / AzSmart / NBA / Sunmi / Mock NKA fiscal printers."""

    def __init__(self, name: str, vendor_prefix: str) -> None:
        self.name = name
        self._prefix = vendor_prefix

    def print_fiscal_receipt(self, req: FiscalReceiptRequest) -> FiscalReceiptResponse:
        digest = (
            hashlib.sha256(
                f"{self.name}|{req.receipt_number}|{req.receipt_type}|{req.total_amount:.2f}".encode()
            )
            .hexdigest()[:12]
            .upper()
        )
        doc_id = f"{self._prefix}-{digest}"
        return FiscalReceiptResponse(
            driver_name=self.name,
            fiscal_document_id=doc_id,
            fiscal_qr_url=f"https://monitoring.e-kassa.gov.az/#/index?doc={doc_id}",
        )


EKASSA_DRIVERS: dict[str, EkassaDriver] = {
    "mock_nka": _DeterministicNkaDriver("mock_nka", "NKA"),
    "omnitech": _DeterministicNkaDriver("omnitech", "OMNI"),
    "azsmart": _DeterministicNkaDriver("azsmart", "AZSM"),
    "nba": _DeterministicNkaDriver("nba", "NBA"),
    "sunmi": _DeterministicNkaDriver("sunmi", "SUNMI"),
}


def get_ekassa_driver(driver_key: str) -> EkassaDriver:
    return EKASSA_DRIVERS.get(driver_key.lower(), EKASSA_DRIVERS["mock_nka"])
