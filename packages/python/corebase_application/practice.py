"""Local-only practice workspace with persistent, isolated sample records."""

import argparse
import asyncio
import json
import os
import secrets
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import httpx

from corebase_accounting_core import ACCOUNTING_MANIFEST
from corebase_core.db import dispose_engines
from corebase_core.settings import get_settings
from corebase_fleet import FLEET_MANIFEST
from corebase_inventory import INVENTORY_MANIFEST
from corebase_maintenance import MAINTENANCE_MANIFEST
from corebase_purchase import PURCHASE_MANIFEST
from corebase_sales import SALES_MANIFEST

from . import create_application
from .dev import LocalConfig, initialize
from .runtime import loop_factory, serve

MODULES = [
    "crm",
    "sales",
    "purchase",
    "inventory",
    "accounting",
    "projects",
    "maintenance",
    "fleet",
]


class PracticeApi:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def call(self, path: str, body: dict[str, Any] | None = None) -> Any:
        response = (
            await self.client.get("/api/v1" + path)
            if body is None
            else await self.client.post("/api/v1" + path, json=body)
        )
        if response.is_error:
            raise RuntimeError(f"Practice setup failed at {path} ({response.status_code}).")
        return response.json() if response.status_code != 204 else None

    async def ensure(self, path: str, match: dict[str, Any], **values: Any) -> Any:
        for row in await self.call(path):
            if all(row.get(key) == value for key, value in match.items()):
                return row
        return await self.call(path, {**match, **values})


async def seed_practice(config: LocalConfig, reviewer_password: str) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_application(MODULES)),
        base_url="http://practice.local",
    ) as client:
        api = PracticeApi(client)
        await api.call(
            "/auth/login",
            {"tenant_slug": config.workspace, "email": config.email, "password": config.password},
        )
        modules = {row["name"]: row for row in await api.call("/modules")}
        for manifest in (
            SALES_MANIFEST,
            PURCHASE_MANIFEST,
            INVENTORY_MANIFEST,
            ACCOUNTING_MANIFEST,
            MAINTENANCE_MANIFEST,
            FLEET_MANIFEST,
        ):
            name = str(manifest["name"])
            module = {"module": name}
            record = modules.get(name) or await api.call(
                "/modules/register", {"manifest": manifest}
            )
            if record["state"] == "registered":
                record = await api.call("/modules/available", module)
            if record["state"] == "available":
                record = await api.call("/modules/install", module)
            if record["state"] == "installed":
                await api.call(
                    "/modules/consent/grant",
                    {**module, "permissions": [item["key"] for item in manifest["permissions"]]},
                )
                await api.call("/modules/enable", module)
            elif record["state"] != "enabled":
                raise RuntimeError(f"Practice module {name} is unavailable.")

        company = next(
            row
            for row in await api.call("/companies")
            if row["name"] == "Local Development Company"
        )
        company_id = company["id"]
        planned_day = (date.today() + timedelta(days=7)).isoformat()
        van = await api.ensure(
            "/fleet/vehicles",
            {"plate": "10-PR-125"},
            name="Practice · Delivery van",
            driver="Practice · Aylin",
            next_service_on=planned_day,
        )
        if van["kilometers"] is None:
            await api.call(f"/fleet/vehicles/{van['id']}/odometer", {"kilometers": 12000})
        await api.ensure(
            f"/fleet/vehicles/{van['id']}/services",
            {"description": "Practice · Oil and filter change"},
            serviced_on=(date.today() - timedelta(days=7)).isoformat(),
            notes="Replaced the engine oil and oil filter.",
            provider="Practice · Caspian Garage",
            kilometers=11750,
            cost="85.50",
            currency="AZN",
        )
        retired = await api.ensure(
            "/fleet/vehicles?state=all",
            {"plate": "10-PR-127"},
            name="Practice · Retired pickup",
        )
        if retired["archived_at"] is None:
            await api.ensure(
                f"/fleet/vehicles/{retired['id']}/services",
                {"description": "Practice · Final inspection"},
                serviced_on=(date.today() - timedelta(days=30)).isoformat(),
                notes="Inspection before retirement.",
            )
            response = await client.patch(
                f"/api/v1/fleet/vehicles/{retired['id']}/archive",
                json={"archived": True},
            )
            response.raise_for_status()
        printer = await api.ensure(
            "/maintenance/equipment",
            {"name": "Practice · Packing printer"},
            location="Dispatch bench",
        )
        printer_jam = await api.ensure(
            "/maintenance/requests",
            {"equipment_id": printer["id"], "title": "Practice · Printer jams"},
            priority="urgent",
            notes="Paper jams after the first label.",
        )
        if printer_jam["scheduled_on"] is None:
            response = await client.patch(
                f"/api/v1/maintenance/requests/{printer_jam['id']}/schedule",
                json={"expected_scheduled_on": None, "scheduled_on": planned_day},
            )
            response.raise_for_status()
        repair = await api.ensure(
            "/maintenance/requests",
            {"equipment_id": printer["id"], "title": "Practice · Printer rollers replaced"},
            notes="Replaced and tested the feed rollers.",
        )
        await api.ensure(
            "/maintenance/requests",
            {"equipment_id": printer["id"], "title": "Practice · Clean the feed rollers"},
            maintenance_type="preventive",
            scheduled_on=(date.today() + timedelta(days=14)).isoformat(),
            notes="Wipe the rollers and print a test label.",
        )
        retired_drill = await api.ensure(
            "/maintenance/equipment?state=all",
            {"name": "Practice · Retired drill"},
            location="Workshop",
        )
        repairs = [repair]
        if retired_drill["archived_at"] is None:
            repairs.append(
                await api.ensure(
                    "/maintenance/requests",
                    {
                        "equipment_id": retired_drill["id"],
                        "title": "Practice · Drill switch replaced",
                    },
                    notes="Tested the switch before retiring the drill.",
                )
            )
        for sample in repairs:
            for expected, next_status in (("reported", "in_progress"), ("in_progress", "repaired")):
                if sample["status"] == expected:
                    response = await client.patch(
                        f"/api/v1/maintenance/requests/{sample['id']}/status",
                        json={
                            "expected_status": expected,
                            "status": next_status,
                            "expected_version": sample["status_version"],
                        },
                    )
                    response.raise_for_status()
                    sample = response.json()
        if retired_drill["archived_at"] is None:
            response = await client.patch(
                f"/api/v1/maintenance/equipment/{retired_drill['id']}/archive",
                json={"archived": True},
            )
            response.raise_for_status()
        customer = await api.ensure(
            "/foundation/parties",
            {"name": "Practice · Seaside Bookshop"},
            party_kind="organization",
        )
        await api.ensure(
            "/crm/deals",
            {"title": "Practice · Bookshop restock", "party_id": customer["id"]},
            currency="AZN",
            expected_value="120",
        )
        project = await api.ensure(
            "/projects/projects",
            {"name": "Practice · Bookshop launch"},
            customer_party_id=customer["id"],
        )
        me = await api.call("/auth/me")
        for title in ("Check warehouse stock", "Send the bookshop quotation"):
            await api.ensure(
                "/projects/tasks",
                {"project_id": project["id"], "title": title},
                assignee_user_id=me["user_id"],
                due_date=(date.today() + timedelta(days=3)).isoformat(),
            )

        branch = await api.ensure(
            "/branches", {"name": "Practice warehouse branch", "company_id": company_id}
        )
        await api.call("/foundation/units", {"code": "each", "dimension": "count"})
        warehouse = await api.ensure(
            "/inventory/warehouses",
            {"code": "PRACTICE-MAIN"},
            name="Practice · Main warehouse",
            branch_id=branch["id"],
            company_id=company_id,
        )
        product = await api.ensure(
            "/inventory/products",
            {"code": "PRACTICE-NOTE"},
            name="Practice · Notebook",
            unit_of_measure="each",
        )
        if not await api.call("/inventory/receipts"):
            await api.call(
                "/inventory/receipts",
                {
                    "warehouse_id": warehouse["id"],
                    "lines": [{"product_id": product["id"], "quantity": "12"}],
                },
            )
        supplier = await api.ensure(
            "/purchase/vendors",
            {"org_name": "Practice · Paper Supply"},
            vendor_code="PRACTICE-PAPER",
        )
        line = {
            "product_code": product["code"],
            "unit_of_measure": "each",
            "quantity": "5",
            "unit_price": "4",
        }
        await api.ensure(
            "/purchase/orders",
            {"vendor_party_id": supplier["party_id"], "company_id": company_id},
            currency="AZN",
            lines=[line],
        )
        await api.ensure(
            "/purchase/rfqs",
            {"vendor_party_id": supplier["party_id"]},
            currency="AZN",
            lines=[{**line, "unit_price": None}],
        )
        await api.ensure(
            "/sales/quotes",
            {"party_id": customer["id"]},
            currency="AZN",
            lines=[{**line, "quantity": "2", "unit_price": "8"}],
        )

        account_ids = []
        for code, name, kind, normal in (
            ("100", "Practice cash", "ASSET", "DEBIT"),
            ("400", "Practice sales", "REVENUE", "CREDIT"),
        ):
            account = await api.ensure(
                "/accounting/accounts",
                {"account_code": code},
                company_id=company_id,
                account_name=name,
                account_class=int(code[0]),
                account_type=kind,
                normal_balance=normal,
                currency="AZN",
            )
            account_ids.append(account["id"])
        journal = await api.ensure(
            "/accounting/journals",
            {"journal_code": "PRAC"},
            company_id=company_id,
            journal_name="Practice general",
            journal_type="GENERAL",
        )
        today = date.today()
        bounds = {"start_date": f"{today.year}-01-01", "end_date": f"{today.year}-12-31"}
        year = await api.ensure(
            "/accounting/fiscal-years",
            {"year_name": f"Practice {today.year}"},
            company_id=company_id,
            **bounds,
        )
        period = await api.ensure(
            "/accounting/fiscal-periods",
            {"period_name": f"Practice {today.year}"},
            company_id=company_id,
            fiscal_year_id=year["id"],
            period_number=1,
            **bounds,
        )
        for memo in ("Practice · Cash sale to review", "Practice · Posted cash sale"):
            entry = await api.ensure(
                "/accounting/entries",
                {"memo": memo},
                company_id=company_id,
                journal_id=journal["id"],
                period_id=period["id"],
                entry_date=today.isoformat(),
                lines=[
                    {
                        "account_id": account_id,
                        "line_number": index,
                        "currency": "AZN",
                        "amount_currency": "16",
                        amount_field: "16",
                    }
                    for index, (account_id, amount_field) in enumerate(
                        zip(account_ids, ("debit_amount", "credit_amount"), strict=True), 1
                    )
                ],
            )
        reviewer = await api.ensure(
            "/users",
            {"email": "reviewer@practice.local"},
            display_name="Practice Reviewer",
            password=reviewer_password,
        )
        role = await api.ensure(
            "/users/roles",
            {"name": "Practice accounting reviewer"},
            permissions=["corebase.accounting.entries.read", "corebase.accounting.entries.post"],
        )
        if not any(
            row["id"] == role["id"] for row in await api.call(f"/users/{reviewer['id']}/roles")
        ):
            await api.call(
                "/users/roles/assign", {"user_id": reviewer["id"], "role_id": role["id"]}
            )
        if entry["status"] == "DRAFT":
            await api.call("/auth/logout", {})
            await api.call(
                "/auth/login",
                {
                    "tenant_slug": config.workspace,
                    "email": reviewer["email"],
                    "password": reviewer_password,
                },
            )
            key = uuid5(NAMESPACE_URL, f"corebase-practice:{entry['id']}:post")
            response = await client.post(
                f"/api/v1/accounting/entries/{entry['id']}/post",
                json={},
                headers={"Idempotency-Key": str(key)},
            )
            if response.is_error:
                raise RuntimeError(f"Practice journal posting failed ({response.status_code}).")
        await api.call("/auth/logout", {})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a separate CoreBase practice workspace")
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--database-port", type=int, default=55447)
    parser.add_argument("--state-dir", type=Path, default=Path(".data/practice"))
    args = parser.parse_args()
    settings = get_settings()
    if settings.env == "production":
        parser.error("Practice data is available only in a local development workspace.")
    if not (Path(settings.web_client_dir) / "index.html").is_file():
        parser.error("Build the web client first with npm run build:web.")
    state = args.state_dir.resolve()
    config = initialize(state, args.database_port)
    os.environ["COREBASE_MODULES"] = json.dumps(MODULES)
    get_settings.cache_clear()
    login_path = state / "practice-login.json"
    login = json.loads(login_path.read_text(encoding="utf-8")) if login_path.exists() else {}
    reviewer_password = login.get("reviewer_password") or "Practice-" + secrets.token_urlsafe(15)
    login_path.write_text(
        json.dumps(
            {
                "url": f"http://127.0.0.1:{args.port}/app/",
                "workspace": config.workspace,
                "email": config.email,
                "password": config.password,
                "reviewer_email": "reviewer@practice.local",
                "reviewer_password": reviewer_password,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if os.name != "nt":
        login_path.chmod(0o600)
    marker = state / "practice-ready"
    if not marker.exists():

        async def setup() -> None:
            try:
                await seed_practice(config, reviewer_password)
            finally:
                await dispose_engines()

        asyncio.run(setup(), loop_factory=loop_factory)
        marker.touch()
    print(f"Practice workspace sign-in details: {login_path}")
    serve("127.0.0.1", args.port)


if __name__ == "__main__":
    main()
