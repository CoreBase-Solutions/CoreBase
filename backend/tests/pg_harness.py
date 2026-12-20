"""Ephemeral real PostgreSQL 16 harness for integration and RLS invariant tests."""

from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
ROLES_SQL = REPO_ROOT / "docker" / "postgres" / "init" / "01-roles.sql"


def _find_pg_bin() -> Path:
    try:
        import pgserver

        pg_bin = Path(pgserver.__file__).resolve().parent / "pginstall" / "bin"
        if (pg_bin / "postgres").exists() or (pg_bin / "postgres.exe").exists():
            return pg_bin
    except ImportError:
        pass
    system_pg = shutil.which("postgres")
    if system_pg:
        return Path(system_pg).resolve().parent
    raise RuntimeError(
        "No PostgreSQL binaries found. Install dev dependencies (pgserver) or system PostgreSQL."
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@dataclass
class EphemeralPostgres:
    data_dir: Path
    socket_dir: Path
    pg_bin: Path
    port: int
    db_name: str = "corebase"

    @property
    def app_url(self) -> str:
        return f"postgresql://corebase_app:corebase_dev@127.0.0.1:{self.port}/{self.db_name}"

    @property
    def migrator_url(self) -> str:
        return f"postgresql://corebase_migrator:corebase_dev@127.0.0.1:{self.port}/{self.db_name}"

    def start(self) -> None:
        initdb = str(self.pg_bin / "initdb")
        pg_ctl = str(self.pg_bin / "pg_ctl")
        psql = str(self.pg_bin / "psql")

        subprocess.run(
            [initdb, "-D", str(self.data_dir), "-U", "postgres", "--auth=trust", "-E", "UTF8"],
            check=True,
            capture_output=True,
            text=True,
        )
        pg_opts = (
            f"-F -h 127.0.0.1 -p {self.port}"
            if sys.platform == "win32"
            else f"-F -h 127.0.0.1 -p {self.port} -k {self.socket_dir}"
        )
        # On Windows, capture_output=True leaks pipe handles into the detached postgres.exe
        # child process and blocks subprocess.run(). Logs already go to -l postgres.log.
        subprocess.run(
            [
                pg_ctl,
                "-D",
                str(self.data_dir),
                "-o",
                pg_opts,
                "-l",
                str(self.data_dir / "postgres.log"),
                "-w",
                "start",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                psql,
                "-h",
                "127.0.0.1",
                "-p",
                str(self.port),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                f"CREATE DATABASE {self.db_name};",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                psql,
                "-h",
                "127.0.0.1",
                "-p",
                str(self.port),
                "-U",
                "postgres",
                "-d",
                self.db_name,
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                str(ROLES_SQL),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        self.apply_migrations()

    def apply_migrations(self) -> None:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option(
            "sqlalchemy.url",
            "postgresql+psycopg://" + self.migrator_url.removeprefix("postgresql://"),
        )
        command.upgrade(cfg, "head")

    def stop(self) -> None:
        pg_ctl = str(self.pg_bin / "pg_ctl")
        subprocess.run(
            [pg_ctl, "-D", str(self.data_dir), "-m", "immediate", "stop"],
            check=False,
            capture_output=True,
            text=True,
        )
        shutil.rmtree(self.data_dir.parent, ignore_errors=True)


def boot_ephemeral_postgres() -> EphemeralPostgres:
    base = Path(tempfile.mkdtemp(prefix="corebase_pg_"))
    data_dir = base / "data"
    socket_dir = base / "sock"
    socket_dir.mkdir(parents=True, exist_ok=True)
    cluster = EphemeralPostgres(
        data_dir=data_dir,
        socket_dir=socket_dir,
        pg_bin=_find_pg_bin(),
        port=_free_port(),
    )
    cluster.start()
    return cluster
