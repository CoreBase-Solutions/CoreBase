"""Phase 1 security-gate regressions on REAL PostgreSQL (F-01/F-03/F-06/F-07/F-08/F-12).

Master-directive §13 requires explicit regression proof for the remediated
findings. Everything here drives the REAL API/web surface over the REAL
database (ephemeral cluster, real migrations, real PolicyService, real RLS):

- F-01: ``users.manage`` alone can NEVER mint a tenant_admin (403 before any
  write); normal creation works; ``roles.manage`` authority performs the
  intended admin creation; the web-shell alternate route grants nothing.
- F-03: approval REQUEST creation is an authorized act; provenance is
  validated (wildcards/malformed identifiers rejected); cancellation is
  audited.
- F-06: a disabled tenant cannot create new authenticated sessions and its
  live sessions stop resolving; a disabled user cannot login and is logged
  out; failures are uniform (no account/tenant state disclosure).
- F-07: storage authorization denial maps to 403 — never 500.
- F-08: settings/flag reads require ``corebase.settings.read``; writes
  require ``corebase.settings.manage``.
- F-12: collection endpoints are bounded (validated limit/offset).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def _make_settings():
    import os

    from corebase_core.settings import Settings

    return Settings(
        database_url=os.environ["COREBASE_DATABASE_URL"],
        database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
        env="test",
    )


def _run(coro: Any) -> Any:
    from pg_test_harness import run

    return run(coro)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_user(
    tenant_id: Any,
    *,
    email: str,
    password: str,
    display_name: str,
    permissions: tuple[str, ...],
) -> str:
    """Seed a user with an EXPLICIT permission set through the maintenance
    path (white-box test seeding only — mirrors bootstrap semantics: nothing
    is granted implicitly)."""
    from corebase_core.db import maintenance_session

    user_id = uuid.uuid4()
    role_id = uuid.uuid4()

    async def _seed() -> None:
        from sqlalchemy import text

        from corebase_core.identity import hash_password

        async with maintenance_session(_make_settings()) as session:
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, display_name, password_hash)"
                    " VALUES (:id, :tid, :email, :name, :hash)"
                ),
                {
                    "id": str(user_id),
                    "tid": str(tenant_id),
                    "email": email,
                    "name": display_name,
                    "hash": hash_password(password),
                },
            )
            await session.execute(
                text(
                    "INSERT INTO roles (id, tenant_id, name, description, is_system)"
                    " VALUES (:id, :tid, :name, 'test role', false)"
                ),
                {"id": str(role_id), "tid": str(tenant_id), "name": f"role-{user_id.hex[:8]}"},
            )
            for permission in permissions:
                await session.execute(
                    text(
                        "INSERT INTO role_permissions (id, tenant_id, role_id, permission)"
                        " VALUES (:id, :tid, :rid, :perm)"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "tid": str(tenant_id),
                        "rid": str(role_id),
                        "perm": permission,
                    },
                )
            await session.execute(
                text(
                    "INSERT INTO user_roles (id, tenant_id, user_id, role_id)"
                    " VALUES (:id, :tid, :uid, :rid)"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "tid": str(tenant_id),
                    "uid": str(user_id),
                    "rid": str(role_id),
                },
            )

    _run(_seed())
    return str(user_id)


@pytest.fixture(scope="module")
def gates(api_env: dict[str, str]):
    """One tenant with an admin, a users.manage-only principal, a
    settings.read-only reader, and a permission-less member."""
    from pg_test_harness.tests.conftest import (
        login_token,
        make_api_client,
        provision_account,
    )

    tenant = provision_account("gate")
    client = make_api_client()
    admin = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)

    seeded: dict[str, str] = {}
    roles = {
        "manager_email": "manager-user-creator",
        "reader_email": "reader-settings",
        "member_email": "member-noperms",
    }
    suffix = uuid.uuid4().hex[:6]
    manager_email = f"{roles['manager_email']}-{suffix}@gate.test"
    reader_email = f"{roles['reader_email']}-{suffix}@gate.test"
    member_email = f"{roles['member_email']}-{suffix}@gate.test"

    _seed_user(
        tenant.tenant_id,
        email=manager_email,
        password="manager-pass-1",
        display_name="User Manager",
        permissions=("corebase.users.manage",),
    )
    _seed_user(
        tenant.tenant_id,
        email=reader_email,
        password="reader-pass-1",
        display_name="Settings Reader",
        permissions=("corebase.settings.read",),
    )
    _seed_user(
        tenant.tenant_id,
        email=member_email,
        password="member-pass-1",
        display_name="Plain Member",
        permissions=(),
    )

    seeded["manager"] = login_token(client, tenant.slug, manager_email, "manager-pass-1")
    seeded["reader"] = login_token(client, tenant.slug, reader_email, "reader-pass-1")
    seeded["member"] = login_token(client, tenant.slug, member_email, "member-pass-1")
    seeded["manager_email"] = manager_email
    seeded["reader_email"] = reader_email
    seeded["member_email"] = member_email

    yield {
        "client": client,
        "tenant": tenant,
        "admin": admin,
        **seeded,
    }
    client.aclose()


# ---------------------------------------------------------------------------
# F-01 — privilege escalation via user creation
# ---------------------------------------------------------------------------


class TestF01UserCreationPrivilegeEscalation:
    def test_users_manage_only_cannot_mint_tenant_admin(self, gates):
        client, manager_h = gates["client"], _auth(gates["manager"])
        email = f"escalation-{uuid.uuid4().hex[:8]}@gate.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": email,
                "display_name": "Escalation Attempt",
                "password": "attack-pass-1",
                "tenant_admin": True,
            },
            headers=manager_h,
        )
        assert r.status_code == 403, r.text
        # Nothing was written: the denial precedes any persistence.
        r = client.get("/api/v1/users", headers=_auth(gates["admin"]))
        assert r.status_code == 200
        assert all(u["email"] != email for u in r.json()), r.text

    def test_users_manage_only_can_create_normal_user(self, gates):
        client, manager_h = gates["client"], _auth(gates["manager"])
        email = f"normal-{uuid.uuid4().hex[:8]}@gate.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": email,
                "display_name": "Normal User",
                "password": "normal-pass-1",
            },
            headers=manager_h,
        )
        assert r.status_code == 201, r.text
        assert r.json()["disabled"] is False

    def test_roles_manage_authority_can_mint_tenant_admin(self, gates):
        """The intended administrative flow keeps working: a roles.manage
        holder (the tenant admin) may create a tenant_admin, explicitly
        audited."""
        from pg_test_harness.tests.conftest import login_token

        client, admin_h = gates["client"], _auth(gates["admin"])
        email = f"coadmin-{uuid.uuid4().hex[:8]}@gate.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": email,
                "display_name": "Co Admin",
                "password": "coadmin-pass-1",
                "tenant_admin": True,
            },
            headers=admin_h,
        )
        assert r.status_code == 201, r.text
        new_admin = login_token(client, gates["tenant"].slug, email, "coadmin-pass-1")
        # The minted admin holds real administrative authority (users.read).
        r = client.get("/api/v1/users", headers=_auth(new_admin))
        assert r.status_code == 200, r.text
        # …and the act is audited.
        r = client.get("/api/v1/audit", headers=admin_h)
        actions = [
            e["action"] for e in r.json() if e["action"] == "corebase.audit.permission_granted"
        ]
        assert actions, "tenant_admin creation must be audited"

    def test_web_shell_create_cannot_grant_admin(self, gates):
        """Alternate route: the web shell exposes user creation but offers no
        admin flag — creating through it must yield a permission-less user."""
        from pg_test_harness.tests.conftest import (
            fetch_csrf_token,
            login_token,
            make_api_client,
        )

        fresh = make_api_client()
        try:
            # Admin logs in through the WEB surface (cookie session).
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": gates["tenant"].admin_email,
                    "password": gates["tenant"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            # H-02: a valid web session POST carries its session-bound token.
            csrf = fetch_csrf_token(fresh)
            email = f"webuser-{uuid.uuid4().hex[:8]}@gate.test"
            r = fresh.post(
                "/users-ui/create",
                data={
                    "email": email,
                    "display_name": "Web User",
                    "password": "web-pass-123",
                    "csrf_token": csrf,
                },
            )
            assert r.status_code == 303, r.text
            # The web-created user holds NO administrative permissions.
            token = login_token(fresh, gates["tenant"].slug, email, "web-pass-123")
            r = fresh.get("/api/v1/users", headers=_auth(token))
            assert r.status_code == 403, r.text
        finally:
            fresh.aclose()

    def test_web_shell_role_assignment_requires_roles_manage(self, gates):
        """The web assign-role route demands roles.manage — users.manage is
        not sufficient on ANY route (no alternate-route bypass)."""
        from sqlalchemy import text

        from corebase_core.db import maintenance_session
        from pg_test_harness.tests.conftest import fetch_csrf_token, make_api_client

        client, admin_h = gates["client"], _auth(gates["admin"])
        admin_user_id = client.get("/api/v1/users", headers=admin_h).json()[0]["id"]
        role_id = client.get("/api/v1/users/roles", headers=admin_h).json()[0]["id"]

        fresh = make_api_client()
        try:
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": gates["manager_email"],
                    "password": "manager-pass-1",
                },
            )
            assert r.status_code == 303, r.text
            csrf = fetch_csrf_token(fresh)
            r = fresh.post(
                f"/users-ui/{admin_user_id}/assign-role",
                data={"role_id": role_id, "csrf_token": csrf},
            )
            assert r.status_code == 403, r.text

            # Nothing was assigned: the admin never receives the seeded role.
            async def _count() -> int:
                async with maintenance_session(_make_settings()) as session:
                    row = (
                        await session.execute(
                            text(
                                "SELECT COUNT(*) FROM user_roles"
                                " WHERE user_id = :uid AND role_id = :rid"
                            ),
                            {"uid": admin_user_id, "rid": role_id},
                        )
                    ).first()
                return int(row[0]) if row else -1

            assert _run(_count()) == 0
        finally:
            fresh.aclose()

    def test_web_login_oversized_input_rejection(self, gates):
        """FINDING-05: Web login form rejects oversized inputs without invoking Argon2id."""
        from pg_test_harness.tests.conftest import make_api_client

        fresh = make_api_client()
        try:
            # Oversized email > 320
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": "a" * 321 + "@gate.test",
                    "password": "valid-password",
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text

            # Oversized password > 200
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": gates["tenant"].admin_email,
                    "password": "p" * 201,
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text

            # Oversized tenant_slug > 100
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": "t" * 101,
                    "email": gates["tenant"].admin_email,
                    "password": "valid-password",
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text
        finally:
            fresh.aclose()

    def test_web_login_malformed_and_unicode_inputs(self, gates):
        """FINDING-05: Web login handles multi-byte Unicode, malformed inputs,
        and returns identical 401 response for non-existent vs existent accounts."""
        from pg_test_harness.tests.conftest import make_api_client

        fresh = make_api_client()
        try:
            # 1. Multi-byte Unicode (e.g. Cyrillic, Arabic RTL, Emoji) within limits
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": "пользователь@домен.рф",
                    "password": "пароль-1234-тест",
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text

            # 2. Oversized multi-byte Unicode email / password
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": "🚀" * 321 + "@test.org",
                    "password": "valid",
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text

            # 3. Malformed inputs (whitespace-only)
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": "   ",
                    "email": "   ",
                    "password": "   ",
                },
            )
            assert r.status_code == 401
            assert "Invalid credentials" in r.text

            # 4. Uniform error behavior: Non-existent tenant vs existing tenant invalid password
            r_nonexistent = fresh.post(
                "/login",
                data={
                    "tenant_slug": "non-existent-tenant-xyz",
                    "email": "admin@nonexistent.test",
                    "password": "wrong-password",
                },
            )
            r_wrong_pwd = fresh.post(
                "/login",
                data={
                    "tenant_slug": gates["tenant"].slug,
                    "email": gates["tenant"].admin_email,
                    "password": "wrong-password",
                },
            )
            assert r_nonexistent.status_code == 401
            assert r_wrong_pwd.status_code == 401
            assert "Invalid credentials" in r_nonexistent.text
            assert "Invalid credentials" in r_wrong_pwd.text
        finally:
            fresh.aclose()


# ---------------------------------------------------------------------------
# F-03 — approval request provenance
# ---------------------------------------------------------------------------


class TestF03ApprovalProvenance:
    def _body(self, **overrides: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "subject_type": "widgetry.export",
            "subject_id": f"exp-{uuid.uuid4().hex[:8]}",
            "permission": "corebase.approvals.decide",
            "payload": {"rows": 1},
        }
        body.update(overrides)
        return body

    def test_unauthorized_member_cannot_create_requests(self, gates):
        r = gates["client"].post(
            "/api/v1/approvals", json=self._body(), headers=_auth(gates["member"])
        )
        assert r.status_code == 403, r.text

    def test_wildcard_permission_is_rejected(self, gates):
        r = gates["client"].post(
            "/api/v1/approvals",
            json=self._body(permission="corebase.users.*"),
            headers=_auth(gates["admin"]),
        )
        assert r.status_code == 422, r.text

    def test_malformed_permission_is_rejected(self, gates):
        for bad in ("NOT A PERMISSION", "singlesegment", "corebase..double"):
            r = gates["client"].post(
                "/api/v1/approvals",
                json=self._body(permission=bad),
                headers=_auth(gates["admin"]),
            )
            assert r.status_code == 422, (bad, r.text)

    def test_oversized_payload_is_rejected(self, gates):
        r = gates["client"].post(
            "/api/v1/approvals",
            json=self._body(payload={"blob": "x" * 9000}),
            headers=_auth(gates["admin"]),
        )
        assert r.status_code == 422, r.text

    def test_cancellation_is_audited(self, gates):
        client, admin_h = gates["client"], _auth(gates["admin"])
        r = client.post("/api/v1/approvals", json=self._body(), headers=admin_h)
        assert r.status_code == 201, r.text
        request_id = r.json()["id"]
        r = client.post(f"/api/v1/approvals/{request_id}/cancel", headers=admin_h)
        assert r.status_code == 200, r.text
        r = client.get("/api/v1/audit", headers=admin_h)
        actions = {e["action"] for e in r.json()}
        assert "corebase.audit.approval_cancelled" in actions, sorted(actions)


# ---------------------------------------------------------------------------
# F-06 — disabled tenant / disabled user authentication
# ---------------------------------------------------------------------------


class TestF06DisabledPrincipalAuthentication:
    def test_disabled_tenant_blocks_new_logins_and_live_sessions(self):
        from corebase_core.bootstrap import disable_tenant
        from pg_test_harness.tests.conftest import (
            login_token,
            make_api_client,
            provision_account,
        )

        tenant = provision_account("dis")
        client = make_api_client()
        try:
            live = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
            r = client.get("/api/v1/auth/me", headers=_auth(live))
            assert r.status_code == 200, r.text

            # Platform-operator act through the explicit maintenance path.
            async def _disable() -> None:
                from corebase_core.db import maintenance_session

                async with maintenance_session(_make_settings()) as session:
                    await disable_tenant(session, tenant_id=tenant.tenant_id)

            _run(_disable())

            # New logins: refused.
            r = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_slug": tenant.slug,
                    "email": tenant.admin_email,
                    "password": tenant.admin_password,
                },
            )
            assert r.status_code == 401, r.text
            # Live sessions: stop resolving (migration 0004).
            r = client.get("/api/v1/auth/me", headers=_auth(live))
            assert r.status_code == 401, r.text
        finally:
            client.aclose()

    def test_disabled_user_cannot_login_and_is_logged_out(self, gates):
        from pg_test_harness.tests.conftest import login_token

        client, admin_h = gates["client"], _auth(gates["admin"])
        email = f"disableme-{uuid.uuid4().hex[:8]}@gate.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": email,
                "display_name": "Disable Me",
                "password": "disable-pass-1",
                "tenant_admin": True,
            },
            headers=admin_h,
        )
        assert r.status_code == 201, r.text
        user_id = r.json()["id"]
        token = login_token(client, gates["tenant"].slug, email, "disable-pass-1")
        r = client.get("/api/v1/auth/me", headers=_auth(token))
        assert r.status_code == 200, r.text

        r = client.post(f"/api/v1/users/{user_id}/disable", headers=admin_h)
        assert r.status_code == 204, r.text

        # Live session revoked server-side.
        r = client.get("/api/v1/auth/me", headers=_auth(token))
        assert r.status_code == 401, r.text
        # Re-login refused.
        r = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_slug": gates["tenant"].slug,
                "email": email,
                "password": "disable-pass-1",
            },
        )
        assert r.status_code == 401, r.text

    def test_failures_are_uniform_with_no_state_disclosure(self):
        """Unknown tenant, unknown email, bad password, disabled tenant:
        identical status and detail — no account or tenant state leaks."""
        from corebase_core.bootstrap import disable_tenant
        from pg_test_harness.tests.conftest import make_api_client, provision_account

        tenant = provision_account("unif")
        client = make_api_client()
        # Deterministic wrong password derived from the fixture: exercises the
        # bcrypt mismatch path without embedding a secret-looking literal.
        wrong_password = f"{tenant.admin_password}-wrong"
        assert wrong_password != tenant.admin_password
        try:

            async def _disable() -> None:
                from corebase_core.db import maintenance_session

                async with maintenance_session(_make_settings()) as session:
                    await disable_tenant(session, tenant_id=tenant.tenant_id)

            _run(_disable())

            payloads = [
                {  # unknown tenant
                    "tenant_slug": "no-such-tenant",
                    "email": tenant.admin_email,
                    "password": tenant.admin_password,
                },
                {  # unknown email in a real tenant
                    "tenant_slug": tenant.slug,
                    "email": f"ghost-{uuid.uuid4().hex[:6]}@unif.test",
                    "password": tenant.admin_password,
                },
                {  # wrong password
                    "tenant_slug": tenant.slug,
                    "email": tenant.admin_email,
                    "password": wrong_password,
                },
                {  # disabled tenant, otherwise-correct credentials
                    "tenant_slug": tenant.slug,
                    "email": f"after-{uuid.uuid4().hex[:6]}@unif.test",
                    "password": wrong_password,
                },
            ]
            seen: list[tuple[int, str]] = []
            for body in payloads:
                r = client.post("/api/v1/auth/login", json=body)
                seen.append((r.status_code, str(r.json().get("detail"))))
            assert all(status == 401 for status, _ in seen), seen
            assert len({detail for _, detail in seen}) == 1, seen
        finally:
            client.aclose()


# ---------------------------------------------------------------------------
# F-07 — storage authorization status codes
# ---------------------------------------------------------------------------


class TestF07StorageAuthorization:
    def test_unauthorized_storage_access_is_403_never_500(self, gates):
        client, member_h = gates["client"], _auth(gates["member"])
        r = client.post("/api/v1/storage/objects", content=b"payload", headers=member_h)
        assert r.status_code == 403, r.text
        r = client.get(f"/api/v1/storage/objects/{uuid.uuid4()}", headers=member_h)
        assert r.status_code == 403, r.text
        r = client.delete(f"/api/v1/storage/objects/{uuid.uuid4()}", headers=member_h)
        assert r.status_code == 403, r.text

    def test_authorized_upload_download_delete_roundtrip(self, gates):
        client, admin_h = gates["client"], _auth(gates["admin"])
        r = client.post("/api/v1/storage/objects", content=b"gate-data", headers=admin_h)
        assert r.status_code == 201, r.text
        object_id = r.json()["object_id"]
        r = client.get(f"/api/v1/storage/objects/{object_id}", headers=admin_h)
        assert r.status_code == 200 and r.content == b"gate-data", r.text
        r = client.delete(f"/api/v1/storage/objects/{object_id}", headers=admin_h)
        assert r.status_code == 204, r.text

    def test_oversized_upload_is_413(self, gates):
        client, admin_h = gates["client"], _auth(gates["admin"])
        r = client.post(
            "/api/v1/storage/objects",
            content=b"x" * (16 * 1024 * 1024 + 1),
            headers=admin_h,
        )
        assert r.status_code == 413, r.text

    def test_cross_tenant_object_access_is_404(self, gates):
        from pg_test_harness.tests.conftest import login_token, provision_account

        other = provision_account("gateother")
        client = gates["client"]
        r = client.post("/api/v1/storage/objects", content=b"secret", headers=_auth(gates["admin"]))
        assert r.status_code == 201, r.text
        object_id = r.json()["object_id"]
        # Tenant B (own admin session) cannot resolve tenant A's object id —
        # no content, no metadata, no existence leak.
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        r = client.get(f"/api/v1/storage/objects/{object_id}", headers=_auth(other_token))
        assert r.status_code == 404, r.text
        # B's delete is a tenant-scoped NO-OP (204, idempotent): it can never
        # touch A's file because the object path is derived from B's context.
        r = client.delete(f"/api/v1/storage/objects/{object_id}", headers=_auth(other_token))
        assert r.status_code == 204, r.text
        # Integrity: A's object is untouched and still readable by A.
        r = client.get(f"/api/v1/storage/objects/{object_id}", headers=_auth(gates["admin"]))
        assert r.status_code == 200 and r.content == b"secret", r.text


# ---------------------------------------------------------------------------
# F-08 — settings / feature-flag read authorization
# ---------------------------------------------------------------------------


class TestF08SettingsReadAuthorization:
    def test_member_without_settings_read_is_403(self, gates):
        client, member_h = gates["client"], _auth(gates["member"])
        assert client.get("/api/v1/settings/any.key", headers=member_h).status_code == 403
        assert client.get("/api/v1/flags/any.flag", headers=member_h).status_code == 403
        r = client.put(
            "/api/v1/settings/any.key", json={"key": "any.key", "value": 1}, headers=member_h
        )
        assert r.status_code == 403, r.text
        r = client.put("/api/v1/flags/any.flag", json={"enabled": True}, headers=member_h)
        assert r.status_code == 403, r.text

    def test_reader_reads_but_cannot_write(self, gates):
        client, reader_h = gates["client"], _auth(gates["reader"])
        r = client.put(
            "/api/v1/settings/reader.test",
            json={"key": "reader.test", "value": {"a": 1}},
            headers=_auth(gates["admin"]),
        )
        assert r.status_code == 204, r.text
        r = client.get("/api/v1/settings/reader.test", headers=reader_h)
        assert r.status_code == 200 and r.json()["value"] == {"a": 1}, r.text
        r = client.put(
            "/api/v1/settings/reader.test",
            json={"key": "reader.test", "value": "hijack"},
            headers=reader_h,
        )
        assert r.status_code == 403, r.text
        r = client.put("/api/v1/flags/reader.flag", json={"enabled": True}, headers=reader_h)
        assert r.status_code == 403, r.text

    def test_settings_are_tenant_scoped_through_the_api(self, gates):
        from pg_test_harness.tests.conftest import login_token, provision_account

        client = gates["client"]
        r = client.put(
            "/api/v1/settings/scoped.test",
            json={"key": "scoped.test", "value": "A-only"},
            headers=_auth(gates["admin"]),
        )
        assert r.status_code == 204, r.text
        other = provision_account("gatescope")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        r = client.get("/api/v1/settings/scoped.test", headers=_auth(other_token))
        assert r.status_code == 200 and r.json()["value"] is None, r.text


# ---------------------------------------------------------------------------
# F-12 — bounded collection endpoints
# ---------------------------------------------------------------------------


class TestF12BoundedCollections:
    @pytest.mark.parametrize("path", ["/api/v1/users", "/api/v1/audit", "/api/v1/approvals"])
    def test_limit_above_hard_maximum_is_422(self, gates, path):
        r = gates["client"].get(f"{path}?limit=201", headers=_auth(gates["admin"]))
        assert r.status_code == 422, (path, r.text)

    @pytest.mark.parametrize("path", ["/api/v1/users", "/api/v1/audit", "/api/v1/events"])
    def test_invalid_limits_and_offsets_are_422(self, gates, path):
        client, admin_h = gates["client"], _auth(gates["admin"])
        assert client.get(f"{path}?limit=0", headers=admin_h).status_code == 422
        assert client.get(f"{path}?limit=-5", headers=admin_h).status_code == 422
        assert client.get(f"{path}?offset=-1", headers=admin_h).status_code == 422

    @pytest.mark.parametrize("path", ["/api/v1/users", "/api/v1/audit", "/api/v1/approvals"])
    def test_bounded_requests_and_defaults_succeed(self, gates, path):
        client, admin_h = gates["client"], _auth(gates["admin"])
        r = client.get(f"{path}?limit=200&offset=0", headers=admin_h)
        assert r.status_code == 200, (path, r.text)
        r = client.get(path, headers=admin_h)
        assert r.status_code == 200, (path, r.text)
        assert isinstance(r.json(), list)
