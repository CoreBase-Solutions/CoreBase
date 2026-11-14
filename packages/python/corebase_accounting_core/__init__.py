"""CoreBase Accounting Core Foundation — Phase 8.1.

Implements country-neutral general ledger, chart of accounts, journals,
fiscal calendar, and double-entry posting engine with immutable append-only
financial integrity.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .api import ACCOUNTING_PREFIX, router_accounting
from .errors import (
    AccountHierarchyCycleError,
    AccountInactiveError,
    AccountingError,
    AccountInUseError,
    AccountNotFoundError,
    AccountPostingNotAllowedError,
    CompanyMismatchError,
    DuplicateAccountCodeError,
    DuplicateJournalCodeError,
    FiscalPeriodLockedError,
    FiscalPeriodNotFoundError,
    FiscalPeriodOverlapError,
    FiscalYearClosedError,
    FiscalYearNotFoundError,
    IdempotencyPayloadMismatchError,
    JournalEntryAlreadyPostedError,
    JournalEntryImmutableError,
    JournalEntryNotDraftError,
    JournalEntryNotFoundError,
    JournalInactiveError,
    JournalNotFoundError,
    MakerCheckerViolationError,
    MissingIdempotencyKeyError,
    UnbalancedJournalEntryError,
    map_accounting_error,
)
from .events import (
    EVENT_JOURNAL_ENTRY_CREATED,
    EVENT_JOURNAL_ENTRY_POSTED,
    EVENT_JOURNAL_ENTRY_REVERSED,
    EVENT_PERIOD_CLOSED,
    EVENT_PERIOD_LOCKED,
    emit_journal_entry_created,
    emit_journal_entry_posted,
    emit_journal_entry_reversed,
    emit_period_closed,
    emit_period_locked,
)
from .manifest import (
    ACCOUNTING_API_VERSION,
    ACCOUNTING_DISPLAY_NAME,
    ACCOUNTING_EVENTS,
    ACCOUNTING_MANIFEST,
    ACCOUNTING_MODULE_NAME,
    ACCOUNTING_PERMISSIONS,
    ACCOUNTING_VERSION,
)
from .models import (
    AccountingAccount,
    AccountingEntry,
    AccountingEntryLine,
    AccountingFiscalPeriod,
    AccountingFiscalYear,
    AccountingIdempotencyRecord,
    AccountingJournal,
)
from .schemas import (
    AccountCreateBody,
    AccountResponse,
    AccountUpdateBody,
    FiscalPeriodCreateBody,
    FiscalPeriodLockBody,
    FiscalPeriodResponse,
    FiscalYearCreateBody,
    FiscalYearResponse,
    JournalCreateBody,
    JournalEntryCreateBody,
    JournalEntryResponse,
    JournalEntryReverseBody,
    JournalLineCreate,
    JournalLineResponse,
    JournalResponse,
)
from .services import (
    AccountService,
    FiscalPeriodService,
    JournalService,
    PostingEngine,
    ReversalService,
)

__version__ = "0.1.0"

__all__ = [
    "ACCOUNTING_API_VERSION",
    "ACCOUNTING_DISPLAY_NAME",
    "ACCOUNTING_EVENTS",
    "ACCOUNTING_MANIFEST",
    "ACCOUNTING_MODULE_NAME",
    "ACCOUNTING_PERMISSIONS",
    "ACCOUNTING_PREFIX",
    "ACCOUNTING_VERSION",
    "EVENT_JOURNAL_ENTRY_CREATED",
    "EVENT_JOURNAL_ENTRY_POSTED",
    "EVENT_JOURNAL_ENTRY_REVERSED",
    "EVENT_PERIOD_CLOSED",
    "EVENT_PERIOD_LOCKED",
    "AccountCreateBody",
    "AccountHierarchyCycleError",
    "AccountInUseError",
    "AccountInactiveError",
    "AccountNotFoundError",
    "AccountPostingNotAllowedError",
    "AccountResponse",
    "AccountService",
    "AccountUpdateBody",
    "AccountingAccount",
    "AccountingEntry",
    "AccountingEntryLine",
    "AccountingError",
    "AccountingFiscalPeriod",
    "AccountingFiscalYear",
    "AccountingIdempotencyRecord",
    "AccountingJournal",
    "CompanyMismatchError",
    "DuplicateAccountCodeError",
    "DuplicateJournalCodeError",
    "FiscalPeriodCreateBody",
    "FiscalPeriodLockBody",
    "FiscalPeriodLockedError",
    "FiscalPeriodNotFoundError",
    "FiscalPeriodOverlapError",
    "FiscalPeriodResponse",
    "FiscalPeriodService",
    "FiscalYearClosedError",
    "FiscalYearCreateBody",
    "FiscalYearNotFoundError",
    "FiscalYearResponse",
    "IdempotencyPayloadMismatchError",
    "JournalCreateBody",
    "JournalEntryAlreadyPostedError",
    "JournalEntryCreateBody",
    "JournalEntryImmutableError",
    "JournalEntryNotDraftError",
    "JournalEntryNotFoundError",
    "JournalEntryResponse",
    "JournalEntryReverseBody",
    "JournalInactiveError",
    "JournalLineCreate",
    "JournalLineResponse",
    "JournalNotFoundError",
    "JournalResponse",
    "JournalService",
    "MakerCheckerViolationError",
    "MissingIdempotencyKeyError",
    "PostingEngine",
    "ReversalService",
    "UnbalancedJournalEntryError",
    "emit_journal_entry_created",
    "emit_journal_entry_posted",
    "emit_journal_entry_reversed",
    "emit_period_closed",
    "emit_period_locked",
    "map_accounting_error",
    "router_accounting",
]


def __getattr__(name: str) -> Any:
    """Load HTTP adapters only when explicitly requested by a deployment."""
    if name in ("ACCOUNTING_PREFIX", "router_accounting"):
        from . import api

        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
