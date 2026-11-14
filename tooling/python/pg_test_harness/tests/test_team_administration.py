"""Real tenant-scoped team administration, delegation and session lifecycle."""

from uuid import uuid4

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="native PostgreSQL is required")


@pytest.fixture(scope="module")
def team_env(api_env):
    from pg_test_harness.tests.conftest import login_token, make_api_client, provision_account

    tenant = provision_account("team")
    foreign = provision_account("teamforeign")
    client = make_api_client()
    token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    return client, tenant, foreign, {"Authorization": f"Bearer {token}"}


def test_role_grants_and_revocation_apply_to_existing_sessions(team_env):
    from pg_test_harness.tests.conftest import login_token

    client, tenant, _foreign, auth = team_env
    catalog = client.get("/api/v1/users/permissions", headers=auth)
    assert catalog.status_code == 200, catalog.text
    assert "corebase.users.read" in catalog.json()
    assert "*" not in catalog.json()
    role = client.post(
        "/api/v1/users/roles",
        json={"name": f"Directory {uuid4()}", "permissions": ["corebase.users.read"]},
        headers=auth,
    )
    assert role.status_code == 201, role.text
    detail = client.get(f"/api/v1/users/roles/{role.json()['id']}/permissions", headers=auth)
    assert detail.status_code == 200, detail.text
    assert detail.json()["permissions"] == ["corebase.users.read"]
    email = f"{uuid4()}@example.test"
    password = str(uuid4())
    person = client.post(
        "/api/v1/users",
        json={"email": email, "display_name": "Team reader", "password": password},
        headers=auth,
    )
    assert person.status_code == 201, person.text
    uid = person.json()["id"]
    assert client.get(f"/api/v1/users/{uid}/roles", headers=auth).json() == []
    token = login_token(client, tenant.slug, email, password)
    reader = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/users", headers=reader).status_code == 403
    assignment = {"user_id": uid, "role_id": role.json()["id"]}
    assert (
        client.post("/api/v1/users/roles/assign", json=assignment, headers=auth).status_code == 204
    )
    assert client.get("/api/v1/users", headers=reader).status_code == 200
    assert client.get("/api/v1/users/permissions", headers=reader).status_code == 403
    assert (
        client.post(
            "/api/v1/users/roles",
            json={"name": "Escalate", "permissions": ["corebase.roles.manage"]},
            headers=reader,
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/users/roles/revoke", json=assignment, headers=auth).status_code == 204
    )
    assert client.get("/api/v1/users", headers=reader).status_code == 403
    assert (
        client.post("/api/v1/users/roles/revoke", json=assignment, headers=auth).status_code == 404
    )


def test_disable_enable_requires_fresh_login_and_cannot_disable_self(team_env):
    from pg_test_harness.tests.conftest import login_token

    client, tenant, foreign, auth = team_env
    me = client.get("/api/v1/auth/me", headers=auth).json()
    assert client.post(f"/api/v1/users/{me['user_id']}/disable", headers=auth).status_code == 409
    role = client.get(f"/api/v1/users/{me['user_id']}/roles", headers=auth).json()[0]
    assert (
        client.post(
            "/api/v1/users/roles/revoke",
            json={"user_id": me["user_id"], "role_id": role["id"]},
            headers=auth,
        ).status_code
        == 409
    )
    email, password = f"{uuid4()}@example.test", str(uuid4())
    person = client.post(
        "/api/v1/users",
        json={"email": email, "display_name": "Lifecycle", "password": password},
        headers=auth,
    ).json()
    uid = person["id"]
    token = login_token(client, tenant.slug, email, password)
    old = {"Authorization": f"Bearer {token}"}
    assert client.post(f"/api/v1/users/{uid}/disable", headers=auth).status_code == 204
    assert client.get("/api/v1/auth/me", headers=old).status_code == 401
    assert client.post(f"/api/v1/users/{uid}/enable", headers=auth).status_code == 204
    assert client.get("/api/v1/auth/me", headers=old).status_code == 401
    renewed = login_token(client, tenant.slug, email, password)
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {renewed}"}).status_code
        == 200
    )
    foreign_token = login_token(client, foreign.slug, foreign.admin_email, foreign.admin_password)
    other = {"Authorization": f"Bearer {foreign_token}"}
    for method, path in (
        ("get", f"/api/v1/users/{uid}/roles"),
        ("post", f"/api/v1/users/{uid}/enable"),
        ("post", f"/api/v1/users/{uid}/disable"),
    ):
        assert getattr(client, method)(path, headers=other).status_code == 404


def test_role_validation_and_duplicate_names(team_env):
    client, _tenant, _foreign, auth = team_env
    payload = {"name": f"Custom {uuid4()}", "permissions": ["corebase.users.read"]}
    assert client.post("/api/v1/users/roles", json=payload, headers=auth).status_code == 201
    assert client.post("/api/v1/users/roles", json=payload, headers=auth).status_code == 409
    for permissions, expected in (
        (["*"], 403),
        (["invented.permission"], 403),
        (["corebase.users.read", "corebase.users.read"], 422),
        ([], 422),
    ):
        assert (
            client.post(
                "/api/v1/users/roles",
                json={**payload, "name": str(uuid4()), "permissions": permissions},
                headers=auth,
            ).status_code
            == expected
        )
    assert (
        client.post(
            "/api/v1/users/roles/assign",
            json={"user_id": "invalid", "role_id": "invalid"},
            headers=auth,
        ).status_code
        == 422
    )
