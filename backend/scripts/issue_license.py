"""CLI tool for CoreBase operators to issue signed offline license tokens for client servers.

Example:
    uv run python scripts/issue_license.py \
        --customer "Baku Logistics MMC" \
        --modules crm,sales,invoicing,inventory,purchase,accounting \
        --max-users 25 \
        --expires 2027-12-31
"""

from __future__ import annotations

import argparse
from datetime import date

from corebase.core.config import get_settings
from corebase.core.licensing import sign_license


def main() -> None:
    parser = argparse.ArgumentParser(description="Issue a signed CoreBase client server license.")
    parser.add_argument("--customer", required=True, help="Client legal company name")
    parser.add_argument(
        "--modules",
        required=True,
        help="Comma-separated modules (e.g. crm,sales,invoicing,inventory,purchase,accounting)",
    )
    parser.add_argument("--max-users", type=int, default=25, help="Maximum active user seats")
    parser.add_argument("--expires", default=None, help="Optional expiry date YYYY-MM-DD")
    parser.add_argument(
        "--signing-key",
        default=None,
        help="Operator signing key (defaults to COREBASE_LICENSE_SIGNING_KEY)",
    )
    args = parser.parse_args()

    key = args.signing_key or get_settings().license_signing_key.get_secret_value()
    exp = date.fromisoformat(args.expires) if args.expires else None
    modules = [m.strip() for m in args.modules.split(",") if m.strip()]
    token = sign_license(
        customer_name=args.customer,
        licensed_modules=modules,
        max_users=args.max_users,
        expires_at=exp,
        signing_key=key,
    )
    print(token)


if __name__ == "__main__":
    main()
