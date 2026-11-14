"""Portable entry point; team tooling is deliberately absent from production wheels."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "python"))

from team_check.__main__ import main

if __name__ == "__main__":
    main()
