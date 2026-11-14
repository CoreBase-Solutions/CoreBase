"""EXIT GATE 3 — approvals primitive demonstrated through the API (§57).

Drives the REAL `/api/v1/approvals` surface over the REAL database. Proven:
- any authenticated tenant member may REQUEST; the request names the permission
  required to decide it;
- separation of duties: the requester cannot decide their own request (409);
- decisions are authorization-checked through PolicyService: a decider holding
  `approvals.decide` but NOT the requested permission is refused with 403 —
  an authorization denial is NEVER a lifecycle conflict (F-11) and approvals
  never bypass PolicyService;
- terminal states are final: re-decide is 409; requester cancel is supported;
- tenant isolation: Tenant B cannot list or decide Tenant A's requests (RLS);
- unauthenticated access is 401;
- every decision is audited and the tenant's hash chain re-verifies.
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


@pytest.fixture(scope="module")
def gate3(api_env: dict[str, str]):
    """API client, tenant A (admin + co-admin), tenant B admin."""
    tenant_a = provision_account("appa")
    tenant_b = provision_account("appb")
    client = make_api_client()
    admin_a = login_token(client, tenant_a.slug, tenant_a.admin_email, tenant_a.admin_password)
    admin_b = login_token(client, tenant_b.slug, tenant_b.admin_email, tenant_b.admin_password)

    # Co-admin in tenant A: created through the REAL users API (explicit,
    # audited, permission-checked role assignment — nothing auto-granted).
    co_email = f"co-{uuid.uuid4().hex[:8]}@appa.test"
    r = client.post(
        "/api/v1/users",
        json={
            "email": co_email,
            "display_name": "Co Admin",
            "password": "co-admin-pass-1",
            "tenant_admin": True,
        },
        headers={"Authorization": f"Bearer {admin_a}"},
    )
    assert r.status_code == 201, r.text
    co_admin = login_token(client, tenant_a.slug, co_email, "co-admin-pass-1")

    yield {
        "client": client,
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
        "admin_a": admin_a,
        "co_admin": co_admin,
        "admin_b": admin_b,
        "co_email": co_email,
    }
    client.aclose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _request_body(permission: str) -> dict[str, object]:
    return {
        "subject_type": "widgetry.export",
        "subject_id": f"export-{uuid.uuid4().hex[:8]}",
        "permission": permission,
        "payload": {"rows": 42},
    }


class TestGate3ApprovalsApi:
    def test_request_decide_happy_path(self, gate3):
        client = gate3["client"]
        admin_h = _auth(gate3["admin_a"])
        co_h = _auth(gate3["co_admin"])

        # 1. requester creates a pending request (201)
        r = client.post(
            "/api/v1/approvals", json=_request_body("corebase.approvals.decide"), headers=admin_h
        )
        assert r.status_code == 201, r.text
        approval = r.json()
        assert approval["status"] == "pending"
        assert approval["decided_by"] is None
        request_id = approval["id"]

        # 2. SoD: the requester cannot decide their own request
        r = client.post(
            f"/api/v1/approvals/{request_id}/decision",
            json={"approve": True, "note": "self-approve attempt"},
            headers=admin_h,
        )
        assert r.status_code == 409, r.text
        assert "separation of duties" in r.text.lower()

        # 3. co-admin (same tenant, has the demanded permission) approves
        r = client.post(
            f"/api/v1/approvals/{request_id}/decision",
            json={"approve": True, "note": "fleet export approved"},
            headers=co_h,
        )
        assert r.status_code == 200, r.text
        decided = r.json()
        assert decided["status"] == "approved"
        assert decided["decided_by"] and decided["decided_at"] and decided["decision_note"]

        # 4. terminal: a second decision is refused
        r = client.post(
            f"/api/v1/approvals/{request_id}/decision",
            json={"approve": False},
            headers=co_h,
        )
        assert r.status_code == 409, r.text

    def test_requester_can_cancel_own_pending_request(self, gate3):
        client = gate3["client"]
        admin_h = _auth(gate3["admin_a"])
        co_h = _auth(gate3["co_admin"])

        r = client.post(
            "/api/v1/approvals", json=_request_body("corebase.approvals.decide"), headers=admin_h
        )
        assert r.status_code == 201, r.text
        request_id = r.json()["id"]

        # only the requester may cancel
        r = client.post(f"/api/v1/approvals/{request_id}/cancel", headers=co_h)
        assert r.status_code == 409, r.text
        # the requester cancels
        r = client.post(f"/api/v1/approvals/{request_id}/cancel", headers=admin_h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "cancelled"
        # cancelling again (no longer pending) fails
        r = client.post(f"/api/v1/approvals/{request_id}/cancel", headers=admin_h)
        assert r.status_code == 409, r.text

    def test_reject_path(self, gate3):
        client = gate3["client"]
        admin_h = _auth(gate3["admin_a"])
        co_h = _auth(gate3["co_admin"])
        r = client.post(
            "/api/v1/approvals", json=_request_body("corebase.approvals.decide"), headers=co_h
        )
        assert r.status_code == 201, r.text
        request_id = r.json()["id"]
        r = client.post(
            f"/api/v1/approvals/{request_id}/decision",
            json={"approve": False, "note": "not now"},
            headers=admin_h,
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "rejected"
        assert r.json()["decision_note"] == "not now"

    def test_decision_permission_is_demanded_from_decider(self, gate3):
        """Approvals never bypass PolicyService: the decider must hold the
        permission the REQUEST demands — not merely `approvals.decide`.
        The denial is an AUTHORIZATION failure → 403 (F-11), not 409."""
        client = gate3["client"]
        co_h = _auth(gate3["co_admin"])
        # Tenant admins hold NO module permission like `widgetry.widget.manage`
        # (consent records module scope; it does not authorize any user — §32).
        r = client.post(
            "/api/v1/approvals",
            json=_request_body("corebase.industry.widgetry.widget.manage"),
            headers=_auth(gate3["admin_a"]),
        )
        assert r.status_code == 201, r.text
        request_id = r.json()["id"]
        r = client.post(
            f"/api/v1/approvals/{request_id}/decision",
            json={"approve": True},
            headers=co_h,
        )
        assert r.status_code == 403, r.text
        assert "forbidden" in r.text.lower()

    def test_list_is_tenant_scoped(self, gate3):
        client = gate3["client"]
        # Tenant B sees an empty approval list — A's requests are invisible (RLS).
        r = client.get("/api/v1/approvals", headers=_auth(gate3["admin_b"]))
        assert r.status_code == 200
        assert r.json() == [], r.text
        # B cannot decide A's request even with the exact id.
        r = client.get("/api/v1/approvals", headers=_auth(gate3["admin_a"]))
        assert r.status_code == 200 and r.json(), r.text
        a_request_id = r.json()[0]["id"]
        r = client.post(
            f"/api/v1/approvals/{a_request_id}/decision",
            json={"approve": True},
            headers=_auth(gate3["admin_b"]),
        )
        assert r.status_code == 409, r.text

    def test_unauthenticated_requests_are_401(self, gate3):
        # A FRESH client (no session cookie jar) proves the 401 posture — the
        # module-scoped client legitimately carries login cookies.
        fresh = make_api_client()
        try:
            assert fresh.get("/api/v1/approvals").status_code == 401
            assert fresh.post("/api/v1/approvals", json=_request_body("p.x.y")).status_code == 401
            # A forged tenant header grants nothing (server derives context only).
            r = fresh.get(
                "/api/v1/approvals",
                headers={
                    "X-Tenant-Id": str(gate3["tenant_a"].tenant_id),
                    "Authorization": "Bearer not-a-real-token",
                },
            )
            assert r.status_code == 401, r.text
        finally:
            fresh.aclose()

    def test_cookie_session_authentication_works(self, gate3):
        """The httpOnly cookie path (web shell) authenticates like Bearer."""
        fresh = make_api_client()
        try:
            # Login sets the httpOnly cookie in the client's jar.
            r = fresh.post(
                "/api/v1/auth/login",
                json={
                    "tenant_slug": gate3["tenant_a"].slug,
                    "email": gate3["co_email"],
                    "password": "co-admin-pass-1",
                },
            )
            assert r.status_code == 200, r.text
            # No Bearer header — the cookie alone authenticates.
            r = fresh.get("/api/v1/auth/me")
            assert r.status_code == 200, r.text
            assert r.json()["email"] == gate3["co_email"]
        finally:
            fresh.aclose()

    def test_decisions_are_audited_and_chained(self, gate3):
        from corebase_core.audit import verify_chain
        from corebase_core.db import tenant_session

        client, tenant_a = gate3["client"], gate3["tenant_a"]
        r = client.get("/api/v1/audit", headers=_auth(gate3["admin_a"]))
        assert r.status_code == 200
        actions = {entry["action"] for entry in r.json()}
        assert "corebase.audit.approval_decided" in actions, sorted(actions)

        settings = make_settings(_DBFromEnv())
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
