"""V-02 / TQ-2 — DUAL-CREDENTIAL AUTH MATRIX + H-02/H-03 on REAL PostgreSQL.

Security properties proven against the REAL app + REAL session persistence:

V-02 credential contract (fail-closed on ambiguity):
- single credential (Bearer only / Cookie only) behaves per contract;
- both credentials = SAME live session -> authorized (the normal web/API
  client shape);
- both credentials = DIFFERENT sessions (any combination of valid / revoked /
  expired / cross-user / cross-tenant) -> 401, NEVER resolved by priority;
- logout revokes exactly the presented session; a sibling credential from a
  different session CANNOT retain authority after that logout (the V-02
  attack);
- GET /logout does not exist (H-03): a state-changing logout can never be
  triggered by a side-effect-free method;
- web form POSTs without a valid session-bound CSRF token fail closed (H-02):
  missing / invalid / foreign-session tokens are all rejected.

Every assertion exercises the REAL session resolver (corebase_resolve_session)
and REAL session rows in PostgreSQL — no mocks, no fakes.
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def cred_gates(api_env: dict[str, str]):
    """Two tenants; tenant A gets an admin plus a low-privilege member."""
    from pg_test_harness.tests.conftest import (
        login_token,
        make_api_client,
        provision_account,
        seed_user,
    )

    tenant_a = provision_account("creda")
    tenant_b = provision_account("credb")
    client = make_api_client()
    admin = login_token(client, tenant_a.slug, tenant_a.admin_email, tenant_a.admin_password)
    member_email = f"member-{uuid.uuid4().hex[:8]}@creda.test"
    seed_user(
        tenant_a.tenant_id,
        email=member_email,
        password="member-pass-1",
        display_name="Member",
        permissions=("corebase.settings.read",),
    )
    member = login_token(client, tenant_a.slug, member_email, "member-pass-1")
    yield {
        "client": client,
        "tenant_a": tenant_a,
        "tenant_b": tenant_b,
        "admin": admin,
        "member": member,
    }
    client.aclose()


def _new_login(gates: dict[str, Any], tenant_slug: str | None = None) -> tuple[str, str]:
    """One REAL login; returns (raw_token, cookie_value). The API login route
    sets the session token as BOTH the Bearer-usable token and the cookie."""
    from pg_test_harness.tests.conftest import login_token

    tenant = gates["tenant_a"] if tenant_slug is None else gates["tenant_b"]
    token = login_token(gates["client"], tenant.slug, tenant.admin_email, tenant.admin_password)
    return token, token


def _expire_session(raw_token: str) -> None:
    """Expire the session row (real DB state change via maintenance path)."""
    import hashlib
    import os

    from sqlalchemy import text

    from corebase_core.db import maintenance_session
    from corebase_core.settings import Settings

    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()

    async def _expire() -> None:
        settings = Settings(
            database_url=os.environ["COREBASE_DATABASE_URL"],
            database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
            env="test",
        )
        async with maintenance_session(settings) as session:
            await session.execute(
                text(
                    "UPDATE sessions SET expires_at = NOW() - INTERVAL '1 hour'"
                    " WHERE token_hash = :h"
                ),
                {"h": token_hash},
            )

    from pg_test_harness import run

    run(_expire())


class TestV02DualCredentialMatrix:
    def test_bearer_only_valid_is_authorized(self, cred_gates):
        token, _ = _new_login(cred_gates)
        r = cred_gates["client"].get("/api/v1/auth/me", headers=_auth(token))
        assert r.status_code == 200, r.text

    def test_cookie_only_valid_is_authorized(self, cred_gates):
        _, cookie = _new_login(cred_gates)
        r = cred_gates["client"].get("/api/v1/auth/me", cookies={"corebase_session": cookie})
        assert r.status_code == 200, r.text

    def test_both_same_session_is_authorized(self, cred_gates):
        token, cookie = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(token), cookies={"corebase_session": cookie}
        )
        assert r.status_code == 200, r.text

    def test_both_different_live_sessions_fail_closed(self, cred_gates):
        """Two LIVE sessions of the SAME user: still ambiguous -> 401."""
        from pg_test_harness.tests.conftest import clear_cookies_of, make_api_client

        # Dedicated client: the probe request carries EXACTLY the two
        # credentials under test (no jar interference from other tests).
        probe = make_api_client()
        try:
            r = probe.post(
                "/api/v1/auth/login",
                json={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 200, r.text
            session1 = str(r.json()["token"])
            clear_cookies_of(probe)
            r = probe.post(
                "/api/v1/auth/login",
                json={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 200, r.text
            session2 = str(r.json()["token"])
            clear_cookies_of(probe)
            # The probe: bearer from session2 + cookie from session1.
            r = probe.get(
                "/api/v1/auth/me",
                headers=_auth(session2),
                cookies={"corebase_session": session1},
            )
            assert r.status_code == 401, r.text
            # Control: each credential alone is still valid (both sessions
            # were LIVE) — the rejection is due to AMBIGUITY, not validity.
            r = probe.get("/api/v1/auth/me", headers=_auth(session2))
            assert r.status_code == 200, r.text
            r = probe.get("/api/v1/auth/me", cookies={"corebase_session": session1})
            assert r.status_code == 200, r.text
        finally:
            probe.aclose()

    def test_invalid_bearer_plus_valid_cookie_fails_closed(self, cred_gates):
        _, cookie = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth("forged-token"), cookies={"corebase_session": cookie}
        )
        assert r.status_code == 401, r.text

    def test_valid_bearer_plus_invalid_cookie_fails_closed(self, cred_gates):
        token, _ = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(token), cookies={"corebase_session": "forged"}
        )
        assert r.status_code == 401, r.text

    def test_revoked_bearer_plus_valid_cookie_fails_closed(self, cred_gates):
        revoked, _ = _new_login(cred_gates)
        # Revoke via the REAL logout route (Bearer transport).
        r = cred_gates["client"].post("/api/v1/auth/logout", headers=_auth(revoked))
        assert r.status_code == 204, r.text
        live, _ = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(revoked), cookies={"corebase_session": live}
        )
        assert r.status_code == 401, r.text

    def test_valid_bearer_plus_revoked_cookie_fails_closed(self, cred_gates):
        _, revoked = _new_login(cred_gates)
        cred_gates["client"].post("/api/v1/auth/logout", cookies={"corebase_session": revoked})
        live, _ = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(live), cookies={"corebase_session": revoked}
        )
        assert r.status_code == 401, r.text

    def test_expired_credential_combination_fails_closed(self, cred_gates):
        token, cookie = _new_login(cred_gates)
        _expire_session(cookie)  # cookie's session expired
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(token), cookies={"corebase_session": cookie}
        )
        assert r.status_code == 401, r.text

    def test_credentials_from_different_users_fail_closed(self, cred_gates):
        admin_token, _ = _new_login(cred_gates)
        # Member cookie: different user, same tenant.
        member_token = cred_gates["member"]
        r = cred_gates["client"].get(
            "/api/v1/auth/me",
            headers=_auth(admin_token),
            cookies={"corebase_session": member_token},
        )
        assert r.status_code == 401, r.text

    def test_credentials_from_different_tenants_fail_closed(self, cred_gates):
        token_a, _ = _new_login(cred_gates)  # tenant A
        token_b, _ = _new_login(cred_gates, tenant_slug=cred_gates["tenant_b"].slug)
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(token_a), cookies={"corebase_session": token_b}
        )
        assert r.status_code == 401, r.text

    def test_logout_then_reuse_of_revoked_session_fails(self, cred_gates):
        token, cookie = _new_login(cred_gates)
        r = cred_gates["client"].post(
            "/api/v1/auth/logout", headers=_auth(token), cookies={"corebase_session": cookie}
        )
        assert r.status_code == 204, r.text
        r = cred_gates["client"].get("/api/v1/auth/me", headers=_auth(token))
        assert r.status_code == 401, r.text
        r = cred_gates["client"].get("/api/v1/auth/me", cookies={"corebase_session": cookie})
        assert r.status_code == 401, r.text

    def test_state_changing_route_covered_not_only_get(self, cred_gates):
        """The matrix must hold on STATE-CHANGING routes (settings PUT)."""
        token1, cookie1 = _new_login(cred_gates)
        token2, _ = _new_login(cred_gates)
        # Ambiguous credentials on a write route: rejected.
        r = cred_gates["client"].put(
            "/api/v1/settings/v02.write",
            json={"key": "v02.write", "value": "x"},
            headers=_auth(token2),
            cookies={"corebase_session": cookie1},
        )
        assert r.status_code == 401, r.text
        # Same-session credentials on the write route: authorized.
        r = cred_gates["client"].put(
            "/api/v1/settings/v02.write",
            json={"key": "v02.write", "value": "x"},
            headers=_auth(token1),
            cookies={"corebase_session": cookie1},
        )
        assert r.status_code == 204, r.text


class TestV02LogoutRevocationContract:
    def test_logout_revokes_presented_session_only(self, cred_gates):
        """THE V-02 attack: logout of session A must NOT leave session B
        authoritative when B's credentials are presented afterwards."""
        token_a, cookie_a = _new_login(cred_gates)
        token_b, _ = _new_login(cred_gates)
        # Logout with the COOKIE credential (revokes session A).
        r = cred_gates["client"].post("/api/v1/auth/logout", cookies={"corebase_session": cookie_a})
        assert r.status_code == 204, r.text
        # Session A is gone (both transports).
        assert (
            cred_gates["client"].get("/api/v1/auth/me", headers=_auth(token_a)).status_code == 401
        )
        # Session B was NOT the logout subject — but presenting B's credential
        # is now a SINGLE-credential request and behaves per contract.
        r = cred_gates["client"].get("/api/v1/auth/me", headers=_auth(token_b))
        assert r.status_code == 200, r.text
        # THE attack shape: B's bearer + A's (now revoked) cookie is
        # ambiguous -> 401. No authority can be retained through the
        # revoked session's sibling credential.
        r = cred_gates["client"].get(
            "/api/v1/auth/me", headers=_auth(token_b), cookies={"corebase_session": cookie_a}
        )
        assert r.status_code == 401, r.text

    def test_logout_via_bearer_revokes_bearer_session(self, cred_gates):
        token, cookie = _new_login(cred_gates)
        r = cred_gates["client"].post("/api/v1/auth/logout", headers=_auth(token))
        assert r.status_code == 204, r.text
        assert (
            cred_gates["client"]
            .get("/api/v1/auth/me", cookies={"corebase_session": cookie})
            .status_code
            == 401
        )

    def test_user_disable_invalidates_authority(self, cred_gates):
        """Disabling a user revokes ALL their sessions; any credential
        combination with their tokens fails closed."""
        from pg_test_harness.tests.conftest import clear_cookies_of

        client, tenant = cred_gates["client"], cred_gates["tenant_a"]
        admin_h = _auth(cred_gates["admin"])
        email = f"victim-{uuid.uuid4().hex[:8]}@creda.test"
        r = client.post(
            "/api/v1/users",
            json={
                "email": email,
                "display_name": "V",
                "password": "victim-p1",
                "tenant_admin": True,
            },
            headers=admin_h,
        )
        assert r.status_code == 201, r.text
        user_id = r.json()["id"]
        # Victim logs in BEFORE being disabled (real session row exists).
        clear_cookies_of(client)
        victim_token = (
            cred_gates["client"]
            .post(
                "/api/v1/auth/login",
                json={"tenant_slug": tenant.slug, "email": email, "password": "victim-p1"},
            )
            .json()["token"]
        )
        clear_cookies_of(client)
        r = client.get("/api/v1/auth/me", headers=_auth(victim_token))
        assert r.status_code == 200, r.text
        # Admin session for the mixed-credential probe (clean jar first).
        admin_token, _ = _new_login(cred_gates)
        clear_cookies_of(client)
        # Disable the victim: all their sessions are revoked server-side.
        r = client.post(f"/api/v1/users/{user_id}/disable", headers=_auth(cred_gates["admin"]))
        assert r.status_code == 204, r.text
        # The victim's token no longer carries authority.
        r = client.get("/api/v1/auth/me", headers=_auth(victim_token))
        assert r.status_code == 401, r.text
        # Any combination mixing the revoked victim credential fails closed.
        r = client.get(
            "/api/v1/auth/me",
            headers=_auth(admin_token),
            cookies={"corebase_session": victim_token},
        )
        assert r.status_code == 401, r.text

    def test_no_authority_from_client_supplied_tenant_identity(self, cred_gates):
        """A forged tenant header can NEVER influence the resolved context."""
        token, _ = _new_login(cred_gates)
        r = cred_gates["client"].get(
            "/api/v1/auth/me",
            headers={**_auth(token), "X-Tenant-Id": str(cred_gates["tenant_b"].tenant_id)},
        )
        assert r.status_code == 200, r.text
        assert r.json()["tenant_id"] == str(cred_gates["tenant_a"].tenant_id), r.text


class TestH03PostOnlyLogout:
    def test_get_logout_does_not_revoke(self, cred_gates):
        """H-03: GET /logout must not exist — a side-effect-free method can
        never revoke a session (no link-prefetch / image-tag logout)."""
        from pg_test_harness.tests.conftest import make_api_client

        token, cookie = _new_login(cred_gates)
        fresh = make_api_client()  # dedicated client: cookie jar is controlled
        try:
            r = fresh.get("/logout", cookies={"corebase_session": cookie})
            assert r.status_code == 405, ("GET", r.status_code)
            # POST without the session's CSRF token also fails closed (H-02).
            r = fresh.post("/logout", cookies={"corebase_session": cookie})
            assert r.status_code == 403, ("POST", r.status_code)
            # The session is STILL live after both failed attempts.
            r = fresh.get("/api/v1/auth/me", headers=_auth(token))
            assert r.status_code == 200, r.text
        finally:
            fresh.aclose()

    def test_web_logout_requires_csrf_and_revokes_session(self, cred_gates):
        from pg_test_harness.tests.conftest import fetch_csrf_token, make_api_client

        web = make_api_client()
        try:
            # Web login (cookie session).
            r = web.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            csrf = fetch_csrf_token(web)
            # POST logout WITH the CSRF token: session revoked, cookie cleared.
            r = web.post("/logout", data={"csrf_token": csrf})
            assert r.status_code == 303, r.text
            # The cookie no longer resolves.
            cookie_value = web._client.cookies.get("corebase_session")
            if cookie_value:
                r = web.get("/api/v1/auth/me", cookies={"corebase_session": cookie_value})
                assert r.status_code == 401, r.text
        finally:
            web.aclose()


class TestH02CsrfProtection:
    def test_web_post_without_csrf_token_fails_closed(self, cred_gates):
        from pg_test_harness.tests.conftest import make_api_client

        web = make_api_client()
        try:
            r = web.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            # No CSRF token at all -> 403 before ANY state change.
            r = web.post(
                "/users-ui/create",
                data={"email": "x@csrf.test", "display_name": "X", "password": "csrf-pas5"},
            )
            assert r.status_code == 403, r.text
        finally:
            web.aclose()

    def test_web_post_with_invalid_csrf_token_fails_closed(self, cred_gates):
        from pg_test_harness.tests.conftest import make_api_client

        web = make_api_client()
        try:
            # An AUTHENTICATED session presenting a forged token -> 403.
            r = web.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            email = f"csrf-{uuid.uuid4().hex[:6]}@creda.test"
            r = web.post(
                "/users-ui/create",
                data={
                    "email": email,
                    "display_name": "X",
                    "password": "csrf-pas5",
                    "csrf_token": "forged-token-value",
                },
            )
            assert r.status_code == 403, r.text
        finally:
            web.aclose()

    def test_csrf_token_is_session_bound_not_transport_bound(self, cred_gates):
        """A token minted for session S1 is invalid for session S2 (even the
        SAME user's other session) — binding is to the SESSION record."""

        from pg_test_harness.tests.conftest import (
            fetch_csrf_token,
            make_api_client,
        )

        fresh = make_api_client()
        try:
            r = fresh.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            csrf1 = fetch_csrf_token(fresh)
            # Second login -> NEW session (and new cookie overwrites old).
            fresh.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            # Token from session 1 must NOT validate on session 2.
            r = fresh.post(
                "/users-ui/create",
                data={
                    "email": f"s2-{uuid.uuid4().hex[:6]}@creda.test",
                    "display_name": "X",
                    "password": "csrf-pas5",
                    "csrf_token": csrf1,
                },
            )
            assert r.status_code == 403, r.text
        finally:
            fresh.aclose()

    def test_valid_csrf_allows_state_change(self, cred_gates):
        from pg_test_harness.tests.conftest import (
            clear_cookies_of,
            fetch_csrf_token,
            make_api_client,
        )

        web = make_api_client()
        try:
            r = web.post(
                "/login",
                data={
                    "tenant_slug": cred_gates["tenant_a"].slug,
                    "email": cred_gates["tenant_a"].admin_email,
                    "password": cred_gates["tenant_a"].admin_password,
                },
            )
            assert r.status_code == 303, r.text
            csrf = fetch_csrf_token(web)
            email = f"ok-{uuid.uuid4().hex[:6]}@creda.test"
            r = web.post(
                "/users-ui/create",
                data={
                    "email": email,
                    "display_name": "OK",
                    "password": "csrf-pas5",
                    "csrf_token": csrf,
                },
            )
            assert r.status_code == 303, r.text
            # DB-state proof: the user exists (created once) — read via a
            # clean Bearer-only request (jar cleared first).
            clear_cookies_of(web)
            users = web.get("/api/v1/users", headers=_auth(cred_gates["admin"])).json()
            assert any(u["email"] == email for u in users), users
        finally:
            web.aclose()

    def test_bearer_api_clients_unaffected_by_csrf(self, cred_gates):
        """API (Bearer) clients are never burdened with CSRF mechanics."""
        token, _ = _new_login(cred_gates)
        r = cred_gates["client"].put(
            "/api/v1/settings/api.csrf.free",
            json={"key": "api.csrf.free", "value": 1},
            headers=_auth(token),
        )
        assert r.status_code == 204, r.text
