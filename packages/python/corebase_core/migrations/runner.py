"""Programmatic Alembic runner (migrator role only).

Used by the integration/RLS test suite to bootstrap an isolated test
database through the REAL migration chain — never by the runtime role.
"""

import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config

_MIGRATIONS_DIR = Path(__file__).resolve().parent


def run_migrations(url: str | None = None) -> None:
    """Apply the full migration chain via the migrator role.

    ``url`` overrides ``COREBASE_DATABASE_MIGRATOR_URL`` (used by the test
    harness to point at an ephemeral cluster). The override is passed to
    Alembic through ``Config.attributes`` — NOT through the environment:
    ``env.py`` resolves the URL from cached settings when no attribute is
    present, and an env-var override would silently lose against that cache
    (and leak the override into the process environment). Attributes are
    per-invocation, so concurrent/sequential runs against different clusters
    each target exactly the DSN they were given.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".ini", delete=False) as ini_file:
        ini_file.write(
            "[alembic]\n"
            f"script_location = {_MIGRATIONS_DIR.as_posix()}\n"
            "prepend_sys_path = .\n"
            "path_separator = os\n"
        )
        ini_path = ini_file.name
    cfg = Config(ini_path)
    if url is not None:
        cfg.attributes["corebase_migrator_url"] = url
    try:
        command.upgrade(cfg, "head")
    finally:
        Path(ini_path).unlink(missing_ok=True)


__all__ = ["run_migrations"]
