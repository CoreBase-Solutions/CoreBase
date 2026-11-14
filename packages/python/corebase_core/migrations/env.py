"""Alembic environment — migrator role only (the single RLS bypass path).

Revision lineage lives in ``versions/``; the migrator URL comes from
``COREBASE_DATABASE_MIGRATOR_URL``. The runtime role NEVER runs migrations.
"""

from configparser import NoSectionError
from contextlib import suppress
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from corebase_core.db_base import Base
from corebase_core.settings import get_settings

config = context.config

# The programmatic runner (runner.py) supplies a minimal INI without logging
# sections; only configure logging when the INI actually carries them.
if config.config_file_name is not None:  # pragma: no cover - env-dependent
    with suppress(KeyError, NoSectionError):
        fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migrator_url() -> str:
    """Resolve the migrator DSN for this Alembic invocation.

    Order of authority:
    1. ``Config.attributes["corebase_migrator_url"]`` — the programmatic
       runner's per-invocation override (test harness bootstraps an ephemeral
       cluster without touching process state);
    2. cached ``COREBASE_*`` settings (CLI/production path).

    The attribute channel is deliberate: an env-var override silently lost
    against the ``lru_cache``d settings object, so a second harness cluster in
    the same process was migrated against the first cluster's DSN (real bug,
    caught by the combined gate run).
    """
    override = config.attributes.get("corebase_migrator_url")
    if override is not None:
        return str(override).replace("postgresql://", "postgresql+psycopg://")
    url = get_settings().database_migrator_url.get_secret_value()
    return url.replace("postgresql://", "postgresql+psycopg://")


def run_migrations_offline() -> None:
    context.configure(
        url=_migrator_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _migrator_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():  # pragma: no cover
    run_migrations_offline()
else:  # pragma: no cover
    run_migrations_online()
