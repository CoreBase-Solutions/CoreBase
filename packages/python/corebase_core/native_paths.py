"""Grant only the current Windows identity access to its own native data paths.

Windows tempfile ACLs can name the Administrators group as owner. PostgreSQL's
restricted child process drops that group, so inherited administrator access is
insufficient even though the parent created the file. Do not grant other users.
"""

import csv
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _windows_user_sid() -> str:
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    result = subprocess.run(
        [str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        capture_output=True,
        check=True,
        timeout=15,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    rows = list(csv.reader(result.stdout.decode(errors="replace").splitlines()))
    if len(rows) != 1 or len(rows[0]) != 2 or not re.fullmatch(r"S-1-[0-9-]+", rows[0][1]):
        raise RuntimeError("Could not determine the current Windows identity")
    return rows[0][1]


def grant_native_owner_access(path: Path, *, recursive: bool = False) -> None:
    """Keep native child access to a caller-created path; a no-op off Windows."""
    if os.name != "nt":
        return
    path = path.resolve(strict=True)
    rights = "(OI)(CI)F" if path.is_dir() else "F"
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    command = [
        str(system / "icacls.exe"),
        str(path),
        "/grant",
        f"*{_windows_user_sid()}:{rights}",
        "/Q",
    ]
    if recursive:
        command.append("/T")
    subprocess.run(
        command,
        capture_output=True,
        check=True,
        timeout=15,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
