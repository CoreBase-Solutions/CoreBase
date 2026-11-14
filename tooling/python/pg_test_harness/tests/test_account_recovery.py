"""Real account recovery with captured delivery, token replay and revocation proofs."""

from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest

from corebase_core.settings import get_settings
from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="native PostgreSQL is required")


@pytest.fixture
def recovery_env(api_env, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from corebase_application import create_application
    from corebase_application import email as email_adapter
    from pg_test_harness.tests.conftest import SyncApi, login_token, provision_account, run_coro

    monkeypatch.setenv("COREBASE_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("COREBASE_SMTP_FROM", "accounts@example.test")
    monkeypatch.setenv("COREBASE_PUBLIC_URL", "https://corebase.example.test")
    get_settings.cache_clear()
    sent = []
    monkeypatch.setattr(
        email_adapter,
        "send_recovery_email",
        lambda settings, recipient, link, *, language="en": sent.append((recipient, link)),
    )
    tenant = provision_account(f"recovery-{uuid4().hex[:8]}")

    async def make():
        return AsyncClient(
            transport=ASGITransport(app=create_application([])), base_url="http://testserver"
        )

    client = SyncApi(run_coro(make()))
    token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    try:
        yield client, tenant, token, sent
    finally:
        get_settings.cache_clear()


def test_reset_is_generic_hashed_throttled_and_single_use(recovery_env):
    from sqlalchemy import text

    from corebase_core.db import maintenance_session
    from pg_test_harness import run

    client, tenant, token, sent = recovery_env
    payload = {"tenant_slug": tenant.slug, "email": tenant.admin_email}
    known = client.post("/api/v1/auth/recover", json=payload)
    unknown = client.post("/api/v1/auth/recover", json={**payload, "email": "unknown@example.test"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(sent) == 1
    assert client.post("/api/v1/auth/recover", json=payload).status_code == 202
    assert len(sent) == 1
    recipient, link = sent[0]
    assert recipient == tenant.admin_email
    assert link.startswith("https://corebase.example.test/app/reset-password#")
    raw = parse_qs(urlsplit(link).fragment)["token"][0]

    async def stored():
        async with maintenance_session(get_settings()) as session:
            return (
                (
                    await session.execute(
                        text("SELECT token_hash FROM password_reset_tokens WHERE tenant_id = :tid"),
                        {"tid": str(tenant.tenant_id)},
                    )
                )
                .scalars()
                .all()
            )

    hashes = run(stored())
    assert raw not in hashes and all(len(value) == 64 for value in hashes)
    reset = {"tenant_slug": tenant.slug, "token": raw, "new_password": str(uuid4())}
    assert (
        client.post(
            "/api/v1/auth/reset-password", json={**reset, "tenant_slug": "unknown"}
        ).status_code
        == 400
    )
    assert client.post("/api/v1/auth/reset-password", json=reset).status_code == 204
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )
    assert client.post("/api/v1/auth/reset-password", json=reset).status_code == 400
    assert (
        client.post(
            "/api/v1/auth/login", json={**payload, "password": tenant.admin_password}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={**payload, "password": reset["new_password"]}
        ).status_code
        == 200
    )


def test_change_password_checks_current_and_revokes_every_session(recovery_env):
    from pg_test_harness.tests.conftest import login_token

    client, tenant, token, _sent = recovery_env
    second = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    auth = {"Authorization": f"Bearer {token}"}
    new = str(uuid4())
    assert (
        client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "incorrect", "new_password": new},
            headers=auth,
        ).status_code
        == 400
    )
    assert client.get("/api/v1/auth/me", headers=auth).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/change-password",
            json={"current_password": tenant.admin_password, "new_password": new},
            headers=auth,
        ).status_code
        == 204
    )
    for old in (token, second):
        assert (
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code
            == 401
        )
    login_token(client, tenant.slug, tenant.admin_email, new)


def test_invitation_sets_password_without_implicit_role_grants(recovery_env):
    client, tenant, token, sent = recovery_env
    auth = {"Authorization": f"Bearer {token}"}
    recipient = f"{uuid4()}@example.test"
    response = client.post(
        "/api/v1/users/invite",
        json={"email": recipient, "display_name": "Invited teammate"},
        headers={**auth, "Cookie": "corebase_language=az"},
    )
    assert response.status_code == 201, response.text
    assert "password" not in response.json()
    uid = response.json()["id"]
    assert client.get(f"/api/v1/users/{uid}/roles", headers=auth).json() == []
    assert len(sent) == 1 and sent[0][0] == recipient
    fields = parse_qs(urlsplit(sent[0][1]).fragment)
    assert fields["lang"] == ["az"]
    raw = fields["token"][0]
    new = str(uuid4())
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"tenant_slug": tenant.slug, "token": raw, "new_password": new},
        ).status_code
        == 204
    )
    result = client.post(
        "/api/v1/auth/login", json={"tenant_slug": tenant.slug, "email": recipient, "password": new}
    )
    assert result.status_code == 200, result.text
    client.clear_cookies()


def test_runtime_and_maintenance_sessions_use_utc(api_env):
    from sqlalchemy import text

    from corebase_core.db import get_session_factory
    from pg_test_harness import run

    async def check():
        for migrator in (False, True):
            async with get_session_factory(get_settings(), migrator=migrator)() as session:
                assert (await session.execute(text("SHOW timezone"))).scalar_one() == "UTC"

    run(check())
