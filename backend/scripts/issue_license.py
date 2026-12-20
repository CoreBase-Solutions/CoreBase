"""CLI tool for CoreBase operators to generate Ed25519 keypairs and sign client licenses.

Examples:
    # 1. Generate an operator Ed25519 keypair (keep private key offline!)
    uv run python scripts/issue_license.py --generate-keypair

    # 2. Sign a client server license token
    COREBASE_LICENSE_PRIVATE_KEY="<private_b64>" uv run python scripts/issue_license.py \
        --customer "Baku Logistics MMC" \
        --modules crm,sales,invoicing,inventory,purchase,accounting,education \
        --max-users 25 \
        --expires 2027-12-31
"""

from __future__ import annotations

import argparse
import os
from datetime import date

from corebase.core.licensing import generate_license_keypair, sign_license


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Ed25519 keypairs and issue signed CoreBase client server licenses."
    )
    parser.add_argument(
        "--generate-keypair",
        action="store_true",
        help="Generate a new Ed25519 private/public keypair and exit",
    )
    parser.add_argument("--customer", help="Client legal company name")
    parser.add_argument(
        "--modules",
        help="Comma-separated modules (e.g. crm,sales,invoicing,inventory,purchase,accounting)",
    )
    parser.add_argument("--max-users", type=int, default=25, help="Maximum active user seats")
    parser.add_argument("--expires", default=None, help="Optional expiry date YYYY-MM-DD")
    parser.add_argument(
        "--private-key",
        default=None,
        help="Operator Ed25519 private key (defaults to COREBASE_LICENSE_PRIVATE_KEY env var)",
    )
    args = parser.parse_args()

    if args.generate_keypair:
        priv_b64, pub_b64 = generate_license_keypair()
        print(f"COREBASE_LICENSE_PRIVATE_KEY={priv_b64}  # KEEP OFFLINE ON OPERATOR MACHINE")
        print(f"COREBASE_LICENSE_PUBLIC_KEY={pub_b64}   # DEPLOY TO CLIENT /etc/corebase/app.env")
        return

    if not args.customer or not args.modules:
        parser.error("--customer and --modules are required unless --generate-keypair is set.")

    key = args.private_key or os.environ.get("COREBASE_LICENSE_PRIVATE_KEY", "").strip()
    if not key:
        parser.error("Provide --private-key or set COREBASE_LICENSE_PRIVATE_KEY.")

    exp = date.fromisoformat(args.expires) if args.expires else None
    modules = [m.strip() for m in args.modules.split(",") if m.strip()]
    token = sign_license(
        customer_name=args.customer,
        licensed_modules=modules,
        max_users=args.max_users,
        expires_at=exp,
        private_key=key,
    )
    print(token)


if __name__ == "__main__":
    main()
