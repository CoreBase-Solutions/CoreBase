"""Azerbaijan DVX e-Qaimə (EVHF) XML generator & defusedxml vendor bill importer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape as xml_escape

import defusedxml.ElementTree as ET  # noqa: N817

from corebase.core.errors import ValidationError
from corebase.core.money import MONEY_SCALE, parse_exact_decimal


@dataclass(frozen=True, slots=True)
class EqaimeLineData:
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    tax_rate: Decimal
    line_subtotal: Decimal
    line_tax: Decimal
    line_total: Decimal
    item_code: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedEqaime:
    eqaime_number: str | None
    seller_voen: str | None
    seller_name: str | None
    buyer_voen: str | None
    issue_date: date | None
    currency: str
    lines: list[EqaimeLineData]


def build_eqaime_xml(
    *,
    invoice_number: str,
    eqaime_number: str | None,
    issue_date: date,
    seller_voen: str,
    seller_name: str,
    buyer_voen: str,
    buyer_name: str,
    currency: str,
    lines: list[EqaimeLineData],
    subtotal: Decimal,
    tax_total: Decimal,
    grand_total: Decimal,
    is_credit_note: bool = False,
) -> bytes:
    """Generate DVX-compatible e-Qaimə XML payload with strict XML entity escaping."""
    doc_kind = "DEQIQLESDIRILMIS" if is_credit_note else "ADI"
    lines_xml: list[str] = []
    for idx, ln in enumerate(lines, start=1):
        lines_xml.append(
            "    <product>\n"
            f"      <rowNo>{idx}</rowNo>\n"
            f"      <codeName>{xml_escape(ln.item_code or '')}</codeName>\n"
            f"      <name>{xml_escape(ln.description)}</name>\n"
            f"      <measureUnit>{xml_escape(ln.unit)}</measureUnit>\n"
            f"      <quantity>{ln.quantity:.6f}</quantity>\n"
            f"      <unitPrice>{ln.unit_price:.6f}</unitPrice>\n"
            f"      <vatRate>{ln.tax_rate:.2f}</vatRate>\n"
            f"      <netAmount>{ln.line_subtotal:.2f}</netAmount>\n"
            f"      <vatAmount>{ln.line_tax:.2f}</vatAmount>\n"
            f"      <totalAmount>{ln.line_total:.2f}</totalAmount>\n"
            "    </product>"
        )

    xml_str = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<eqaime version="2026.1">\n'
        f"  <docType>{doc_kind}</docType>\n"
        f"  <invoiceNumber>{xml_escape(invoice_number)}</invoiceNumber>\n"
        f"  <eqaimeNumber>{xml_escape(eqaime_number or invoice_number)}</eqaimeNumber>\n"
        f"  <issueDate>{issue_date.isoformat()}</issueDate>\n"
        f"  <currency>{xml_escape(currency)}</currency>\n"
        "  <seller>\n"
        f"    <voen>{xml_escape(seller_voen)}</voen>\n"
        f"    <name>{xml_escape(seller_name)}</name>\n"
        "  </seller>\n"
        "  <buyer>\n"
        f"    <voen>{xml_escape(buyer_voen)}</voen>\n"
        f"    <name>{xml_escape(buyer_name)}</name>\n"
        "  </buyer>\n"
        "  <products>\n" + "\n".join(lines_xml) + "\n  </products>\n"
        "  <totals>\n"
        f"    <subtotal>{subtotal:.2f}</subtotal>\n"
        f"    <vatTotal>{tax_total:.2f}</vatTotal>\n"
        f"    <grandTotal>{grand_total:.2f}</grandTotal>\n"
        "  </totals>\n"
        "</eqaime>\n"
    )
    return xml_str.encode("utf-8")


def parse_eqaime_xml(xml_bytes: bytes) -> ParsedEqaime:
    """Safely parse a DVX / CoreBase e-Qaimə XML file using defusedxml."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValidationError(f"Invalid e-Qaimə XML: {exc}") from exc

    eq_num = (root.findtext("eqaimeNumber") or root.findtext("invoiceNumber") or "").strip() or None
    seller_voen = (root.findtext("seller/voen") or "").strip() or None
    seller_name = (root.findtext("seller/name") or "").strip() or None
    buyer_voen = (root.findtext("buyer/voen") or "").strip() or None
    currency = (root.findtext("currency") or "AZN").strip().upper()

    raw_date = (root.findtext("issueDate") or "").strip()
    parsed_date: date | None = None
    if raw_date:
        try:
            parsed_date = date.fromisoformat(raw_date)
        except ValueError:
            parsed_date = None

    lines: list[EqaimeLineData] = []
    for prod in root.findall("products/product"):
        desc = (prod.findtext("name") or "").strip()
        if not desc:
            continue
        code = (prod.findtext("codeName") or "").strip() or None
        unit = (prod.findtext("measureUnit") or "EA").strip() or "EA"
        qty = parse_exact_decimal(prod.findtext("quantity") or "1").quantize(MONEY_SCALE)
        price = parse_exact_decimal(prod.findtext("unitPrice") or "0").quantize(MONEY_SCALE)
        rate = parse_exact_decimal(prod.findtext("vatRate") or "0").quantize(MONEY_SCALE)
        sub = parse_exact_decimal(prod.findtext("netAmount") or "0").quantize(MONEY_SCALE)
        vat = parse_exact_decimal(prod.findtext("vatAmount") or "0").quantize(MONEY_SCALE)
        tot = parse_exact_decimal(prod.findtext("totalAmount") or "0").quantize(MONEY_SCALE)
        lines.append(
            EqaimeLineData(
                item_code=code,
                description=desc,
                unit=unit,
                quantity=qty,
                unit_price=price,
                tax_rate=rate,
                line_subtotal=sub,
                line_tax=vat,
                line_total=tot,
            )
        )
    if not lines:
        raise ValidationError("e-Qaimə XML contains no valid product lines.")

    return ParsedEqaime(
        eqaime_number=eq_num,
        seller_voen=seller_voen,
        seller_name=seller_name,
        buyer_voen=buyer_voen,
        issue_date=parsed_date,
        currency=currency,
        lines=lines,
    )
