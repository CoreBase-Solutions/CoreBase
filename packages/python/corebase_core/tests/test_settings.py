"""Settings unit tests — Phase 6 posture (fail-closed production vault key;
webhook SSRF default-deny)."""

from __future__ import annotations

import base64

import pytest


@pytest.mark.parametrize(
    "values",
    [
        {"db_pool_size": 0},
        {"db_max_overflow": -1},
        {"db_pool_timeout": 0},
        {"jobs_poll_seconds": 0},
        {"outbox_batch_size": 0},
        {"session_lifetime_minutes": 0},
        {"argon2_memory_cost": 0},
        {"modules": ["unknown"]},
    ],
)
def test_invalid_operational_settings_fail_before_startup(values):
    from pydantic import ValidationError

    from corebase_core.settings import Settings

    with pytest.raises(ValidationError):
        Settings(**values)


class TestProductionVaultKeyFailsClosed:
    def test_dev_key_refused_in_production(self):
        from corebase_core.settings import Settings

        with pytest.raises(Exception) as excinfo:
            Settings(env="production")  # default vault key + production env
        assert "COREBASE_VAULT_KEY" in str(excinfo.value)

    def test_default_dev_key_is_refused_in_production(self):
        """Drift guard: whatever the dev/test default is, production must
        refuse that exact value.

        The fail-closed check and the built-in default must never diverge
        (e.g. if only one side is changed in the future) — this test fails
        before a deterministic default could ever be accepted in production.
        """
        from corebase_core.settings import Settings

        dev_default = Settings(env="development").vault_key.get_secret_value()
        assert dev_default  # a built-in default exists in dev/test
        with pytest.raises(Exception) as excinfo:
            Settings(env="production", vault_key=dev_default)
        assert "COREBASE_VAULT_KEY" in str(excinfo.value)

    def test_missing_key_refused_in_production(self):
        from corebase_core.settings import Settings

        with pytest.raises(Exception) as excinfo:
            Settings(env="production", vault_key="")  # empty key
        assert "COREBASE_VAULT_KEY" in str(excinfo.value)

    @pytest.mark.parametrize(
        "bad_key",
        ("not-base64!!!", base64.b64encode(b"short").decode()),
    )
    def test_malformed_key_refused_in_production(self, bad_key):
        from corebase_core.settings import Settings

        with pytest.raises(Exception) as excinfo:
            Settings(env="production", vault_key=bad_key)
        assert "COREBASE_VAULT_KEY" in str(excinfo.value)

    def test_valid_32byte_key_accepted_in_production(self):
        from corebase_core.settings import Settings

        good = base64.b64encode(b"P" * 32).decode()
        settings = Settings(env="production", vault_key=good)
        assert settings.vault_key.get_secret_value() == good

    def test_dev_env_keeps_default_key(self):
        from corebase_core.settings import Settings

        settings = Settings(env="development")
        assert settings.vault_key.get_secret_value().startswith("Y29yZWJhc2Ut")


class TestWebhookSsrfDefaultDeny:
    def test_private_networks_disabled_by_default(self):
        from corebase_core.settings import Settings

        assert Settings(env="development").webhook_allow_private_networks is False

    def test_endpoint_policy_refuses_metadata_and_http_by_default(self):
        from corebase_core.webhooks import WebhookError, _check_endpoint

        with pytest.raises(WebhookError):
            _check_endpoint("https://169.254.169.254/latest/meta-data/")
        with pytest.raises(WebhookError):
            _check_endpoint("http://consumer.example/hook")

    def test_endpoint_policy_admits_loopback_http_behind_flag(self, monkeypatch):
        from corebase_core.webhooks import _check_endpoint

        monkeypatch.setenv("COREBASE_WEBHOOK_ALLOW_PRIVATE_NETWORKS", "true")
        from corebase_core.settings import get_settings

        get_settings.cache_clear()
        try:
            assert _check_endpoint("http://127.0.0.1:9/hook")
        finally:
            get_settings.cache_clear()

    def test_endpoint_policy_https_passthrough(self):
        from corebase_core.webhooks import _check_endpoint

        assert _check_endpoint("https://consumer.example/hook")


class TestDatabasePoolConfiguration:
    """FINDING-08: Database connection pool configuration and lifecycle."""

    def test_pool_defaults(self):
        from corebase_core.settings import Settings

        settings = Settings(env="development")
        assert settings.db_pool_size == 5
        assert settings.db_max_overflow == 5
        assert settings.db_pool_timeout == 30.0
        assert settings.db_pool_recycle == 1800

    def test_pool_overrides_via_env(self, monkeypatch):
        from corebase_core.settings import Settings

        monkeypatch.setenv("COREBASE_DB_POOL_SIZE", "15")
        monkeypatch.setenv("COREBASE_DB_MAX_OVERFLOW", "25")
        monkeypatch.setenv("COREBASE_DB_POOL_TIMEOUT", "45.5")
        monkeypatch.setenv("COREBASE_DB_POOL_RECYCLE", "3600")

        settings = Settings(env="development")
        assert settings.db_pool_size == 15
        assert settings.db_max_overflow == 25
        assert settings.db_pool_timeout == 45.5
        assert settings.db_pool_recycle == 3600

    def test_engine_receives_configured_pool_parameters(self, monkeypatch):
        from unittest.mock import MagicMock

        import corebase_core.db as db
        from corebase_core.settings import Settings

        mock_create = MagicMock(return_value=MagicMock())
        monkeypatch.setattr(db, "create_async_engine", mock_create)
        monkeypatch.setattr(db, "_engines", {})

        settings = Settings(
            env="development",
            db_pool_size=12,
            db_max_overflow=8,
            db_pool_timeout=15.0,
            db_pool_recycle=900,
        )

        engine = db.get_engine(settings)
        assert engine is not None
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["pool_size"] == 12
        assert kwargs["max_overflow"] == 8
        assert kwargs["pool_timeout"] == 15.0
        assert kwargs["pool_recycle"] == 900
        assert kwargs["pool_pre_ping"] is True
