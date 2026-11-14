"""Native whole-install backup/restore. Covers current and future module tables."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

from corebase_core.settings import Settings, get_settings


def binaries() -> Path:
    configured = os.environ.get("COREBASE_PG_BIN")
    if configured:
        return Path(configured)
    installed = shutil.which("pg_dump")
    if installed:
        return Path(installed).parent
    import postgresql_binaries

    return Path(postgresql_binaries.bin())


def pg_env(dsn: str) -> dict[str, str]:
    fields = {
        "dbname": "PGDATABASE",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "host": "PGHOST",
        "port": "PGPORT",
        "sslmode": "PGSSLMODE",
        "sslrootcert": "PGSSLROOTCERT",
        "sslcert": "PGSSLCERT",
        "sslkey": "PGSSLKEY",
        "connect_timeout": "PGCONNECT_TIMEOUT",
        "options": "PGOPTIONS",
        "hostaddr": "PGHOSTADDR",
    }
    parts = conninfo_to_dict(dsn)
    unknown = set(parts) - set(fields)
    if unknown:
        raise ValueError("Unsupported backup connection options: " + ", ".join(sorted(unknown)))
    result = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    result.update({fields[key]: str(value) for key, value in parts.items() if value is not None})
    result.setdefault("PGCONNECT_TIMEOUT", "10")
    return result


def command(tool: str, dsn: str, *args: str) -> None:
    result = subprocess.run(
        [str(binaries() / (tool + (".exe" if os.name == "nt" else ""))), *args],
        env=pg_env(dsn),
        capture_output=True,
        text=True,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    if result.returncode:
        # Database/tool errors may contain connection details. Keep diagnostics local.
        raise RuntimeError(
            f"{tool} failed (exit {result.returncode}); check version and operator permissions"
        )


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def create_backup(settings: Settings, output: Path) -> Path:
    output = output.resolve()
    storage = Path(settings.storage_local_root).resolve()
    if output == storage or storage in output.parents:
        raise ValueError("Backup destination must be outside application storage")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    if storage.exists() and any(p.is_symlink() for p in storage.rglob("*")):
        raise ValueError("Storage symlinks must be resolved before creating a backup")
    command(
        "pg_dump",
        settings.database_migrator_url.get_secret_value(),
        "--format=custom",
        "--no-owner",
        "--file",
        str(output / "database.dump"),
    )
    if storage.exists():
        shutil.copytree(storage, output / "storage")
    else:
        (output / "storage").mkdir()
    manifest = {
        "format": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "modules": list(settings.modules),
        "files": {
            path.relative_to(output).as_posix(): checksum(path)
            for path in output.rglob("*")
            if path.is_file()
        },
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if os.name != "nt":
        for path in output.rglob("*"):
            path.chmod(0o700 if path.is_dir() else 0o600)
    return output


def verify_backup(root: Path) -> None:
    root = root.resolve()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or not isinstance(manifest.get("files"), dict):
        raise ValueError("Unsupported backup manifest")
    if any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("Backup symlinks are not supported")
    expected = set(manifest["files"])
    actual = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path != root / "manifest.json"
    }
    if expected != actual or "database.dump" not in expected:
        raise ValueError("Backup file inventory differs from its manifest")
    if not (root / "storage").is_dir():
        raise ValueError("Backup storage directory is missing")
    for name, digest in manifest["files"].items():
        path = (root / name).resolve()
        if root not in path.parents or checksum(path) != digest:
            raise ValueError("Backup integrity check failed")


def restore_backup(root: Path, target_dsn: str, storage_target: Path) -> None:
    root = root.resolve()
    verify_backup(root)
    if storage_target.exists():
        raise ValueError("Restore storage destination must not exist")
    if root == storage_target.resolve() or root in storage_target.resolve().parents:
        raise ValueError("Restore storage must be outside the backup")
    with psycopg.connect(target_dsn, connect_timeout=10) as connection:
        count = connection.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
        ).fetchone()
        if count is None or count[0] != 0:
            raise ValueError(
                "Restore database must be empty; existing databases are never overwritten"
            )
    command(
        "pg_restore",
        target_dsn,
        "--no-owner",
        "--exit-on-error",
        "--single-transaction",
        "--dbname",
        str(conninfo_to_dict(target_dsn).get("dbname", "")),
        str(root / "database.dump"),
    )
    shutil.copytree(root / "storage", storage_target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("create")
    backup.add_argument("--output", type=Path, required=True)
    backup.add_argument(
        "--application-stopped",
        action="store_true",
        help="Confirm all API and worker writes are stopped for a consistent DB/files snapshot",
    )
    verify = sub.add_parser("verify")
    verify.add_argument("path", type=Path)
    restore = sub.add_parser("restore")
    restore.add_argument("path", type=Path)
    restore.add_argument("--storage-target", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "create":
        if not args.application_stopped:
            parser.error("Stop API and workers, then supply --application-stopped")
        create_backup(get_settings(), args.output)
    elif args.command == "verify":
        verify_backup(args.path)
    else:
        dsn = os.environ.get("COREBASE_RESTORE_DATABASE_URL")
        if not dsn:
            parser.error("Set COREBASE_RESTORE_DATABASE_URL for a new, empty database")
        restore_backup(args.path, dsn, args.storage_target)
    print("Backup operation completed successfully.")


if __name__ == "__main__":
    main()
