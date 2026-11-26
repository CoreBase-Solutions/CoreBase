"""Accounting Core module — Chart of Accounts, Periods, Journals, Double-Entry Ledger."""

ACCOUNTING_PERMISSIONS: tuple[str, ...] = (
    "accounting.setup.read",
    "accounting.setup.write",
    "accounting.entry.read",
    "accounting.entry.draft",
    "accounting.entry.post",
)
