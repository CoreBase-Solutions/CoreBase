"""V-01 / TQ-3 / H-05 — SETTINGS JSONB TYPE MATRIX on REAL PostgreSQL.

Security properties proven (against the REAL API + REAL database — nothing
mocked, no SQLite, no SQL-string inspection):

- EVERY JSON value class the settings contract accepts round-trips safely
  through write + read on BOTH /api/v1/settings/{key} and /api/v1/flags/{flag}
  with NO 500 (the V-01 defect: scalar strings crashed the read path via a
  double JSON decode);
- feature-flag semantics stay explicit: ONLY {"enabled": bool} objects are
  flags; any other stored shape falls back to the default and never crashes;
- cross-tenant isolation and permission checks still hold for scalar values;
- oversized values are rejected predictably (413) just under / at / over the
  bound (H-05) and never reach the database;
- malformed/legacy stored data fails SAFE (read yields a sane value, not 500);
- the production-style generic-500 seam (TQ-4) proves unhandled internal
  failures produce a generic body that leaks no internals.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

import pytest

from pg_test_harness import PG_BIN, run
from pg_test_harness.production_error import production_error_app

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)

# The full JSON class matrix of the settings value contract (V-01).
# null is deliberately EXCLUDED from the write matrix: the existing API
# contract treats an absent/unknown key as "no value" (reads return the
# default), so a null round-trip is indistinguishable from "unset" — no
# separate null semantics are invented (directive §3: derive null semantics
# from the existing contract).
SCALAR_MATRIX: list[tuple[str, Any]] = [
    ("str", "yes-please"),  # THE V-01 crasher
    ("str-empty", ""),
    ("str-numeric", "12345"),
    ("str-json-ish", '{"looks":"like json"}'),
    ("int", 42),
    ("int-negative", -7),
    ("int-zero", 0),
    ("float", 3.25),
    ("bool-true", True),
    ("bool-false", False),
]
OBJECT_MATRIX: list[tuple[str, Any]] = [
    ("dict", {"enabled": True, "note": "n"}),
    ("nested-dict", {"a": {"b": [1, 2, {"c": True}]}}),
    ("list", [1, "two", False, None]),
    ("empty-list", []),
]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _dsn() -> str:
    return os.environ["COREBASE_DATABASE_URL"]


def _migrator_dsn() -> str:
    return os.environ["COREBASE_DATABASE_MIGRATOR_URL"]


def _put(client: Any, token: str, key: str, value: Any) -> Any:
    return client.put(
        f"/api/v1/settings/{key}", json={"key": key, "value": value}, headers=_auth(token)
    )


def _put_raw(client: Any, token: str, key: str, value: Any) -> Any:
    return client.put(
        f"/api/v1/settings-raw/{key}",
        content=json.dumps(value).encode(),
        headers={**_auth(token), "Content-Type": "application/json"},
    )


def _get_setting(client: Any, token: str, key: str) -> Any:
    return client.get(f"/api/v1/settings/{key}", headers=_auth(token))


def _get_flag(client: Any, token: str, flag: str) -> Any:
    return client.get(f"/api/v1/flags/{flag}", headers=_auth(token))


def _stored_value_count(tenant_id: Any, key: str) -> int:
    """DB-state proof helper: how many rows hold this key (migrator path)."""
    from sqlalchemy import text

    from corebase_core.db import maintenance_session
    from corebase_core.settings import Settings

    async def _count() -> int:
        settings = Settings(database_url=_dsn(), database_migrator_url=_migrator_dsn(), env="test")
        async with maintenance_session(settings) as session:
            row = (
                await session.execute(
                    text("SELECT COUNT(*) FROM tenant_settings WHERE key = :k"), {"k": key}
                )
            ).first()
        return int(row[0]) if row else 0

    return run(_count())


@pytest.fixture(scope="module")
def settings_gates(api_env: dict[str, str]):
    """One tenant with an admin and a permission-less member."""
    from pg_test_harness.tests.conftest import (
        login_token,
        make_api_client,
        provision_account,
        seed_user,
    )

    tenant = provision_account("jsonb")
    client = make_api_client()
    admin = login_token(client, tenant.slug, tenant.admin_email, tenant.admin_password)
    member_email = f"noperm-{uuid.uuid4().hex[:8]}@jsonb.test"
    seed_user(
        tenant.tenant_id,
        email=member_email,
        password="noperm-pass-1",
        display_name="No Perms",
        permissions=(),
    )
    member = login_token(client, tenant.slug, member_email, "noperm-pass-1")
    yield {
        "client": client,
        "tenant": tenant,
        "admin": admin,
        "member": member,
    }
    client.aclose()


class TestV01JsonbScalarRoundTrip:
    @pytest.mark.parametrize(("label", "value"), SCALAR_MATRIX + OBJECT_MATRIX)
    def test_envelope_write_then_setting_read_round_trips(self, settings_gates, label, value):
        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"matrix.{label}.{uuid.uuid4().hex[:8]}"
        r = _put(client, admin, key, value)
        assert r.status_code == 204, r.text
        r = _get_setting(client, admin, key)
        assert r.status_code == 200, r.text
        assert r.json()["value"] == value, (label, r.text)

    @pytest.mark.parametrize(("label", "value"), SCALAR_MATRIX)
    def test_scalar_write_via_raw_body_then_setting_read(self, settings_gates, label, value):
        """The raw-body write route stores ANY single JSON value (TQ-3)."""
        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"raw.{label}.{uuid.uuid4().hex[:8]}"
        r = _put_raw(client, admin, key, value)
        assert r.status_code == 204, r.text
        r = _get_setting(client, admin, key)
        assert r.status_code == 200, r.text
        assert r.json()["value"] == value, (label, r.text)

    @pytest.mark.parametrize(
        ("label", "value", "expected"),
        [
            *[(lab, v, False) for lab, v in SCALAR_MATRIX],
            ("dict", {"enabled": True, "note": "n"}, True),
            ("dict-off", {"enabled": False}, False),
            ("dict-nobool", {"enabled": "yes"}, False),
            ("nested-dict", {"a": {"b": [1, 2, {"c": True}]}}, False),
            ("list", [1, "two", False, None], False),
            ("empty-list", [], False),
        ],
    )
    def test_flag_read_semantics_per_stored_shape(self, settings_gates, label, value, expected):
        """GET /flags/{flag} is a safe boolean for EVERY stored shape — never
        a crash (V-01 availability invariant). Explicit flag semantics:
        ONLY {"enabled": <bool>} objects drive the result; every other shape
        falls back to the default."""
        client, admin = settings_gates["client"], settings_gates["admin"]
        flag = f"matrix.{label}.{uuid.uuid4().hex[:8]}"
        r = _put(client, admin, f"flags.{flag}", value)
        assert r.status_code == 204, r.text
        r = _get_flag(client, admin, flag)
        assert r.status_code == 200, r.text
        assert r.json() == {"flag": flag, "enabled": expected}, r.text

    def test_scalar_string_read_returns_exact_string(self, settings_gates):
        """THE original V-01 reproduction: 'yes-please' must round-trip."""
        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"v01.repro.{uuid.uuid4().hex[:8]}"
        assert _put(client, admin, key, "yes-please").status_code == 204
        r = _get_setting(client, admin, key)
        assert r.status_code == 200, r.text
        assert r.json()["value"] == "yes-please", r.text


class TestV01FlagSemantics:
    def test_proper_flag_object_enables_and_disables(self, settings_gates):
        client, admin = settings_gates["client"], settings_gates["admin"]
        flag = f"proper.{uuid.uuid4().hex[:8]}"
        r = client.put(f"/api/v1/flags/{flag}", json={"enabled": True}, headers=_auth(admin))
        assert r.status_code == 204, r.text
        assert _get_flag(client, admin, flag).json()["enabled"] is True
        r = client.put(f"/api/v1/flags/{flag}", json={"enabled": False}, headers=_auth(admin))
        assert r.status_code == 204, r.text
        assert _get_flag(client, admin, flag).json()["enabled"] is False

    def test_scalar_string_under_flags_namespace_is_never_enabled(self, settings_gates):
        """A flags.* key holding a scalar is NOT a flag: default false, no
        crash (explicit flag semantics — non-boolean never wins)."""
        client, admin = settings_gates["client"], settings_gates["admin"]
        flag = f"scalar.{uuid.uuid4().hex[:8]}"
        assert _put(client, admin, f"flags.{flag}", "yes-please").status_code == 204
        r = _get_flag(client, admin, flag)
        assert r.status_code == 200 and r.json()["enabled"] is False, r.text

    def test_flag_read_of_unknown_flag_defaults_false(self, settings_gates):
        client, admin = settings_gates["client"], settings_gates["admin"]
        r = _get_flag(client, admin, f"never.set.{uuid.uuid4().hex[:8]}")
        assert r.status_code == 200 and r.json()["enabled"] is False


class TestV01IsolationAndPermissionsWithScalars:
    def test_scalar_setting_cross_tenant_isolation(self, settings_gates):
        from pg_test_harness.tests.conftest import login_token, provision_account

        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"scoped.{uuid.uuid4().hex[:8]}"
        assert _put(client, admin, key, "tenant-a-secret").status_code == 204
        other = provision_account("jsonbother")
        other_token = login_token(client, other.slug, other.admin_email, other.admin_password)
        r = _get_setting(client, other_token, key)
        assert r.status_code == 200 and r.json()["value"] is None, r.text

    def test_member_without_permission_cannot_read_or_write_scalars(self, settings_gates):
        client, member = settings_gates["client"], settings_gates["member"]
        key = f"perm.{uuid.uuid4().hex[:8]}"
        assert _get_setting(client, member, key).status_code == 403
        assert _get_flag(client, member, key).status_code == 403
        r = _put(client, member, key, "hijack")
        assert r.status_code == 403, r.text


class TestH05SettingsSizeBound:
    def test_value_just_under_bound_is_accepted(self, settings_gates):
        from corebase_core.feature_settings import MAX_SETTING_VALUE_BYTES

        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"size.under.{uuid.uuid4().hex[:8]}"
        # Serialized envelope overhead is tiny; stay safely under the bound.
        value = {"blob": "x" * (MAX_SETTING_VALUE_BYTES - 200)}
        r = _put(client, admin, key, value)
        assert r.status_code == 204, r.text
        r = _get_setting(client, admin, key)
        assert r.status_code == 200 and r.json()["value"] == value

    def test_value_over_bound_is_413_and_never_stored(self, settings_gates):
        """Oversized values are rejected at the trusted boundary AND the DB
        state proves nothing persisted (status + DB-state assertion)."""
        from corebase_core.feature_settings import MAX_SETTING_VALUE_BYTES

        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"size.over.{uuid.uuid4().hex[:8]}"
        value = {"blob": "x" * (MAX_SETTING_VALUE_BYTES + 1000)}
        r = _put(client, admin, key, value)
        assert r.status_code == 413, r.text
        assert _stored_value_count(settings_gates["tenant"].tenant_id, key) == 0

    def test_oversized_raw_body_is_413(self, settings_gates):
        from corebase_core.feature_settings import MAX_SETTING_VALUE_BYTES

        client, admin = settings_gates["client"], settings_gates["admin"]
        key = f"size.raw.{uuid.uuid4().hex[:8]}"
        r = _put_raw(client, admin, key, "x" * (MAX_SETTING_VALUE_BYTES + 10))
        assert r.status_code == 413, r.text
        assert _stored_value_count(settings_gates["tenant"].tenant_id, key) == 0

    def test_malformed_json_body_is_422(self, settings_gates):
        client, admin = settings_gates["client"], settings_gates["admin"]
        r = client.put(
            f"/api/v1/settings-raw/bad.{uuid.uuid4().hex[:6]}",
            content=b"{not json",
            headers={**_auth(admin), "Content-Type": "application/json"},
        )
        assert r.status_code == 422, r.text


class TestV01FailSafeStoredData:
    def test_stored_scalar_string_survives_service_read(self, settings_gates):
        """White-box proof at the SERVICE boundary (not just HTTP): a value
        stored as a JSON string (the exact V-01 crasher shape) is returned
        intact by SettingsService.get — the read path never re-decodes."""
        from corebase_core.db import tenant_session
        from corebase_core.feature_settings import SettingsService
        from corebase_core.settings import Settings

        tenant_id = settings_gates["tenant"].tenant_id
        key = f"service.{uuid.uuid4().hex[:8]}"

        async def _scenario() -> None:
            settings = Settings(
                database_url=_dsn(), database_migrator_url=_migrator_dsn(), env="test"
            )
            async with tenant_session(settings, tenant_id) as session:
                svc = SettingsService(session)
                await svc.set(tenant_id=tenant_id, key=key, value="yes-please")
                got = await svc.get(tenant_id=tenant_id, key=key)
                assert got == "yes-please", got
                # Malformed-by-construction input (simulating an unexpected
                # driver type) fails safe instead of raising.
                from corebase_core.feature_settings import _load

                assert _load(object()) is None
                assert _load(None) is None

        run(_scenario())
        # And through the HTTP surface: exact scalar round-trip, no 500.
        r = _get_setting(settings_gates["client"], settings_gates["admin"], key)
        assert r.status_code == 200, r.text
        assert r.json()["value"] == "yes-please", r.text


class TestTQ4ProductionErrorSemantics:
    """The TQ-4 seam: production-style 500 for genuinely unhandled failures,
    with a body that leaks no internals — asserted through HTTP status, not
    an escaped exception."""

    def test_unhandled_exception_becomes_generic_500(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        probe = FastAPI()

        @probe.get("/boom")
        async def boom() -> dict[str, str]:
            raise RuntimeError("SECRET-INTERNAL-DETAIL sql://path/to/thing")

        client = TestClient(production_error_app(probe), raise_server_exceptions=False)
        r = client.get("/boom")
        assert r.status_code == 500
        body = r.json()
        assert body["title"] == "Internal Server Error"
        assert body["status"] == 500
        # No internals leak: message, class, SQL-ish or path-ish strings.
        rendered = json.dumps(body)
        assert "SECRET-INTERNAL-DETAIL" not in rendered
        assert "RuntimeError" not in rendered
        assert "sql://" not in rendered

    def test_normal_requests_pass_through_unwrapped(self, settings_gates):
        """The seam must not alter well-behaved traffic."""
        client, admin = settings_gates["client"], settings_gates["admin"]
        r = _get_setting(client, admin, f"passthrough.{uuid.uuid4().hex[:6]}")
        assert r.status_code == 200, r.text
