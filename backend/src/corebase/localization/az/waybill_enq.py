"""Azerbaijan 2027 AYNA E-ENQ Waybill XML & SAF-T E-Audit XML Generators."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape as xml_escape


def build_eenq_xml(
    *,
    waybill_number: str,
    dispatch_date: date,
    shipper_voen: str,
    shipper_name: str,
    driver_name: str,
    driver_license: str | None,
    vehicle_plate: str,
    origin_address: str,
    destination_address: str,
    cargo_description: str,
    cargo_weight_kg: Decimal,
) -> bytes:
    """Generate AYNA / DVX 2027 E-ENQ Electronic Goods Transport Waybill XML."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<eenq version="2027.1" authority="AYNA-DVX">\n'
        f"  <waybillNumber>{xml_escape(waybill_number)}</waybillNumber>\n"
        f"  <dispatchDate>{dispatch_date.isoformat()}</dispatchDate>\n"
        "  <shipper>\n"
        f"    <voen>{xml_escape(shipper_voen)}</voen>\n"
        f"    <name>{xml_escape(shipper_name)}</name>\n"
        "  </shipper>\n"
        "  <transport>\n"
        f"    <driverName>{xml_escape(driver_name)}</driverName>\n"
        f"    <driverLicense>{xml_escape(driver_license or '')}</driverLicense>\n"
        f"    <vehiclePlate>{xml_escape(vehicle_plate)}</vehiclePlate>\n"
        f"    <origin>{xml_escape(origin_address)}</origin>\n"
        f"    <destination>{xml_escape(destination_address)}</destination>\n"
        "  </transport>\n"
        "  <cargo>\n"
        f"    <description>{xml_escape(cargo_description)}</description>\n"
        f"    <weightKg>{cargo_weight_kg:.4f}</weightKg>\n"
        "  </cargo>\n"
        "</eenq>\n"
    )
    return xml.encode()


@dataclass(frozen=True, slots=True)
class SaftAccount:
    code: str
    name: str
    account_type: str


@dataclass(frozen=True, slots=True)
class SaftEntryLine:
    account_code: str
    description: str
    debit: Decimal
    credit: Decimal


@dataclass(frozen=True, slots=True)
class SaftEntry:
    entry_number: str
    entry_date: date
    memo: str
    lines: list[SaftEntryLine]


@dataclass(frozen=True, slots=True)
class SaftInvoice:
    invoice_number: str
    issue_date: date
    currency: str
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal


def build_saft_xml(
    *,
    company_name: str,
    company_voen: str,
    currency: str,
    date_from: date,
    date_to: date,
    accounts: list[SaftAccount],
    entries: list[SaftEntry],
    invoices: list[SaftInvoice],
) -> bytes:
    """Generate OECD SAF-T 2.0 compatible E-Audit XML (Header, MasterFiles, GL, SourceDocs)."""
    acct_xml = "\n".join(
        "      <Account>\n"
        f"        <AccountID>{xml_escape(a.code)}</AccountID>\n"
        f"        <AccountDescription>{xml_escape(a.name)}</AccountDescription>\n"
        f"        <AccountType>{xml_escape(a.account_type)}</AccountType>\n"
        "      </Account>"
        for a in accounts
    )
    tx_blocks: list[str] = []
    for e in entries:
        lns = "\n".join(
            "        <Line>\n"
            f"          <AccountID>{xml_escape(ln.account_code)}</AccountID>\n"
            f"          <Description>{xml_escape(ln.description)}</Description>\n"
            f"          <DebitAmount>{ln.debit:.2f}</DebitAmount>\n"
            f"          <CreditAmount>{ln.credit:.2f}</CreditAmount>\n"
            "        </Line>"
            for ln in e.lines
        )
        tx_blocks.append(
            "      <Transaction>\n"
            f"        <TransactionID>{xml_escape(e.entry_number)}</TransactionID>\n"
            f"        <TransactionDate>{e.entry_date.isoformat()}</TransactionDate>\n"
            f"        <Description>{xml_escape(e.memo)}</Description>\n"
            f"{lns}\n"
            "      </Transaction>"
        )
    inv_xml = "\n".join(
        "      <Invoice>\n"
        f"        <InvoiceNo>{xml_escape(i.invoice_number)}</InvoiceNo>\n"
        f"        <InvoiceDate>{i.issue_date.isoformat()}</InvoiceDate>\n"
        f"        <Currency>{xml_escape(i.currency)}</Currency>\n"
        f"        <NetTotal>{i.subtotal:.2f}</NetTotal>\n"
        f"        <TaxPayable>{i.tax_total:.2f}</TaxPayable>\n"
        f"        <GrossTotal>{i.grand_total:.2f}</GrossTotal>\n"
        "      </Invoice>"
        for i in invoices
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<AuditFile xmlns="urn:OECD:StandardAuditFile-Tax:2.00">\n'
        "  <Header>\n"
        "    <AuditFileVersion>2.00</AuditFileVersion>\n"
        "    <AuditFileCountry>AZ</AuditFileCountry>\n"
        f"    <CompanyName>{xml_escape(company_name)}</CompanyName>\n"
        f"    <TaxRegistrationNumber>{xml_escape(company_voen)}</TaxRegistrationNumber>\n"
        f"    <DefaultCurrencyCode>{xml_escape(currency)}</DefaultCurrencyCode>\n"
        f"    <SelectionStartDate>{date_from.isoformat()}</SelectionStartDate>\n"
        f"    <SelectionEndDate>{date_to.isoformat()}</SelectionEndDate>\n"
        "    <SoftwareID>CoreBase ERP v2</SoftwareID>\n"
        "  </Header>\n"
        "  <MasterFiles>\n"
        "    <GeneralLedgerAccounts>\n"
        f"{acct_xml}\n"
        "    </GeneralLedgerAccounts>\n"
        "  </MasterFiles>\n"
        "  <GeneralLedgerEntries>\n"
        f"    <NumberOfEntries>{len(entries)}</NumberOfEntries>\n"
        "    <Journal>\n" + "\n".join(tx_blocks) + "\n    </Journal>\n"
        "  </GeneralLedgerEntries>\n"
        "  <SourceDocuments>\n"
        "    <SalesInvoices>\n"
        f"      <NumberOfEntries>{len(invoices)}</NumberOfEntries>\n"
        f"{inv_xml}\n"
        "    </SalesInvoices>\n"
        "  </SourceDocuments>\n"
        "</AuditFile>\n"
    )
    return xml.encode()
