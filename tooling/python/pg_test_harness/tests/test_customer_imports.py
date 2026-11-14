"""Import retries never duplicate shared customers; invalid batches write nothing."""

from uuid import uuid4

from pg_test_harness.tests.conftest import SyncApi, login_token, provision_account, run_coro


def test_customer_import_validates_replays_and_rejects_changed_payload(api_env):
    tenant = provision_account(f"import-{uuid4().hex[:8]}")
    from httpx import ASGITransport, AsyncClient

    from corebase_application import create_application

    async def composed():
        return AsyncClient(
            transport=ASGITransport(app=create_application([])), base_url="http://testserver"
        )

    client = SyncApi(run_coro(composed()))
    token = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    auth = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}
    rows = [
        {
            "name": "Import Company",
            "party_kind": "organization",
            "email": "client@example.test",
            "phone": "123",
        },
        {"name": "Import Person", "party_kind": "person"},
    ]
    first = client.post("/api/v1/foundation/parties/import", json={"rows": rows}, headers=auth)
    assert first.status_code == 200, first.text
    assert first.json()["count"] == 2
    assert (
        client.post("/api/v1/foundation/parties/import", json={"rows": rows}, headers=auth).json()
        == first.json()
    )
    assert len(client.get("/api/v1/foundation/parties?q=Import", headers=auth).json()) == 2
    assert (
        client.post(
            "/api/v1/foundation/parties/import", json={"rows": rows[:1]}, headers=auth
        ).status_code
        == 409
    )
    invalid = [{"name": "Should not save"}, {"name": "Invalid", "email": "invalid"}]
    assert (
        client.post(
            "/api/v1/foundation/parties/import",
            json={"rows": invalid},
            headers={**auth, "Idempotency-Key": str(uuid4())},
        ).status_code
        == 422
    )
    assert client.get("/api/v1/foundation/parties?q=Should%20not%20save", headers=auth).json() == []
    points = client.get(
        f"/api/v1/foundation/parties/{first.json()['party_ids'][0]}/contact-points", headers=auth
    )
    assert {row["kind"] for row in points.json()} == {"email", "phone"}
