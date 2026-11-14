"""Accounting Core domain errors and HTTP transport mapping (RFC 7807)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import HTTPException


class AccountingError(Exception):
    """Base class for all Accounting Core domain errors."""

    def __init__(self, message: str, code: str = "ACCOUNTING_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class UnbalancedJournalEntryError(AccountingError):
    def __init__(
        self, message: str = "Total debits must equal total credits in base currency"
    ) -> None:
        super().__init__(message, code="UNBALANCED_JOURNAL_ENTRY")


class FiscalPeriodLockedError(AccountingError):
    def __init__(self, message: str = "Fiscal period is locked or closed against posting") -> None:
        super().__init__(message, code="FISCAL_PERIOD_LOCKED")


class FiscalYearClosedError(AccountingError):
    def __init__(self, message: str = "Fiscal year is closed against posting") -> None:
        super().__init__(message, code="FISCAL_YEAR_CLOSED")


class FiscalPeriodNotFoundError(AccountingError):
    def __init__(self, message: str = "Fiscal period not found") -> None:
        super().__init__(message, code="FISCAL_PERIOD_NOT_FOUND")


class EntryDateOutsidePeriodError(AccountingError):
    def __init__(self) -> None:
        super().__init__(
            "Entry date must be within the selected fiscal period",
            code="ENTRY_DATE_OUTSIDE_PERIOD",
        )


class FiscalYearNotFoundError(AccountingError):
    def __init__(self, message: str = "Fiscal year not found") -> None:
        super().__init__(message, code="FISCAL_YEAR_NOT_FOUND")


class FiscalPeriodOverlapError(AccountingError):
    def __init__(
        self, message: str = "Fiscal period dates conflict or overlap with existing period"
    ) -> None:
        super().__init__(message, code="FISCAL_PERIOD_OVERLAP")


class AccountNotFoundError(AccountingError):
    def __init__(self, message: str = "Account not found") -> None:
        super().__init__(message, code="ACCOUNT_NOT_FOUND")


class AccountInactiveError(AccountingError):
    def __init__(self, message: str = "Account is inactive") -> None:
        super().__init__(message, code="ACCOUNT_INACTIVE")


class AccountPostingNotAllowedError(AccountingError):
    def __init__(
        self, message: str = "Account does not allow direct posting (view/header account)"
    ) -> None:
        super().__init__(message, code="ACCOUNT_POSTING_NOT_ALLOWED")


class AccountHierarchyCycleError(AccountingError):
    def __init__(self, message: str = "Account parent hierarchy forms an invalid cycle") -> None:
        super().__init__(message, code="ACCOUNT_HIERARCHY_CYCLE")


class AccountInUseError(AccountingError):
    def __init__(
        self, message: str = "Account is referenced by existing transactions or child accounts"
    ) -> None:
        super().__init__(message, code="ACCOUNT_IN_USE")


class DuplicateAccountCodeError(AccountingError):
    def __init__(
        self, message: str = "An account with this code already exists in this company"
    ) -> None:
        super().__init__(message, code="DUPLICATE_ACCOUNT_CODE")


class JournalNotFoundError(AccountingError):
    def __init__(self, message: str = "Journal not found") -> None:
        super().__init__(message, code="JOURNAL_NOT_FOUND")


class JournalInactiveError(AccountingError):
    def __init__(self, message: str = "Journal is inactive") -> None:
        super().__init__(message, code="JOURNAL_INACTIVE")


class DuplicateJournalCodeError(AccountingError):
    def __init__(
        self, message: str = "A journal with this code already exists in this company"
    ) -> None:
        super().__init__(message, code="DUPLICATE_JOURNAL_CODE")


class JournalEntryNotFoundError(AccountingError):
    def __init__(self, message: str = "Journal entry not found") -> None:
        super().__init__(message, code="JOURNAL_ENTRY_NOT_FOUND")


class JournalEntryNotDraftError(AccountingError):
    def __init__(self, message: str = "Journal entry is not in DRAFT status") -> None:
        super().__init__(message, code="JOURNAL_ENTRY_NOT_DRAFT")


class JournalEntryAlreadyPostedError(AccountingError):
    def __init__(self, message: str = "Journal entry is already posted") -> None:
        super().__init__(message, code="JOURNAL_ENTRY_ALREADY_POSTED")


class JournalEntryImmutableError(AccountingError):
    def __init__(
        self, message: str = "Posted accounting records are immutable (INV-ACC-03, INV-18)"
    ) -> None:
        super().__init__(message, code="POSTED_RECORD_IMMUTABLE")


class MakerCheckerViolationError(AccountingError):
    def __init__(
        self, message: str = "User cannot approve or post an entry they created (maker-checker)"
    ) -> None:
        super().__init__(message, code="MAKER_CHECKER_VIOLATION")


class CompanyMismatchError(AccountingError):
    def __init__(
        self, message: str = "All entities in a transaction must belong to the same company"
    ) -> None:
        super().__init__(message, code="COMPANY_MISMATCH")


class MissingIdempotencyKeyError(AccountingError):
    def __init__(
        self, message: str = "Idempotency-Key header is required for mutating financial operations"
    ) -> None:
        super().__init__(message, code="MISSING_IDEMPOTENCY_KEY")


class IdempotencyPayloadMismatchError(AccountingError):
    def __init__(
        self, message: str = "Idempotency key reused with a different request payload"
    ) -> None:
        super().__init__(message, code="IDEMPOTENCY_PAYLOAD_MISMATCH")


def map_accounting_error(exc: Exception) -> HTTPException:
    """Map domain error to structured HTTPException with RFC 7807 problem details."""
    from fastapi import HTTPException, status

    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    if isinstance(
        exc,
        (
            UnbalancedJournalEntryError,
            FiscalPeriodLockedError,
            FiscalYearClosedError,
            EntryDateOutsidePeriodError,
        ),
    ):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(
        exc,
        (
            AccountNotFoundError,
            FiscalPeriodNotFoundError,
            FiscalYearNotFoundError,
            JournalNotFoundError,
            JournalEntryNotFoundError,
        ),
    ):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(exc, MakerCheckerViolationError):
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(exc, JournalEntryImmutableError):
        return HTTPException(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(exc, MissingIdempotencyKeyError):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(exc, AccountingError):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": exc.code, "message": exc.message},
        )
    if isinstance(exc, HTTPException):
        return exc

    from corebase_core import is_unique_violation

    if is_unique_violation(exc):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_SUBMISSION",
                "message": (
                    "A resource with these attributes already exists or "
                    "a concurrent operation conflicted"
                ),
            },
        )
    if "immutable" in str(exc).lower():
        return HTTPException(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            detail={
                "code": "POSTED_RECORD_IMMUTABLE",
                "message": "Posted or reversed accounting records are immutable",
            },
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail={"code": "INTERNAL_SERVER_ERROR", "message": "An unexpected error occurred"},
    )
