"""Alembic migration environment using the privileged migrator role."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from corebase.core import models as _core_models  # noqa: F401
from corebase.core.config import get_settings
from corebase.core.db import Base
from corebase.modules.accounting import models as _acct_models  # noqa: F401
from corebase.modules.crm import models as _crm_models  # noqa: F401
from corebase.modules.education import models as _edu_models  # noqa: F401
from corebase.modules.inventory import models as _inv_models  # noqa: F401
from corebase.modules.invoicing import models as _invoicing_models  # noqa: F401
from corebase.modules.purchase import models as _purchase_models  # noqa: F401
from corebase.modules.sales import models as _sales_models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migrator_url() -> str:
    override = config.get_main_option("sqlalchemy.url")
    if override:
        return override
    return get_settings().migrator_sqlalchemy_url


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
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _migrator_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
