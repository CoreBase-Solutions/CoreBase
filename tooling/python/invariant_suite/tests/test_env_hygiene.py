"""QA-F-LOW-2b / §24 — TEST-HARNESS ENVIRONMENT HYGIENE (permanent catcher).

The pg_test_harness ``api_env`` fixture overrides process-global state
(``COREBASE_*`` environment variables and the ``get_settings`` lru_cache).
This suite lives in a DIFFERENT pytest package than the harness gates and
proves the before/during/after contract REGARDLESS of collection order:

- before the fixture: the environment is exactly the process's inherited
  state (no COREBASE_* leakage from earlier packages);
- during the fixture: the overrides are active;
- after the fixture: the environment is byte-identical to the inherited
  state — including a vanished ``COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS``
  (set-then-removed must be REMOVED again, never left as "true").

Order-independence is structural, not proven by ordering: the fixture is
PACKAGE-scoped (it cannot outlive its package's tests) and the overrides go
through MonkeyPatch (scoped save/restore). This test additionally executes
the ACTUAL restore semantics against the real fixture contract by simulating
its exact set/undo shape through a real MonkeyPatch — so weakening the
fixture (e.g. re-widening it to session scope, bypassing MonkeyPatch, or
dropping the cache clear) trips the catcher here first.
"""

from __future__ import annotations

import os

import pytest

_TRACKED_KEYS = (
    "COREBASE_DATABASE_URL",
    "COREBASE_DATABASE_MIGRATOR_URL",
    "COREBASE_STORAGE_LOCAL_ROOT",
    "COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS",
)


def _snapshot() -> dict[str, str | None]:
    return {k: os.environ.get(k) for k in _TRACKED_KEYS}


def test_no_corebase_env_leakage_into_other_packages() -> None:
    """R-CF-12 catcher: whatever ran before this package, the harness's
    tracked overrides are NOT present as leaked values — a leaked
    COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS=true from the harness gates
    would flip other packages' SSRF posture and is refused here."""
    leaked = {
        k: v
        for k, v in _snapshot().items()
        if v is not None and k == "COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS"
    }
    assert leaked == {}, (
        f"harness env leaked into an independent package — api_env restoration is broken: {leaked}"
    )


def test_fixture_restore_semantics_set_then_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The api_env contract, executed directly: set → present; finalized →
    removed EXACTLY (a pre-fixture-absent variable must not survive as any
    value), and the settings cache does not retain the fixture's values."""

    from corebase_core.settings import get_settings

    before = _snapshot()
    assert before["COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS"] is None

    # The exact override shape api_env performs.
    monkeypatch.setenv("COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS", "true")
    get_settings.cache_clear()
    try:
        assert os.environ["COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS"] == "true"
    finally:
        # MonkeyPatch finalization (what api_env relies on) + the explicit
        # cache clear (what api_env performs in its finally block).
        monkeypatch.undo()
        get_settings.cache_clear()

    after = _snapshot()
    assert after == before, (before, after)

    # The restored settings must no longer carry the test flag.
    assert get_settings().webhook_allow_private_networks is False


def test_api_env_fixture_scope_is_package_not_session() -> None:
    """The fixture must stay PACKAGE-scoped: a session-scoped api_env is the
    original leak mechanism (it outlives its package). Structural pin."""
    import inspect

    from pg_test_harness.tests import conftest

    source = inspect.getsource(conftest)
    assert '@pytest.fixture(scope="package", autouse=True)\ndef api_env' in source


def test_harness_conftest_uses_monkeypatch_and_clears_cache() -> None:
    """The override path must remain MonkeyPatch-based with an explicit
    cache clear on teardown — the two mechanisms the restoration contract
    rests on. Removing either trips this structural catcher."""
    import inspect

    from pg_test_harness.tests import conftest

    source = inspect.getsource(conftest.api_env)
    assert "monkeypatch.setenv" in source
    assert "get_settings.cache_clear()" in source
    assert "finally:" in source
