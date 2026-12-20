"""Export FastAPI OpenAPI 3.1 schema to frontend/openapi.json without booting a server."""

from __future__ import annotations

import json
from pathlib import Path

from corebase.app.main import create_app


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    out_path = repo_root / "frontend" / "openapi.json"
    schema = create_app().openapi()
    out_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote OpenAPI schema to {out_path}")


if __name__ == "__main__":
    main()
