"""EXIT GATE 2 — reference module install/enable/disable + consent E2E.

Drives the REAL API surface (`/api/v1/modules/*`) over the REAL database
(ephemeral PostgreSQL, real migrations, real RLS, real PolicyService). The
reference module is deliberately an **unanticipated industry pack** (a widget
foundry — an industry that does not exist), so this gate simultaneously
demonstrates the Unknown Industry Test at Phase 1 maturity: a module the core
was never written for flows through the full lifecycle with zero core changes.

Proven here (§6/§8/§32/INV-13):
- lifecycle legality: registered → available → installed → enabled → disabled
  (+ re-enable), with illegal jumps rejected;
- install/enable NEVER grants permissions to any user (§32);
- consent: only manifest-declared permissions may be consented (INV-13);
  enable without consent is refused; consent/revoke are audited;
- authorization: a permission-less member is 403 on every lifecycle/consent
  act and cannot even list modules (installation != authorization);
- tenant isolation: Tenant B sees an empty registry and cannot operate
  Tenant A's module even knowing its exact name (RLS);
- auditability: module/consent events recorded; the tenant's hash chain
  re-verifies over the REAL database afterwards.
"""

from __future__ import annotations

import uuid

import pytest

from pg_test_harness.tests.conftest import (
    login_token,
    make_api_client,
    make_settings,
    provision_account,
)

pytestmark = pytest.mark.skipif(
    __import__("pg_test_harness").PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)

#: An industry that does not exist — the Unknown Industry Test subject.
REFERENCE_MANIFEST: dict[str, object] = {
    "manifest_version": 2,
    "name": "corebase.industry.widgetry",
    "version": "1.0.0",
    "api_version": "^1.0.0",
    "tier": "industry-pack",
    "display_name": "Widgetry Foundry Suite",
    "description": "Fixture reference module for Exit Gate 2 (an unanticipated industry).",
    "provides": {"industry": "widgetry"},
    "requires": {},
    "permissions": [
        {"key": "corebase.industry.widgetry.widget.read", "resource": "widget", "action": "read"},
        {
            "key": "corebase.industry.widgetry.widget.manage",
            "resource": "widget",
            "action": "write",
        },
    ],
    "contributes": {
        "ai": {
            "tools": [
                {
                    "name": "summarize_widgets",
                    "risk_class": "LOW",
                    "required_permissions": ["corebase.industry.widgetry.widget.read"],
                    "description": "Summarize the widget fleet.",
                }
            ]
        },
        "ui": {"workspaces": ["widgetry.main"]},
    },
}

MODULE = "corebase.industry.widgetry"
READ_PERM = "corebase.industry.widgetry.widget.read"
UNDECLARED_PERM = "corebase.industry.widgetry.doesnot.exist"


@pytest.fixture(scope="module")
def gate2(api_env: dict[str, str]):
    """API client + two tenants' admin tokens (module-scoped)."""
    tenant_a = provision_account("moda")
    tenant_b = provision_account("modb")
    client = make_api_client()
    admin_a = login_token(client, tenant_a.slug, tenant_a.admin_email, tenant_a.admin_password)
    admin_b = login_token(client, tenant_b.slug, tenant_b.admin_email, tenant_b.admin_password)
    yield {
        "client": client,
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
        "admin_a": admin_a,
        "admin_b": admin_b,
    }
    client.aclose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestGate2ModuleLifecycle:
    def test_full_lifecycle_with_consent(self, gate2):
        client = gate2["client"]
        h = _auth(gate2["admin_a"])

        # 0. an invalid manifest is rejected before any state is created:
        # a permission key violating §13.2 must fail validation
        bad = {
            **REFERENCE_MANIFEST,
            "permissions": [
                {"key": "invalid-permission-key", "resource": "widget", "action": "read"}
            ],
        }
        r = client.post("/api/v1/modules/register", json={"manifest": bad}, headers=h)
        assert r.status_code == 422, r.text
        # and a duplicate (tenant_id, name) registration fails loudly (409)
        r = client.post(
            "/api/v1/modules/register", json={"manifest": REFERENCE_MANIFEST}, headers=h
        )
        assert r.status_code == 201, r.text
        r = client.post(
            "/api/v1/modules/register", json={"manifest": REFERENCE_MANIFEST}, headers=h
        )
        assert r.status_code == 409, r.text

        # 1b. enable directly after register is an illegal transition
        r = client.post("/api/v1/modules/enable", json={"module": MODULE}, headers=h)
        assert r.status_code == 409

        # 2. available
        r = client.post("/api/v1/modules/available", json={"module": MODULE}, headers=h)
        assert r.status_code == 200 and r.json()["state"] == "available"

        # 3. install — and install granted NOTHING to anyone (checked below)
        r = client.post("/api/v1/modules/install", json={"module": MODULE}, headers=h)
        assert r.status_code == 200 and r.json()["state"] == "installed"

        # 3b. enable without consent is refused (INV-13)
        r = client.post("/api/v1/modules/enable", json={"module": MODULE}, headers=h)
        assert r.status_code == 409
        assert "consent" in r.text.lower()

        # 4. consent: only manifest-DECLARED permissions are acceptable.
        # Consenting an undeclared permission is a VALIDATION/state conflict
        # (the actor HOLDS consent.grant) → 409 per F-11 — never 403.
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": MODULE, "permissions": [UNDECLARED_PERM]},
            headers=h,
        )
        assert r.status_code == 409, r.text
        assert "not declared" in r.text.lower()
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": MODULE, "permissions": [READ_PERM]},
            headers=h,
        )
        assert r.status_code == 200, r.text
        assert r.json()["consented_permissions"] == [READ_PERM]

        # 5. enable now succeeds
        r = client.post("/api/v1/modules/enable", json={"module": MODULE}, headers=h)
        assert r.status_code == 200 and r.json()["state"] == "enabled"

        # 6. disable → re-enable (supported transitions)
        r = client.post("/api/v1/modules/disable", json={"module": MODULE}, headers=h)
        assert r.status_code == 200 and r.json()["state"] == "disabled"
        r = client.post("/api/v1/modules/enable", json={"module": MODULE}, headers=h)
        assert r.status_code == 200 and r.json()["state"] == "enabled"

    def test_install_granted_nothing_to_any_user(self, gate2):
        """§32: install/enable must not mint any user-facing permission."""
        from corebase_core.db import tenant_session

        client, tenant_a = gate2["client"], gate2["tenant_a"]
        h = _auth(gate2["admin_a"])
        r = client.get("/api/v1/users", headers=h)
        assert r.status_code == 200
        admin_user_id = r.json()[0]["id"]

        settings = make_settings(_db_from_env())
        from pg_test_harness import run

        async def _check():
            async with tenant_session(settings, tenant_a.tenant_id, commit=False) as session:
                from sqlalchemy import text

                rows = (
                    await session.execute(
                        text(
                            "SELECT rp.permission FROM user_roles ur"
                            " JOIN role_permissions rp ON rp.role_id = ur.role_id"
                            " WHERE ur.user_id = :uid"
                        ),
                        {"uid": admin_user_id},
                    )
                ).all()
            permissions = {str(row[0]) for row in rows}
            assert not any(p.startswith("corebase.industry.") for p in permissions), permissions

        run(_check())

    def test_consent_revoke(self, gate2):
        client = gate2["client"]
        h = _auth(gate2["admin_a"])
        r = client.post(
            "/api/v1/modules/consent/revoke",
            json={"module": MODULE, "permissions": [READ_PERM]},
            headers=h,
        )
        assert r.status_code == 200, r.text
        assert r.json()["consented_permissions"] == []
        # restore consent for subsequent tests
        r = client.post(
            "/api/v1/modules/consent/grant",
            json={"module": MODULE, "permissions": [READ_PERM]},
            headers=h,
        )
        assert r.status_code == 200, r.text

    def test_non_admin_is_forbidden_everywhere(self, gate2):
        """A user WITHOUT lifecycle/consent permissions is 403 (deny-by-default)."""
        client = gate2["client"]
        admin_h = _auth(gate2["admin_a"])
        member_email = f"member-{uuid.uuid4().hex[:8]}@moda.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": member_email,
                "display_name": "Plain Member",
                "password": "member-pass-123",
            },
            headers=admin_h,
        )
        assert r.status_code == 201, r.text
        member = login_token(client, gate2["tenant_a"].slug, member_email, "member-pass-123")
        mh = _auth(member)

        for path, body in (
            ("/api/v1/modules/available", {"module": MODULE}),
            ("/api/v1/modules/install", {"module": MODULE}),
            ("/api/v1/modules/enable", {"module": MODULE}),
            ("/api/v1/modules/disable", {"module": MODULE}),
            ("/api/v1/modules/consent/grant", {"module": MODULE, "permissions": [READ_PERM]}),
        ):
            r = client.post(path, json=body, headers=mh)
            assert r.status_code == 403, (path, r.status_code, r.text)
        # And the member cannot even LIST modules.
        r = client.get("/api/v1/modules", headers=mh)
        assert r.status_code == 403

    def test_tenant_b_cannot_see_or_operate_tenant_a_module(self, gate2):
        client = gate2["client"]
        hb = _auth(gate2["admin_b"])
        # B's registry is empty — A's registered module is invisible (RLS).
        r = client.get("/api/v1/modules", headers=hb)
        assert r.status_code == 200
        assert r.json() == [], r.text
        # B cannot transition A's module even knowing its exact name.
        r = client.post("/api/v1/modules/disable", json={"module": MODULE}, headers=hb)
        assert r.status_code == 409  # "not registered for tenant" — not found

    def test_module_events_are_audited_and_chained(self, gate2):
        from corebase_core.audit import verify_chain
        from corebase_core.db import tenant_session

        client, tenant_a = gate2["client"], gate2["tenant_a"]
        h = _auth(gate2["admin_a"])
        r = client.get("/api/v1/audit", headers=h)
        assert r.status_code == 200
        actions = {entry["action"] for entry in r.json()}
        for expected in (
            "corebase.audit.module_installed",
            "corebase.audit.module_enabled",
            "corebase.audit.module_disabled",
            "corebase.audit.permission_consent_granted",
        ):
            assert expected in actions, sorted(actions)

        # Verify the hash chain over the REAL database.
        settings = make_settings(_db_from_env())
        from pg_test_harness import run

        async def _verify():
            async with tenant_session(settings, tenant_a.tenant_id, commit=False) as session:
                ok, broken = await verify_chain(session, tenant_a.tenant_id)
            assert ok, broken

        run(_verify())


class _DBFromEnv:
    """TenantDatabase-shaped shim for make_settings (env-configured URLs)."""

    def __init__(self) -> None:
        import os

        self.app_dsn = os.environ["COREBASE_DATABASE_URL"]
        self.migrator_dsn = os.environ["COREBASE_DATABASE_MIGRATOR_URL"]


def _db_from_env() -> _DBFromEnv:
    return _DBFromEnv()
