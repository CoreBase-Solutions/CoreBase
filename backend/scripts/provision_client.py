"""Production client-server bootstrap CLI (no demo data).

Initializes a fresh private-server CoreBase installation with the client's legal company,
VÖEN & bank requisites, first Tenant Admin account, licensed modules, initial fiscal year,
default journals, and country Chart of Accounts.

Usage (from backend/):
    uv run python scripts/provision_client.py \
      --slug baku-trade \
      --company-name "Baku Trade MMC" \
      --voen 1401234561 \
      --tax-regime simplified \
      --admin-email director@bakutrade.az \
      --admin-name "Elvin Mammadov" \
      --admin-password "ChangeMe1234!"
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import ProvisionedTenant, provision_tenant
from corebase.core.db import (
    configure_windows_event_loop,
    dispose_engines,
    get_session_factory,
    set_tenant_context,
)
from corebase.core.licensing import current_license
from corebase.core.models import Tenant
from corebase.localization.registry import get_country_pack
from corebase.modules.accounting import ACCOUNTING_PERMISSIONS
from corebase.modules.accounting.models import Account, FiscalPeriod, Journal
from corebase.modules.crm import CRM_PERMISSIONS
from corebase.modules.education import EDUCATION_PERMISSIONS
from corebase.modules.inventory import INVENTORY_PERMISSIONS
from corebase.modules.invoicing import INVOICING_PERMISSIONS
from corebase.modules.purchase import PURCHASE_PERMISSIONS
from corebase.modules.sales import SALES_PERMISSIONS

MODULE_CATALOG: dict[str, tuple[str, ...]] = {
    "crm": CRM_PERMISSIONS,
    "sales": SALES_PERMISSIONS,
    "invoicing": INVOICING_PERMISSIONS,
    "inventory": INVENTORY_PERMISSIONS,
    "purchase": PURCHASE_PERMISSIONS,
    "accounting": ACCOUNTING_PERMISSIONS,
    "education": EDUCATION_PERMISSIONS,
}


async def bootstrap_client_server(
    session: AsyncSession,
    *,
    slug: str,
    company_name: str,
    admin_email: str,
    admin_password: str,
    admin_name: str = "Administrator",
    company_code: str = "HQ",
    currency: str = "AZN",
    country_code: str = "AZ",
    voen: str | None = None,
    tax_regime: str = "simplified",
    legal_address: str | None = None,
    bank_name: str | None = None,
    iban: str | None = None,
    swift: str | None = None,
    modules: list[str] | None = None,
    fiscal_year: int | None = None,
    seed_coa: bool = True,
) -> ProvisionedTenant:
    """Create a production client workspace with accounting baseline (no fake demo records)."""
    norm_slug = slug.strip().lower()
    existing = await session.scalar(select(Tenant).where(Tenant.slug == norm_slug))
    if existing is not None:
        raise RuntimeError(f"Tenant slug '{norm_slug}' already exists.")

    chosen_mods = (
        [m.strip().lower() for m in modules if m.strip()]
        if modules is not None
        else list(MODULE_CATALOG.keys())
    )
    unknown = [m for m in chosen_mods if m not in MODULE_CATALOG]
    if unknown:
        raise ValueError(f"Unknown module keys: {', '.join(unknown)}")

    enable_map = {m: MODULE_CATALOG[m] for m in chosen_mods}
    prov = await provision_tenant(
        session,
        slug=norm_slug,
        tenant_name=company_name,
        admin_email=admin_email,
        admin_password=admin_password,
        admin_name=admin_name,
        company_code=company_code,
        company_name=company_name,
        currency=currency,
        country_code=country_code,
        tax_id=voen,
        tax_regime=tax_regime,
        legal_address=legal_address,
        bank_name=bank_name,
        iban=iban,
        swift=swift,
        enable_modules=enable_map,
    )

    if "accounting" in enable_map:
        await set_tenant_context(session, prov.tenant.id)
        year = fiscal_year or datetime.now(UTC).year
        session.add(
            FiscalPeriod(
                tenant_id=prov.tenant.id,
                company_id=prov.company.id,
                code=f"FY-{year}",
                start_date=date(year, 1, 1),
                end_date=date(year, 12, 31),
                status="open",
            )
        )
        for j_code, j_name, j_type in (
            ("GEN", "General Journal", "general"),
            ("SAL", "Sales Journal", "sales"),
            ("PUR", "Purchase Journal", "purchase"),
            ("BNK", "Bank & Cash Journal", "bank"),
        ):
            session.add(
                Journal(
                    tenant_id=prov.tenant.id,
                    company_id=prov.company.id,
                    code=j_code,
                    name=j_name,
                    journal_type=j_type,
                )
            )
        if seed_coa:
            pack = get_country_pack(prov.company.country_code)
            for tpl in pack.coa_template():
                session.add(
                    Account(
                        tenant_id=prov.tenant.id,
                        company_id=prov.company.id,
                        code=tpl.code,
                        name=tpl.name,
                        account_type=tpl.account_type,
                        currency=prov.company.currency,
                    )
                )
        await session.commit()

    return prov


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Provision a clean CoreBase client server.")
    p.add_argument("--slug", required=True, help="Workspace slug (e.g. baku-trade)")
    p.add_argument("--company-name", required=True, help="Legal company name")
    p.add_argument("--company-code", default="HQ", help="Short company code (default: HQ)")
    p.add_argument("--voen", default=None, help="Tax ID / VÖEN")
    p.add_argument(
        "--tax-regime",
        choices=("simplified", "vat", "profit"),
        default="simplified",
        help="Tax regime (default: simplified)",
    )
    p.add_argument("--legal-address", default=None, help="Legal address")
    p.add_argument("--bank-name", default=None, help="Bank name")
    p.add_argument("--iban", default=None, help="Company IBAN")
    p.add_argument("--swift", default=None, help="Bank SWIFT/BIC")
    p.add_argument("--currency", default="AZN", help="ISO-4217 currency (default: AZN)")
    p.add_argument("--country", default="AZ", help="ISO-3166 country code (default: AZ)")
    p.add_argument("--admin-email", required=True, help="First admin email")
    p.add_argument("--admin-name", default="Administrator", help="First admin display name")
    p.add_argument("--admin-password", required=True, help="Initial admin password (>= 8 chars)")
    p.add_argument(
        "--modules",
        default="crm,sales,invoicing,inventory,purchase,accounting",
        help="Comma-separated modules to enable",
    )
    p.add_argument("--fiscal-year", type=int, default=None, help="Initial open fiscal year")
    p.add_argument("--no-seed-coa", action="store_true", help="Skip country CoA seeding")
    return p


async def _run_cli(args: argparse.Namespace) -> None:
    lic = current_license()
    print(f"License status: mode={lic.mode} valid={lic.is_valid} customer={lic.customer_name}")
    mod_list = [m.strip().lower() for m in args.modules.split(",") if m.strip()]
    factory = get_session_factory()
    async with factory() as session:
        prov = await bootstrap_client_server(
            session,
            slug=args.slug,
            company_name=args.company_name,
            company_code=args.company_code,
            admin_email=args.admin_email,
            admin_name=args.admin_name,
            admin_password=args.admin_password,
            currency=args.currency,
            country_code=args.country,
            voen=args.voen,
            tax_regime=args.tax_regime,
            legal_address=args.legal_address,
            bank_name=args.bank_name,
            iban=args.iban,
            swift=args.swift,
            modules=mod_list,
            fiscal_year=args.fiscal_year,
            seed_coa=not args.no_seed_coa,
        )
        print(f"Provisioned client workspace: {prov.tenant.slug} ({prov.company.name})")
        print(f"  Company ID: {prov.company.id} | Tax regime: {prov.company.tax_regime}")
        print(f"  Admin user: {prov.admin_user.email}")
    await dispose_engines()


def main() -> None:
    configure_windows_event_loop()
    parser = _build_parser()
    asyncio.run(_run_cli(parser.parse_args()))


if __name__ == "__main__":
    main()
