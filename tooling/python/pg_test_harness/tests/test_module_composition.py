"""Production composition: standalone modules, consent, isolation and disabling.

Runs against the real database and real session, role and module APIs.
"""

from typing import Any

import pytest

from corebase_application import MODULE_NAMES, create_application
from pg_test_harness import PG_BIN
from pg_test_harness.tests.conftest import (
    SyncApi,
    login_token,
    provision_account,
    run_coro,
    seed_user,
)

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL binaries required")


def _client(modules: list[str]) -> SyncApi:
    async def build() -> Any:
        from httpx import ASGITransport, AsyncClient

        return AsyncClient(
            transport=ASGITransport(app=create_application(modules)), base_url="http://testserver"
        )

    return SyncApi(run_coro(build()))


def _manifest(name: str) -> dict[str, Any]:
    from corebase_accounting_core import ACCOUNTING_MANIFEST
    from corebase_crm import CRM_MANIFEST
    from corebase_fleet import FLEET_MANIFEST
    from corebase_helpdesk import HELPDESK_MANIFEST
    from corebase_inventory import INVENTORY_MANIFEST
    from corebase_maintenance import MAINTENANCE_MANIFEST
    from corebase_projects import PROJECTS_MANIFEST
    from corebase_purchase import PURCHASE_MANIFEST
    from corebase_sales import SALES_MANIFEST

    return {
        "crm": CRM_MANIFEST,
        "sales": SALES_MANIFEST,
        "purchase": PURCHASE_MANIFEST,
        "inventory": INVENTORY_MANIFEST,
        "helpdesk": HELPDESK_MANIFEST,
        "accounting": ACCOUNTING_MANIFEST,
        "projects": PROJECTS_MANIFEST,
        "maintenance": MAINTENANCE_MANIFEST,
        "fleet": FLEET_MANIFEST,
    }[name]


def activate(client: SyncApi, token: str, name: str) -> list[str]:
    manifest = _manifest(name)
    permissions = [p["key"] for p in manifest["permissions"]]
    for action, body in (
        ("register", {"manifest": manifest}),
        ("available", {"module": manifest["name"]}),
        ("install", {"module": manifest["name"]}),
        ("consent/grant", {"module": manifest["name"], "permissions": permissions}),
        ("enable", {"module": manifest["name"]}),
    ):
        response = client.post(
            f"/api/v1/modules/{action}", json=body, headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code in (200, 201), response.text
    return permissions


ENDPOINTS = {
    "crm": "/contacts",
    "sales": "/orders",
    "purchase": "/orders",
    "inventory": "/products",
    "helpdesk": "/tickets",
    "accounting": "/accounts",
    "projects": "/projects",
    "maintenance": "/equipment",
    "fleet": "/vehicles",
}


@pytest.mark.parametrize("name", MODULE_NAMES)
def test_standalone_module_lifecycle_cannot_be_bypassed(name):
    tenant = provision_account(f"solo{name}")
    client = _client([name])
    path = f"/api/v1/{name}{ENDPOINTS[name]}"
    try:
        assert client.get(path).status_code == 401
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        assert client.get(path, headers=auth).status_code == 403
        permissions = activate(client, token, name)
        assert client.get(path, headers=auth).status_code == 200

        # An independent tenant cannot borrow this tenant's activation.
        other = provision_account(f"other{name}")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        assert (
            client.get(path, headers={"Authorization": f"Bearer {other_token}"}).status_code == 403
        )

        # Permission consent is a scope ceiling, never an implicit role grant.
        seed_user(
            tenant.tenant_id,
            email="member@example.test",
            password="correct-horse-1",
            display_name="Member",
        )
        member = login_token(client, tenant.slug, "member@example.test", "correct-horse-1")
        assert client.get(path, headers={"Authorization": f"Bearer {member}"}).status_code == 403

        # Removing consent takes effect immediately, without logging in again.
        body = {"module": f"corebase.{name}", "permissions": permissions}
        assert (
            client.post("/api/v1/modules/consent/revoke", json=body, headers=auth).status_code
            == 200
        )
        assert client.get(path, headers=auth).status_code == 403
        assert (
            client.post("/api/v1/modules/consent/grant", json=body, headers=auth).status_code == 200
        )
        assert client.get(path, headers=auth).status_code == 200
        assert (
            client.post(
                "/api/v1/modules/disable", json={"module": f"corebase.{name}"}, headers=auth
            ).status_code
            == 200
        )
        assert client.get(path, headers=auth).status_code == 403
        assert client.get("/api/v1/auth/me", headers=auth).status_code == 200
    finally:
        client.aclose()


def test_combined_modules_can_be_disabled_independently():
    tenant = provision_account("puzzle")
    client = _client(["sales", "inventory"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        activate(client, token, "sales")
        activate(client, token, "inventory")
        assert (
            client.post(
                "/api/v1/modules/disable", json={"module": "corebase.sales"}, headers=auth
            ).status_code
            == 200
        )
        assert client.get("/api/v1/sales/orders", headers=auth).status_code == 403
        assert client.get("/api/v1/inventory/products", headers=auth).status_code == 200
        assert client.get("/api/v1/purchase/orders", headers=auth).status_code == 404
    finally:
        client.aclose()


def test_browser_workspace_scope_tracks_real_activation_and_revocation():
    tenant = provision_account("browserScope")
    client = _client(["crm", "helpdesk"])
    try:
        token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
        auth = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/workspace", headers=auth).json()["modules"] == []
        activate(client, token, "crm")
        scope = client.get("/api/v1/workspace", headers=auth).json()
        assert scope["modules"] == ["crm"]
        assert "corebase.crm.contact.read" in scope["permissions"]
        assert not any(p.startswith("corebase.helpdesk.") for p in scope["permissions"])
        assert (
            client.post(
                "/api/v1/modules/disable", json={"module": "corebase.crm"}, headers=auth
            ).status_code
            == 200
        )
        scope = client.get("/api/v1/workspace", headers=auth).json()
        assert scope["modules"] == []
        assert not any(p.startswith("corebase.crm.") for p in scope["permissions"])
    finally:
        client.aclose()


def test_module_web_page_is_permission_checked_and_escapes_display_names():
    import re

    tenant = provision_account("simpleui")
    client = _client(["sales"])
    try:
        # Browser login retains the session cookie for HTML pages.
        response = client.post(
            "/login",
            data={
                "tenant_slug": tenant.slug,
                "email": tenant.admin_email,
                "password": tenant.admin_password,
            },
        )
        assert response.status_code == 303
        page = client.get("/")
        assert page.status_code == 200
        assert 'href="#"' not in page.text
        assert "Phase 1" not in page.text
        page = client.get("/modules-ui")
        assert page.status_code == 200
        assert "No modules have been set up" in page.text
        assert client.get("/users-ui?limit=0").status_code == 422
        assert client.get("/users-ui?offset=-1").status_code == 422

        # Web user creation must enforce the same upper bounds as the API.
        match = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
        assert match is not None
        token = match.group(1)
        # Opening another page must leave a previously opened form usable.
        assert client.get("/users-ui").status_code == 200
        response = client.post(
            "/users-ui/create",
            data={
                "csrf_token": token,
                "email": "oversize@example.test",
                "display_name": "x" * 201,
                "password": "correct-horse-1",
            },
        )
        assert response.status_code == 303
        assert "oversize@example.test" not in client.get("/users-ui").text
        response = client.post(
            "/users-ui/create",
            data={
                "csrf_token": token,
                "email": "valid@example.test",
                "display_name": "Valid",
                "password": "correct-horse-1",
            },
        )
        assert response.status_code == 303
        assert "valid@example.test" in client.get("/users-ui").text
        manifest = {**_manifest("sales"), "display_name": "<script>example</script>"}
        assert (
            client.post("/api/v1/modules/register", json={"manifest": manifest}).status_code == 201
        )
        page = client.get("/modules-ui")
        assert "&lt;script&gt;example&lt;/script&gt;" in page.text
        assert "<script>example</script>" not in page.text
        localized = client.get("/modules-ui?lang=az")
        assert '<html lang="az">' in localized.text
        assert "Modullarınız" in localized.text  # noqa: RUF001
        assert "&lt;script&gt;example&lt;/script&gt;" in localized.text
        assert "İstifadəçilər" in client.get("/users-ui").text
        assert '<html lang="en">' in client.get("/modules-ui?lang=en").text

        seed_user(
            tenant.tenant_id,
            email="limited@example.test",
            password="correct-horse-1",
            display_name="Limited",
        )
        assert (
            client.post(
                "/login",
                data={
                    "tenant_slug": tenant.slug,
                    "email": "limited@example.test",
                    "password": "correct-horse-1",
                },
            ).status_code
            == 303
        )
        assert client.get("/modules-ui").status_code == 403
    finally:
        client.aclose()
