"""Run with python -m team_check [--base origin/main]."""

import argparse
import subprocess
from pathlib import Path

from . import check_repository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Immutable published migration baseline (PR base commit)")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        errors = check_repository(args.root.resolve(), args.base)
    except (OSError, subprocess.CalledProcessError, UnicodeError) as exc:
        parser.exit(2, f"Cannot verify migration history: {exc}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print("Team checks passed: one linear migration history; published revisions preserved.")


if __name__ == "__main__":
    main()
