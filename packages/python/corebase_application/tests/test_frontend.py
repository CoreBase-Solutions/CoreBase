"""Frontend static serving and scope response; no database mock is needed for assets."""

import asyncio
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from corebase_application import create_application
from corebase_contracts import Actor
from corebase_core import PolicyService
from corebase_core.api.security import get_policy
from corebase_core.settings import get_settings


def request(app, path):
    async def fetch():
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.get(path)

    return asyncio.run(fetch())


def test_spa_deep_links_and_assets_are_served_without_exposing_arbitrary_files(
    tmp_path, monkeypatch
):
    (tmp_path / "index.html").write_text("<h1>CoreBase browser client</h1>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/client.js").write_text("export const ready = true;")
    monkeypatch.setenv("COREBASE_WEB_CLIENT_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        app = create_application([])
        page = request(app, "/app/crm/Contacts")
        assert page.status_code == 200
        assert page.text == "<h1>CoreBase browser client</h1>"
        assert page.headers["cache-control"] == "no-store"
        assert request(app, "/app/assets/client.js").status_code == 200
        assert request(app, "/app/assets/missing.js").status_code == 404
        assert request(app, "/api/v1/workspace").status_code == 401
        assert request(app, "/api/v1/sales/orders").status_code == 404
    finally:
        get_settings.cache_clear()


def test_workspace_is_effective_scope_not_a_purchase_or_permission_grant():
    app = create_application(["crm", "helpdesk"])
    read = "corebase.crm.contact.read"
    policy = PolicyService(
        actor=Actor(type="user", id="example"),
        tenant_id=uuid4(),
        permissions=frozenset({read}),
        active_modules=frozenset({"corebase.crm", "corebase.helpdesk"}),
        module_permissions={"corebase.crm": frozenset({read}), "corebase.helpdesk": frozenset()},
    )
    app.dependency_overrides[get_policy] = lambda: policy
    result = request(app, "/api/v1/workspace")
    assert result.status_code == 200
    assert result.json() == {"modules": ["crm"], "permissions": [read]}


def test_api_only_deployment_does_not_require_a_browser_build(tmp_path, monkeypatch):
    monkeypatch.setenv("COREBASE_WEB_CLIENT_DIR", str(tmp_path / "not-built"))
    get_settings.cache_clear()
    try:
        app = create_application([])
        assert request(app, "/api/v1/health").status_code == 200
        assert request(app, "/app/").status_code == 404
    finally:
        get_settings.cache_clear()


def test_workspace_exposes_shared_management_only_when_explicitly_granted():
    app = create_application([])
    granted = {"corebase.foundation.parties.manage", "corebase.tenancy.manage"}
    policy = PolicyService(
        actor=Actor(type="user", id="operator"), tenant_id=uuid4(), permissions=frozenset(granted)
    )
    app.dependency_overrides[get_policy] = lambda: policy
    result = request(app, "/api/v1/workspace")
    assert result.status_code == 200
    assert set(result.json()["permissions"]) == granted
    assert result.json()["modules"] == []


@pytest.mark.parametrize(
    "granted",
    [set(), {"corebase.approvals.read"}, {"corebase.approvals.read", "corebase.approvals.request"}],
)
def test_workspace_exposes_only_effective_approval_permissions(granted):
    app = create_application([])
    policy = PolicyService(
        actor=Actor(type="user", id="approver"), tenant_id=uuid4(), permissions=frozenset(granted)
    )
    app.dependency_overrides[get_policy] = lambda: policy
    assert request(app, "/api/v1/workspace").json() == {
        "modules": [],
        "permissions": sorted(granted),
    }


@pytest.mark.parametrize("granted", [set(), {"corebase.foundation.units.manage"}])
def test_workspace_exposes_unit_setup_only_when_granted(granted):
    app = create_application(["inventory"])
    policy = PolicyService(
        actor=Actor(type="user", id="stock-operator"),
        tenant_id=uuid4(),
        permissions=frozenset(granted),
    )
    app.dependency_overrides[get_policy] = lambda: policy
    assert request(app, "/api/v1/workspace").json() == {
        "modules": [],
        "permissions": sorted(granted),
    }
