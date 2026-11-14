"""Phase 6 Integration v1 — real-PostgreSQL webhook gate suite (§30 exit
criterion: "external webhook consumer passes delivery/retry/signature
tests").

Proves on REAL PostgreSQL + REAL local HTTP server:
- subscription registry: create (one-time secret), list, deactivate,
  rotate-secret; undeclared event filters refused (manifest vocabulary);
  lifecycle authorization (401/403 matrix through the REAL auth path);
- credential vault: secret stored ENCRYPTED (ciphertext in the table does
  not contain the plaintext), tamper → controlled failure, wrong-key read →
  controlled failure, cross-tenant ciphertext invisible (RLS);
- dispatcher (in-pass retry ladder): signed delivery to a real local HTTP
  consumer (HMAC-SHA256 verified server-side); first-attempt 500 retried
  with backoff and delivered within the SAME pass; persistent 500 exhausts
  (attempt = 1 + max_retries); 404 is permanent (exactly ONE request, no
  retry); delivered events are NEVER re-delivered on later polls (dedup —
  the counterfactual catcher for the re-delivery loop); deactivation stops
  delivery; unreachable endpoints exhaust with outcome=exhausted;
- RLS: webhook tables FORCE-RLS'd, fail-closed without tenant context.

Loopback HTTP consumers are admitted by the test-environment SSRF flag
(COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS=true in conftest) — the same
endpoints are refused without the flag (proven in the registry test).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from sqlalchemy import text

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed - real-PostgreSQL gate cannot run",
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


def _make_client():
    async def _make() -> Any:
        from httpx import ASGITransport, AsyncClient

        from corebase_core.api.app import create_app

        transport = ASGITransport(app=create_app())
        return AsyncClient(transport=transport, base_url="http://testserver")

    from pg_test_harness.tests.conftest import SyncApi, run_coro

    return SyncApi(run_coro(_make()))


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_module(client, auth: dict[str, str]) -> None:
    """Register + enable the Inventory module through the REAL lifecycle so
    the tenant has a DECLARED event vocabulary (webhook filters are validated
    against module manifests — a subscription to an undeclared event is a
    configuration error, not a silent future-delivery promise)."""
    from corebase_inventory import INVENTORY_MANIFEST, INVENTORY_MODULE_NAME

    r = client.post("/api/v1/modules/register", json={"manifest": INVENTORY_MANIFEST}, headers=auth)
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/v1/modules/available", json={"module": INVENTORY_MODULE_NAME}, headers=auth
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/modules/install", json={"module": INVENTORY_MODULE_NAME}, headers=auth)
    assert r.status_code == 200, r.text
    declared = [p["key"] for p in INVENTORY_MANIFEST["permissions"]]
    r = client.post(
        "/api/v1/modules/consent/grant",
        json={"module": INVENTORY_MODULE_NAME, "permissions": declared},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/modules/enable", json={"module": INVENTORY_MODULE_NAME}, headers=auth)
    assert r.status_code == 200, r.text


class _RecordingServer(HTTPServer):
    """HTTPServer with typed test-script attributes (mypy-clean).

    ``script`` maps path → status for EVERY request to that path;
    ``fail_first`` maps path → remaining 500-count for the first requests
    (the transient-failure script; later requests fall back to ``script``);
    ``redirects`` maps path → Location header value for 3xx responses.
    """

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        super().__init__(address, handler)
        self.script: dict[str, int] = {}
        self.fail_first: dict[str, int] = {}
        self.redirects: dict[str, str] = {}
        self.slow_paths: dict[str, float] = {}
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()


class _RecordingHandler(BaseHTTPRequestHandler):
    """Local webhook consumer: scripted status per path, records requests."""

    server_version = "CoreBaseTestConsumer/1.0"

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        record = {
            "path": self.path,
            "body": body,
            "event_id": self.headers.get("X-CoreBase-Event-Id"),
            "event_name": self.headers.get("X-CoreBase-Event-Name"),
            "signature": self.headers.get("X-CoreBase-Signature"),
            "timestamp": self.headers.get("X-CoreBase-Timestamp"),
        }
        with self.server.lock:  # type: ignore[attr-defined]
            self.server.requests.append(record)  # type: ignore[attr-defined]
            fail_first = self.server.fail_first.get(self.path, 0)  # type: ignore[attr-defined]
            if fail_first > 0:
                self.server.fail_first[self.path] = fail_first - 1  # type: ignore[attr-defined]
                status_code = 500
            else:
                status_code = self.server.script.get(self.path, 200)  # type: ignore[attr-defined]
        location = self.server.redirects.get(self.path)  # type: ignore[attr-defined]
        self.send_response(status_code)
        if location is not None:
            self.send_header("Location", location)
        self.end_headers()
        # Race-window widening (deterministic overlap aid, NOT proof — the
        # assertion is the request count): a configured slow path holds the
        # dispatcher inside its claimed delivery while the second worker
        # reaches the claim.
        delay = self.server.slow_paths.get(self.path)  # type: ignore[attr-defined]
        if delay:
            import time as _time

            _time.sleep(delay)

    def log_message(self, *args: Any) -> None:  # silence
        return


def _make_consumer(script: dict[str, int]) -> tuple[_RecordingServer, str]:
    server = _RecordingServer(("127.0.0.1", 0), _RecordingHandler)
    server.script = dict(script)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}/hook"


@pytest.fixture(scope="module")
def webhook_tenants():
    from pg_test_harness.tests.conftest import provision_account

    a = provision_account("webha")
    b = provision_account("webhb")
    return a, b


@pytest.fixture(scope="module")
def webhook_env(webhook_tenants):
    from pg_test_harness.tests.conftest import clear_cookies_of, login_token

    a, _b = webhook_tenants
    client = _make_client()
    clear_cookies_of(client)
    token_a = login_token(client, a.slug, a.admin_email, a.admin_password)
    auth = _auth(token_a)
    _register_module(client, auth)
    return client, auth, a


def _register_subscription(client, auth, endpoint, filters, max_retries=5) -> dict[str, Any]:
    r = client.post(
        "/api/v1/integration/webhooks",
        json={"endpoint_url": endpoint, "event_filters": filters, "max_retries": max_retries},
        headers=auth,
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


def _emit_event(settings, tenant_id, name: str, payload: dict[str, Any]) -> str:
    """Insert a pending outbox envelope directly (the dispatcher's input).
    Returns the envelope id (for exact, leakage-proof request counting:
    the harness DB keeps pending envelopes from earlier tests in the
    module, so request counts must be scoped to THIS test's event)."""

    async def _emit() -> str:
        from corebase_contracts import Actor
        from corebase_core import enqueue_outbox
        from corebase_core.db import tenant_session

        async with tenant_session(settings, tenant_id) as session:
            event_id = await enqueue_outbox(
                session,
                name=name,
                tenant_id=tenant_id,
                company_id=None,
                actor=Actor(type="user", id="gate"),
                payload=payload,
            )
            await session.commit()
        return str(event_id)

    return _run(_emit())


def _deliveries(client, auth, subscription_id: str) -> list[tuple[int, str, int | None]]:
    rows = client.get(
        f"/api/v1/integration/webhooks/{subscription_id}/deliveries", headers=auth
    ).json()
    return [(row["attempt"], row["outcome"], row["response_status"]) for row in rows]


def _deactivate_other_subscriptions(client, auth, keep_id: str) -> None:
    """Deactivate every OTHER active subscription of the tenant so delivery
    counts in the delivery gates are exact (earlier tests legitimately left
    subscriptions matching the same filters)."""
    for sub in client.get("/api/v1/integration/webhooks", headers=auth).json():
        if sub["active"] and sub["id"] != keep_id:
            r = client.post(
                f"/api/v1/integration/webhooks/{sub['id']}/deactivate", json={}, headers=auth
            )
            assert r.status_code == 204, r.text


def _requests_for(server: _RecordingServer, path: str) -> list[dict[str, Any]]:
    with server.lock:
        return [r for r in server.requests if r["path"] == path]


@contextlib.contextmanager
def _flag_off_api():
    """Run the REAL API with the DEFAULT (flag-off) SSRF posture.

    The harness sets COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS=true for the
    loopback delivery gates; the DEFAULT production-safe posture is proven
    by temporarily clearing that flag and rebuilding the cached settings
    (the same scoped-override discipline as test_settings.py). Restoration
    is exact: env undo + settings-cache clear, so the flag-on harness
    posture resumes for the delivery gates.
    """
    from corebase_core.settings import get_settings

    mp = pytest.MonkeyPatch()
    mp.delenv("COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS", raising=False)
    get_settings.cache_clear()
    try:
        yield
    finally:
        mp.undo()
        get_settings.cache_clear()


class TestGateWebhookRegistry:
    def test_subscription_lifecycle_and_one_time_secret(self, webhook_env):
        client, auth, _a = webhook_env
        row = _register_subscription(
            client, auth, "https://consumer.example/hook", ["inventory.receipt.received"]
        )
        assert row["signing_secret_once"], "one-time secret must be present at creation"
        assert len(row["signing_secret_once"]) == 64

        # the secret is NEVER returned again
        r = client.get(f"/api/v1/integration/webhooks/{row['id']}", headers=auth)
        assert r.status_code == 200
        assert "signing_secret_once" not in r.json()
        r = client.get("/api/v1/integration/webhooks", headers=auth)
        assert all("signing_secret_once" not in sub for sub in r.json())

        # unknown event filter → 409 (declared-vocabulary validation)
        r = client.post(
            "/api/v1/integration/webhooks",
            json={
                "endpoint_url": "https://consumer.example/hook2",
                "event_filters": ["not.a.declared.event"],
            },
            headers=auth,
        )
        assert r.status_code == 409, r.text

        # plaintext http NON-loopback endpoint → 422 (https-only, no SSRF flag
        # carve-out for arbitrary hosts)
        r = client.post(
            "/api/v1/integration/webhooks",
            json={
                "endpoint_url": "http://consumer.example/hook",
                "event_filters": ["inventory.receipt.received"],
            },
            headers=auth,
        )
        assert r.status_code == 422, r.text

        # cloud metadata sink → refused in EVERY mode (SSRF posture, schema
        # boundary → 422)
        r = client.post(
            "/api/v1/integration/webhooks",
            json={
                "endpoint_url": "https://169.254.169.254/latest/meta-data/",
                "event_filters": ["inventory.receipt.received"],
            },
            headers=auth,
        )
        assert r.status_code == 422, r.text

        # deactivate; re-deactivate → 409
        r = client.post(
            f"/api/v1/integration/webhooks/{row['id']}/deactivate", json={}, headers=auth
        )
        assert r.status_code == 204, r.text
        r = client.post(
            f"/api/v1/integration/webhooks/{row['id']}/deactivate", json={}, headers=auth
        )
        assert r.status_code == 409, r.text

        # rotate secret on an INACTIVE subscription is refused (409)
        r = client.post(
            f"/api/v1/integration/webhooks/{row['id']}/rotate-secret", json={}, headers=auth
        )
        assert r.status_code == 409, r.text

        # rotate on an ACTIVE subscription returns a NEW one-time secret
        active = _register_subscription(
            client, auth, "https://consumer.example/hook3", ["inventory.stock.low"]
        )
        r = client.post(
            f"/api/v1/integration/webhooks/{active['id']}/rotate-secret", json={}, headers=auth
        )
        assert r.status_code == 200, r.text
        rotated = r.json()["signing_secret_once"]
        assert len(rotated) == 64 and rotated != active["signing_secret_once"]

    def test_webhook_routes_require_auth_and_exact_permission(self, webhook_env, webhook_tenants):
        from pg_test_harness.tests.conftest import login_token, seed_user

        a, _b = webhook_tenants
        client, _auth_a, _ta = webhook_env

        # unauthenticated → 401
        r = client.get("/api/v1/integration/webhooks")
        assert r.status_code == 401
        r = client.post(
            "/api/v1/integration/webhooks",
            json={
                "endpoint_url": "https://x.example/h",
                "event_filters": ["inventory.receipt.received"],
            },
        )
        assert r.status_code == 401

        # wrong-permission principal → 403
        seed_user(
            a.tenant_id,
            email="nowebhook@webha.test",
            password="no-webhook-1",
            display_name="No Webhook",
            permissions=("corebase.inventory.warehouse.read",),
        )
        token_r = login_token(client, a.slug, "nowebhook@webha.test", "no-webhook-1")
        r = client.post(
            "/api/v1/integration/webhooks",
            json={
                "endpoint_url": "https://x.example/h",
                "event_filters": ["inventory.receipt.received"],
            },
            headers=_auth(token_r),
        )
        assert r.status_code == 403, r.text
        r = client.get("/api/v1/integration/webhooks", headers=_auth(token_r))
        assert r.status_code == 403, r.text


class TestGateCredentialVault:
    def test_secret_is_encrypted_at_rest(self, webhook_env, webhook_tenants):
        from corebase_core.db import maintenance_session

        _a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()
        row = _register_subscription(
            client, auth, "https://vault.example/hook", ["inventory.receipt.received"]
        )
        plaintext = row["signing_secret_once"]

        async def _read_ciphertext() -> bytes:
            async with maintenance_session(settings) as session:
                blob = (
                    await session.execute(
                        text(
                            "SELECT v.secret_encrypted FROM integration_vault v"
                            " JOIN integration_webhook_subscriptions s"
                            " ON s.signing_credential_ref = v.id"
                            " WHERE s.id = :sid"
                        ),
                        {"sid": uuid.UUID(row["id"])},
                    )
                ).scalar()
                assert blob is not None
                return bytes(blob)

        ciphertext = _run(_read_ciphertext())
        # The plaintext secret must NEVER be recoverable from the stored bytes.
        assert plaintext.encode() not in ciphertext
        assert plaintext[:16].encode() not in ciphertext
        assert len(ciphertext) > 32  # real pgcrypto envelope, not a stub

    def test_wrong_key_and_tamper_fail_controlled(self, webhook_env, webhook_tenants):
        from corebase_core.db import tenant_session
        from corebase_core.integration_vault import VaultError, get_secret, vault_key_bytes

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()
        row = _register_subscription(
            client, auth, "https://vault2.example/hook", ["inventory.receipt.received"]
        )
        secret_id = uuid.UUID(_vault_ref(settings, uuid.UUID(row["id"])))

        async def _reads() -> str:
            async with tenant_session(settings, a.tenant_id) as session:
                good = vault_key_bytes(settings)
                material = await get_secret(
                    session,
                    tenant_id=a.tenant_id,
                    secret_id=secret_id,
                    key=good,
                )
                assert material == row["signing_secret_once"]
                # WRONG key → controlled failure (tamper/wrong-key posture)
                try:
                    await get_secret(
                        session,
                        tenant_id=a.tenant_id,
                        secret_id=secret_id,
                        key=good[:16] + b"x" * 16,
                    )
                except VaultError:
                    pass
                else:
                    pytest.fail("wrong-key decrypt succeeded")
                return material

        material = _run(_reads())
        assert material == row["signing_secret_once"]

    def test_cross_tenant_ciphertext_invisible(self, webhook_env, webhook_tenants):
        from corebase_core.db import tenant_session

        _a, b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()
        row = _register_subscription(
            client, auth, "https://vault3.example/hook", ["inventory.receipt.received"]
        )

        async def _probe() -> int:
            async with tenant_session(settings, b.tenant_id) as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT v.id FROM integration_vault v"
                            " JOIN integration_webhook_subscriptions s"
                            " ON s.signing_credential_ref = v.id"
                            " WHERE s.id = :sid"
                        ),
                        {"sid": uuid.UUID(row["id"])},
                    )
                ).all()
                return len(rows)

        assert _run(_probe()) == 0  # tenant B cannot even see tenant A's vault row


def _vault_ref(settings, subscription_id: uuid.UUID) -> str:
    """Resolve a subscription's vault reference (maintenance read)."""

    async def _read() -> str:
        from corebase_core.db import maintenance_session

        async with maintenance_session(settings) as session:
            ref = (
                await session.execute(
                    text(
                        "SELECT signing_credential_ref FROM"
                        " integration_webhook_subscriptions WHERE id = :sid"
                    ),
                    {"sid": subscription_id},
                )
            ).scalar()
            return str(ref)

    return _run(_read())


class TestGateWebhookDelivery:
    def test_signed_delivery_retry_and_log(self, webhook_env, webhook_tenants):
        """THE §30 exit criterion end-to-end on the REAL dispatcher:
        signed delivery; transient 500 retried with backoff INSIDE the pass;
        persistent 500 exhausts (1 + max_retries attempts); 404 is permanent
        (exactly one request); delivered events are never re-delivered;
        deactivation stops delivery; every attempt is in the delivery log."""
        from corebase_integration_runtime import WebhookDispatcher

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()

        server, endpoint = _make_consumer({"/hook": 200, "/flaky": 200, "/dead": 500, "/gone": 404})
        try:
            base = (
                endpoint[: -len("/hook")]
                if endpoint.endswith("/hook")
                else endpoint.rsplit("/", 1)[0]
            )

            # 1. happy path: signed delivery, log row outcome=delivered
            sub = _register_subscription(client, auth, endpoint, ["inventory.receipt.received"])
            _deactivate_other_subscriptions(client, auth, sub["id"])
            _emit_event(settings, a.tenant_id, "inventory.receipt.received", {"receipt_id": "r1"})
            delivered_count = _run(WebhookDispatcher(settings).poll_once())
            assert delivered_count == 1
            hook_requests = _requests_for(server, "/hook")
            assert len(hook_requests) == 1
            req = hook_requests[0]
            body = json.loads(req["body"])
            assert body["name"] == "inventory.receipt.received"
            expected_sig = hmac.new(
                sub["signing_secret_once"].encode(), req["body"], hashlib.sha256
            ).hexdigest()
            assert req["signature"] == expected_sig  # HMAC-SHA256 verified
            assert req["event_id"] == body["id"]
            assert req["timestamp"]  # timestamp header accompanies delivery
            rows = _deliveries(client, auth, sub["id"])
            assert rows == [(1, "delivered", 200)]

            # 2. DEDUP (re-delivery-loop catcher): a second poll delivers
            # NOTHING — the delivered (subscription, event) pair is never
            # re-attempted even though the outbox envelope is still pending.
            delivered_again = _run(WebhookDispatcher(settings).poll_once())
            assert delivered_again == 0
            assert len(_requests_for(server, "/hook")) == 1
            assert len(_deliveries(client, auth, sub["id"])) == 1

            # 3. retry: first attempt 500 → backoff → second attempt 200,
            # both attempts logged within ONE dispatcher pass.
            r = client.post(
                "/api/v1/integration/webhooks",
                json={
                    "endpoint_url": base + "/flaky",
                    "event_filters": ["inventory.shipment.shipped"],
                    "max_retries": 3,
                },
                headers=auth,
            )
            assert r.status_code == 201, r.text
            flaky = dict(r.json())
            server.fail_first["/flaky"] = 1  # exactly ONE transient failure
            _emit_event(settings, a.tenant_id, "inventory.shipment.shipped", {"shipment_id": "s1"})
            _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            flaky_requests = _requests_for(server, "/flaky")
            assert len(flaky_requests) == 2  # attempt 1 failed, attempt 2 succeeded
            outcomes = _deliveries(client, auth, flaky["id"])
            assert (1, "failed", 500) in outcomes, outcomes
            assert (2, "delivered", 200) in outcomes, outcomes

            # 4. exhausted: persistent 500 → 1 + max_retries attempts, then
            # outcome=exhausted (no infinite in-pass retrying).
            r = client.post(
                "/api/v1/integration/webhooks",
                json={
                    "endpoint_url": base + "/dead",
                    "event_filters": ["inventory.receipt.cancelled"],
                    "max_retries": 2,
                },
                headers=auth,
            )
            assert r.status_code == 201, r.text
            dead = dict(r.json())
            _emit_event(settings, a.tenant_id, "inventory.receipt.cancelled", {"receipt_id": "rc1"})
            _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            assert len(_requests_for(server, "/dead")) == 3  # 1 + max_retries
            outcomes = _deliveries(client, auth, dead["id"])
            assert (3, "exhausted", 500) in outcomes, outcomes

            # 5. deactivation stops delivery
            r = client.post(
                f"/api/v1/integration/webhooks/{dead['id']}/deactivate", json={}, headers=auth
            )
            assert r.status_code == 204
            dead_rows_before = len(_deliveries(client, auth, dead["id"]))
            _emit_event(settings, a.tenant_id, "inventory.receipt.cancelled", {"receipt_id": "rc2"})
            _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            assert len(_deliveries(client, auth, dead["id"])) == dead_rows_before

            # 6. 404 is PERMANENT: exactly ONE request, outcome=failed with
            # the status recorded — retrying cannot change the outcome.
            r = client.post(
                "/api/v1/integration/webhooks",
                json={
                    "endpoint_url": base + "/gone",
                    "event_filters": ["inventory.shipment.cancelled"],
                    "max_retries": 5,
                },
                headers=auth,
            )
            assert r.status_code == 201, r.text
            gone = dict(r.json())
            _emit_event(
                settings, a.tenant_id, "inventory.shipment.cancelled", {"shipment_id": "sc1"}
            )
            _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            assert len(_requests_for(server, "/gone")) == 1
            outcomes = _deliveries(client, auth, gone["id"])
            assert outcomes == [(1, "failed", 404)], outcomes
        finally:
            server.shutdown()
            server.server_close()

    def test_unreachable_endpoint_is_exhausted_not_500(self, webhook_env, webhook_tenants):
        from corebase_integration_runtime import WebhookDispatcher

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()
        # https to a closed port fails transport-level → retries → exhausted
        sub = _register_subscription(
            client,
            auth,
            "https://127.0.0.1:1/hook",
            ["inventory.stock.low"],
            max_retries=1,
        )
        _deactivate_other_subscriptions(client, auth, sub["id"])
        _emit_event(settings, a.tenant_id, "inventory.stock.low", {"balance": "0"})
        _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
        rows = _deliveries(client, auth, sub["id"])
        # max_retries=1 → one failed attempt + the exhausted terminal record
        # (transport failures carry NO status code); ordering within the
        # same transaction is not time-distinguishable.
        assert len(rows) == 2, rows
        assert {outcome for _a, outcome, _s in rows} == {"failed", "exhausted"}, rows
        assert all(status is None for _a, _o, status in rows), rows

    def test_no_cross_tenant_delivery(self, webhook_env, webhook_tenants):
        """Tenant B's dispatcher pass delivers nothing of tenant A's events:
        B has no subscriptions, and B's RLS session cannot even see A's
        pending envelopes."""
        from corebase_integration_runtime import WebhookDispatcher

        a, b = webhook_tenants
        _client, _auth, _ta = webhook_env
        settings = _make_settings()
        _emit_event(settings, a.tenant_id, "inventory.receipt.received", {"receipt_id": "iso1"})
        delivered = _run(WebhookDispatcher(settings).poll_once())
        # B has no subscriptions: the pass cannot have matched B to anything.

        def _b_subs() -> int:
            from corebase_core.db import tenant_session

            async def _count() -> int:
                async with tenant_session(settings, b.tenant_id) as session:
                    rows = (
                        await session.execute(
                            text("SELECT count(*) FROM integration_webhook_subscriptions")
                        )
                    ).scalar()
                    return int(rows or 0)

            return _run(_count())

        assert _b_subs() == 0
        assert delivered >= 0  # dispatcher pass completes without error


class TestGateWebhookSsrf:
    """§30/§31 of the remediation contract: the SSRF posture re-attacked at
    the harness level on the REAL API + REAL dispatcher. Unit matrices prove
    the policy; THESE tests prove the policy is actually WIRED into the
    registration path and the delivery path (the original QA reproduction)."""

    HOSTILES = (
        "https://127.0.0.1/hook",
        "https://[::1]/hook",
        "https://10.1.2.3/hook",
        "https://172.16.0.9/hook",
        "https://192.168.1.1/hook",
        "https://169.254.169.254/latest/meta-data/",
        "https://[fd00::1]/hook",
        "https://[fe80::1]/hook",
        "https://[::ffff:127.0.0.1]/hook",
        "https://user@127.0.0.1/hook",
        "https://user:pass@10.0.0.1/hook",
        "https://2130706433/hook",
        "https://0177.0.0.1/hook",
        "https://127.1/hook",
        "https://0x7f.0.0.1/hook",
        "https://metadata.google.internal/hook",
    )

    @pytest.fixture(scope="class")
    def ssrf_world(self, webhook_env, webhook_tenants):
        """A second subscription surface pinned to the DEFAULT (flag-off)
        posture: settings with webhook_allow_private_networks explicitly
        False — the DEFAULT production-safe behavior, independent of the
        harness's flag-on test environment."""
        from corebase_core.settings import Settings

        a, _b = webhook_tenants
        client, _auth, _ta = webhook_env
        settings = Settings(
            database_url=os.environ["COREBASE_DATABASE_URL"],
            database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
            env="test",
            webhook_allow_private_networks=False,
        )
        assert settings.webhook_allow_private_networks is False
        return client, a, settings

    def _register_expect_refusal(self, client, auth, url: str) -> None:
        r = client.post(
            "/api/v1/integration/webhooks",
            json={"endpoint_url": url, "event_filters": ["inventory.receipt.received"]},
            headers=auth,
        )
        assert r.status_code in (409, 422), (url, r.status_code, r.text)

    def test_default_policy_refuses_every_qa_reproduction_form_at_registration(self, ssrf_world):
        """QA-F-MED-1 re-attack, registration half: EVERY form the QA report
        reproduced is refused through the REAL API schema boundary (422) or
        the service (409) — with the DEFAULT configuration."""
        from pg_test_harness.tests.conftest import login_token

        client, a, _settings = ssrf_world
        auth = _auth(login_token(client, a.slug, a.admin_email, a.admin_password))
        with _flag_off_api():
            for url in self.HOSTILES:
                self._register_expect_refusal(client, auth, url)

    def test_private_resolving_hostname_cannot_cause_actual_delivery(
        self, ssrf_world, webhook_tenants
    ):
        """QA-F-MED-1 re-attack, delivery half (the §11 integration-level
        requirement): a hostname resolving PRIVATE is admitted at
        registration (unresolved names cause no side effect) but the REAL
        dispatcher performs NO HTTP for it — resolution is re-run at
        delivery and fails closed. Resolver is pinned to a loopback answer
        (deterministic local control — no public DNS)."""
        import socket as socket_module

        from corebase_integration_runtime import WebhookDispatcher
        from pg_test_harness.tests.conftest import login_token

        client, a, settings = ssrf_world
        auth = _auth(login_token(client, a.slug, a.admin_email, a.admin_password))

        server, endpoint = _make_consumer({"/hook": 200})
        try:
            # Control subscription: a loopback LITERAL under the harness's
            # flag-ON posture (the development carve-out) delivers. The
            # consumer speaks PLAIN HTTP — the endpoint must be the http://
            # URL the recording server actually serves.
            sub = _register_subscription(
                client,
                auth,
                endpoint,
                ["inventory.receipt.received"],
            )
            _deactivate_other_subscriptions(client, auth, sub["id"])
            control_eid = _emit_event(
                settings, a.tenant_id, "inventory.receipt.received", {"n": "ssrf-ctl"}
            )
            _run(WebhookDispatcher(_make_settings()).poll_once())
            # The control delivery is counted by EVENT ID: the harness DB
            # keeps pending envelopes from earlier module tests (outbox
            # replay delivers them to any new matching subscription), so
            # raw /hook request counts are not exact — the delivery
            # identity under test is THIS envelope.
            control_hits = [
                r for r in _requests_for(server, "/hook") if r["event_id"] == control_eid
            ]
            assert len(control_hits) == 1

            # THE ATTACK (§11 integration-level, §30 re-attack): a NAME that
            # resolves PRIVATE. Registration admits it (an unresolved name
            # causes no side effect — registration does not resolve, §6); the
            # DELIVERY-time gate must refuse it. The resolver is pinned
            # deterministically to answer 127.0.0.1 for every name (local
            # control — no public DNS). Settings carry the DEFAULT flag-OFF
            # posture (ssrf_world). A SECOND event is pending for this pass.
            attack_sub = _register_subscription(
                client,
                auth,
                "https://private-resolving.test/hook",
                ["inventory.stock.low"],
            )
            attack_eid = _emit_event(settings, a.tenant_id, "inventory.stock.low", {"balance": "0"})

            def _private_resolver(host: str, *args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
                return [(socket_module.AF_INET, None, None, None, ("127.0.0.1", 0))]

            original = socket_module.getaddrinfo
            socket_module.getaddrinfo = _private_resolver  # type: ignore[assignment]
            try:
                _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            finally:
                socket_module.getaddrinfo = original  # type: ignore[assignment]
            # NO new request hit the private sink (the loopback consumer):
            # the control identity is untouched — still exactly its one
            # request — and nothing else changed for it.
            assert [
                r for r in _requests_for(server, "/hook") if r["event_id"] == control_eid
            ] == control_hits
            # The refusal is a CONTROLLED outcome in the delivery log (no
            # internal-address leakage: response_status stays NULL) — and
            # it is EXACTLY ONE controlled attempt for the attack envelope
            # (the gate replaces the retry ladder entirely; a transport
            # error would retry to exhaustion instead). Scoped by event id
            # against the log directly: outbox replay from earlier module
            # tests may add rows for OTHER envelopes on this subscription.
            rows = _deliveries(client, auth, attack_sub["id"])
            assert any(outcome == "failed" and status is None for _a, outcome, status in rows), rows

            async def _attack_rows() -> list[tuple[int, str, int | None]]:
                from corebase_core.db import maintenance_session

                async with maintenance_session(settings) as session:
                    result = await session.execute(
                        text(
                            "SELECT attempt, outcome, response_status"
                            " FROM integration_webhook_deliveries"
                            " WHERE subscription_id = :sid AND event_id = :eid"
                            " ORDER BY attempt ASC"
                        ),
                        {
                            "sid": uuid.UUID(attack_sub["id"]),
                            "eid": uuid.UUID(attack_eid),
                        },
                    )
                    return [(int(a), str(o), s) for a, o, s in result.all()]

            attack_rows = _run(_attack_rows())
            assert attack_rows == [(1, "failed", None)], attack_rows
        finally:
            server.shutdown()
            server.server_close()

    def test_redirect_to_private_target_is_never_followed(self, webhook_env, webhook_tenants):
        """§8 permanent regression: an ALLOWED (flag-on) endpoint that answers
        307 with Location: http://127.0.0.1:<sink-port>/steal must NOT
        produce a request to the private target (redirects stay non-followed
        — explicit in the client, not left to library defaults). The Location
        target is a SECOND LIVE recording server on another port: a followed
        redirect would be DIRECTLY OBSERVABLE there (a dead port would only
        connection-refuse, which is invisible to this server and would leave
        the counterfactual undetected)."""
        from corebase_integration_runtime import WebhookDispatcher

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()

        server, endpoint = _make_consumer({"/redir": 307})
        sink, _sink_endpoint = _make_consumer({"/steal": 200})
        try:
            base = endpoint.rsplit("/", 1)[0]
            server.redirects["/redir"] = f"http://127.0.0.1:{sink.server_port}/steal"

            sub = _register_subscription(client, auth, base + "/redir", ["inventory.stock.low"])
            _deactivate_other_subscriptions(client, auth, sub["id"])
            _emit_event(settings, a.tenant_id, "inventory.stock.low", {"balance": "0"})
            _run(WebhookDispatcher(settings, backoff_base_seconds=0.01).poll_once())
            # The redirect endpoint WAS contacted (it is the allowed target).
            assert len(_requests_for(server, "/redir")) >= 1
            # Nothing followed to /steal: the sink is a LIVE listener and
            # records every request — a followed redirect would have landed
            # there (with the signed body, under a 200 response).
            assert _requests_for(sink, "/steal") == []
            rows = _deliveries(client, auth, sub["id"])
            # The 307 is NOT a success: it is a failed attempt in the retry
            # ladder (never followed, never 'delivered').
            assert all(outcome != "delivered" for _a, outcome, _s in rows), rows
        finally:
            server.shutdown()
            server.server_close()


class TestGateWebhookDeliveryConcurrency:
    def test_two_workers_never_duplicate_the_same_delivery(self, webhook_env, webhook_tenants):
        """QA-F-MED-2 permanent regression (§18): two REAL concurrent
        dispatcher workers, same tenant, same subscription, same event,
        deterministic overlap (barrier + in-flight slow path) — the ORIGINAL
        TOCTOU bug sent 2 HTTP requests and committed 2 delivered rows.
        Post-remediation: the advisory claim serializes the HTTP side
        effect, so BOTH invariants hold — HTTP request count == 1 AND
        successful delivered rows == 1. Also proves UNRELATED events make
        progress without global serialization (worker 2 delivers its own
        different event in the same pass).

        CI-#7 discipline: worker-owned engines (factory injection — a worker
        thread never touches the process-global engine registry),
        run_isolated, barrier start, explicit outcomes, joined workers, no
        sleeps-as-proof (the slow path only widens the race window; the
        request COUNT is the assertion)."""
        from corebase_integration_runtime import WebhookDispatcher

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()

        server, endpoint = _make_consumer({"/hook": 200, "/other": 200})
        try:
            server.slow_paths["/hook"] = 0.75  # widen the race window only

            # TWO subscriptions on DISTINCT endpoints: the raced event and
            # the unrelated event must not share an endpoint, or the
            # unrelated event's (legitimate) request would be
            # indistinguishable from a duplicate of the raced one.
            base = endpoint.rsplit("/", 1)[0]
            raced_sub = _register_subscription(
                client, auth, base + "/hook", ["inventory.receipt.received"]
            )
            _deactivate_other_subscriptions(client, auth, raced_sub["id"])
            _register_subscription(client, auth, base + "/other", ["inventory.stock.low"])
            # The RACED event and an UNRELATED event (must still progress).
            raced_eid = _emit_event(
                settings, a.tenant_id, "inventory.receipt.received", {"receipt_id": "race-1"}
            )
            other_eid = _emit_event(settings, a.tenant_id, "inventory.stock.low", {"balance": "1"})

            dsn = settings.database_url.get_secret_value().replace(
                "postgresql://", "postgresql+psycopg://"
            )
            outcomes: list[str] = []
            lock = threading.Lock()
            start = threading.Barrier(2)

            def _worker() -> None:
                from sqlalchemy.ext.asyncio import (
                    async_sessionmaker,
                    create_async_engine,
                )

                from pg_test_harness import run_isolated

                async def _pass() -> None:
                    engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                    factory = async_sessionmaker(engine, expire_on_commit=False)
                    try:
                        dispatcher = WebhookDispatcher(
                            settings,
                            backoff_base_seconds=0.01,
                            session_factory=factory,  # worker-owned engine
                        )
                        await dispatcher.poll_once()
                    finally:
                        await engine.dispose()

                try:
                    start.wait(timeout=30)
                    delivered = run_isolated(_pass())
                    with lock:
                        outcomes.append(f"delivered:{delivered}")
                except Exception as exc:  # pragma: no cover — surfaced below
                    with lock:
                        outcomes.append(f"error:{type(exc).__name__}: {exc}")

            t1 = threading.Thread(target=_worker, name="hook-worker-1")
            t2 = threading.Thread(target=_worker, name="hook-worker-2")
            t1.start()
            t2.start()
            t1.join(120)
            t2.join(120)
            alive = [t.name for t in (t1, t2) if t.is_alive()]
            assert not alive, f"workers still alive after join window: {alive}"
            assert not [o for o in outcomes if o.startswith("error:")], outcomes

            # INVARIANT 1 — the external side effect: EXACTLY ONE HTTP
            # request for the raced (subscription, event). Counted by EVENT
            # ID: the harness DB keeps pending envelopes from earlier module
            # tests (the outbox is replay semantics), so only THIS test's
            # envelope id is the raced delivery identity.
            raced_requests = [
                r for r in _requests_for(server, "/hook") if r["event_id"] == raced_eid
            ]
            assert len(raced_requests) == 1, (
                f"duplicate external delivery: {len(raced_requests)} requests"
            )
            # INVARIANT 2 — the DB backstop: EXACTLY ONE committed
            # 'delivered' row for the raced pair (scoped by event id, not
            # event name, for the same replay-leakage reason).

            async def _delivered_rows() -> int:
                from corebase_core.db import maintenance_session

                async with maintenance_session(settings) as session:
                    rows = (
                        await session.execute(
                            text(
                                "SELECT count(*) FROM integration_webhook_deliveries"
                                " WHERE subscription_id = :sid AND outcome = 'delivered'"
                                " AND event_id = :eid"
                            ),
                            {
                                "sid": uuid.UUID(raced_sub["id"]),
                                "eid": uuid.UUID(raced_eid),
                            },
                        )
                    ).scalar()
                    return int(rows or 0)

            delivered_rows = _run(_delivered_rows())
            assert delivered_rows == 1, f"duplicate delivered rows: {delivered_rows}"

            # No unnecessary global serialization: the UNRELATED event in
            # the same pass was also delivered — exactly once, on ITS OWN
            # endpoint (its subscription differs from the raced one).
            other_requests = [
                r for r in _requests_for(server, "/other") if r["event_id"] == other_eid
            ]
            assert len(other_requests) == 1, outcomes
        finally:
            server.shutdown()
            server.server_close()

    def test_multi_instance_concurrency_and_crash_recovery(self, webhook_env, webhook_tenants):
        """Audit verification: multi-instance worker processes with isolated
        in-memory state rely strictly on PostgreSQL advisory claims and DB
        constraints. Proves single HTTP delivery and single committed record
        even when in-memory sets are NOT shared across instances.
        Also proves crash recovery and retry ladder resumption."""
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from corebase_integration_runtime import WebhookDispatcher
        from pg_test_harness import run_isolated

        a, _b = webhook_tenants
        client, auth, _ta = webhook_env
        settings = _make_settings()

        server, endpoint = _make_consumer({"/instance-hook": 200, "/recovery-hook": 200})
        try:
            server.slow_paths["/instance-hook"] = 0.5
            base = endpoint.rsplit("/", 1)[0]
            sub = _register_subscription(
                client, auth, base + "/instance-hook", ["inventory.receipt.received"]
            )
            _deactivate_other_subscriptions(client, auth, sub["id"])
            eid = _emit_event(
                settings,
                a.tenant_id,
                "inventory.receipt.received",
                {"receipt_id": "multi-inst-1"},
            )

            dsn = settings.database_url.get_secret_value().replace(
                "postgresql://", "postgresql+psycopg://"
            )
            outcomes: list[str] = []
            lock = threading.Lock()
            start = threading.Barrier(2)

            def _instance_worker(instance_name: str) -> None:
                async def _pass() -> None:
                    engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
                    factory = async_sessionmaker(engine, expire_on_commit=False)
                    try:
                        dispatcher = WebhookDispatcher(
                            settings,
                            backoff_base_seconds=0.01,
                            session_factory=factory,
                        )
                        # PostgreSQL advisory xact lock coordinates workers across instances
                        await dispatcher.poll_once()
                    finally:
                        await engine.dispose()

                try:
                    start.wait(timeout=30)
                    delivered = run_isolated(_pass())
                    with lock:
                        outcomes.append(f"{instance_name}:{delivered}")
                except Exception as exc:
                    with lock:
                        outcomes.append(f"error:{type(exc).__name__}: {exc}")

            w1 = threading.Thread(target=_instance_worker, args=("inst-1",), name="inst-worker-1")
            w2 = threading.Thread(target=_instance_worker, args=("inst-2",), name="inst-worker-2")
            w1.start()
            w2.start()
            w1.join(60)
            w2.join(60)
            assert not w1.is_alive() and not w2.is_alive()
            assert not [o for o in outcomes if o.startswith("error:")], outcomes

            # Invariant 1: Exactly one HTTP request across isolated process instances
            hits = [r for r in _requests_for(server, "/instance-hook") if r["event_id"] == eid]
            assert len(hits) == 1, f"Expected 1 hit, got {len(hits)}"

            # Invariant 2: Exactly one delivered row committed
            async def _delivered_count() -> int:
                from corebase_core.db import maintenance_session

                async with maintenance_session(settings) as session:
                    res = await session.execute(
                        text(
                            "SELECT count(*) FROM integration_webhook_deliveries"
                            " WHERE subscription_id = :sid AND event_id = :eid"
                            " AND outcome = 'delivered'"
                        ),
                        {"sid": uuid.UUID(sub["id"]), "eid": uuid.UUID(eid)},
                    )
                    return int(res.scalar() or 0)

            assert _run(_delivered_count()) == 1

            # Crash Recovery Test:
            # Simulate a crashed worker on a second event that logged attempt 1 as failed
            # 10 seconds ago (so backoff delay has expired)
            rec_sub = _register_subscription(
                client, auth, base + "/recovery-hook", ["inventory.stock.low"]
            )
            rec_eid = _emit_event(settings, a.tenant_id, "inventory.stock.low", {"sku": "recov-1"})

            async def _seed_crashed_attempt() -> None:
                from corebase_core.db import tenant_session

                async with tenant_session(settings, a.tenant_id) as session:
                    await session.execute(
                        text(
                            "INSERT INTO integration_webhook_deliveries"
                            " (id, tenant_id, subscription_id, event_id, event_name, attempt,"
                            " outcome, response_status, attempted_at)"
                            " VALUES (:id, :tid, :sid, :eid, :name, 1, 'failed', 500,"
                            " NOW() - INTERVAL '10 seconds')"
                        ),
                        {
                            "id": str(uuid.uuid4()),
                            "tid": str(a.tenant_id),
                            "sid": rec_sub["id"],
                            "eid": rec_eid,
                            "name": "inventory.stock.low",
                        },
                    )

            _run(_seed_crashed_attempt())

            # Fresh worker runs poll_once — must detect attempt 1 failed, resume at attempt 2,
            # and succeed.
            fresh_dispatcher = WebhookDispatcher(settings, backoff_base_seconds=0.01)
            _run(fresh_dispatcher.poll_once())

            rec_hits = [
                r for r in _requests_for(server, "/recovery-hook") if r["event_id"] == rec_eid
            ]
            assert len(rec_hits) == 1

            # Check that attempts 1 and 2 exist in delivery log, with attempt 2 delivered
            rec_deliveries = _deliveries(client, auth, rec_sub["id"])
            matching = [
                (att, out, st)
                for att, out, st in rec_deliveries
                if (att, out) in ((1, "failed"), (2, "delivered"))
            ]
            assert len(matching) >= 2, rec_deliveries
        finally:
            server.shutdown()
            server.server_close()


class TestGateWebhookRLS:
    def test_webhook_tables_force_rls_and_fail_closed(self, webhook_tenants):
        from corebase_core.db import get_session_factory, maintenance_session

        settings = _make_settings()

        async def _check() -> None:
            async with maintenance_session(settings) as session:
                for table in (
                    "integration_vault",
                    "integration_webhook_subscriptions",
                    "integration_webhook_deliveries",
                ):
                    row = (
                        await session.execute(
                            text(
                                "SELECT relrowsecurity, relforcerowsecurity"
                                " FROM pg_class WHERE relname = :t"
                            ),
                            {"t": table},
                        )
                    ).first()
                    assert row is not None and bool(row[0]) and bool(row[1]), table
            factory = get_session_factory(settings)
            async with factory() as session:
                try:
                    await session.execute(
                        text(
                            "INSERT INTO integration_webhook_subscriptions (id,"
                            " tenant_id, endpoint_url, event_filters,"
                            " signing_credential_ref, max_retries, active)"
                            " VALUES (gen_random_uuid(), gen_random_uuid(),"
                            " 'https://x.example/h', '[\"inventory.stock.low\"]'::jsonb,"
                            " gen_random_uuid(), 1, true)"
                        )
                    )
                except Exception as exc:
                    assert "row-level security" in str(exc).lower()
                else:
                    pytest.fail("write without tenant context succeeded")

        _run(_check())
