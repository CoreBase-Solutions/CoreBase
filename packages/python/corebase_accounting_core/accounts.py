"""AccountService business operations."""

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import DEFAULT_LIMIT

from .errors import (
    AccountHierarchyCycleError,
    AccountNotFoundError,
    CompanyMismatchError,
    DuplicateAccountCodeError,
)
from .models import (
    AccountingAccount,
)
from .schemas import (
    AccountActivityResponse,
    AccountBalanceResponse,
    AccountCreateBody,
    AccountUpdateBody,
)

_POSTED_THROUGH = "e.entry_date <= :as_of AND e.status IN ('POSTED', 'REVERSED')"


class AccountService:
    """Manages Chart of Accounts with hierarchy and cycle safety."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_account(
        self, *, tenant_id: UUID, body: AccountCreateBody
    ) -> AccountingAccount:
        # Check duplicate code in company
        dup = await self._session.execute(
            select(AccountingAccount).where(
                AccountingAccount.tenant_id == tenant_id,
                AccountingAccount.company_id == body.company_id,
                AccountingAccount.account_code == body.account_code,
            )
        )
        if dup.scalar_one_or_none() is not None:
            raise DuplicateAccountCodeError(
                f"Account with code '{body.account_code}' already exists in company"
            )

        # Check parent account if provided
        if body.parent_account_id is not None:
            parent = await self._session.execute(
                select(AccountingAccount).where(
                    AccountingAccount.tenant_id == tenant_id,
                    AccountingAccount.id == body.parent_account_id,
                )
            )
            parent_acc = parent.scalar_one_or_none()
            if parent_acc is None:
                raise AccountNotFoundError("Parent account not found")
            if parent_acc.company_id != body.company_id:
                raise CompanyMismatchError("Parent account must belong to the same company")

        account = AccountingAccount(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            account_code=body.account_code,
            account_name=body.account_name,
            account_class=body.account_class,
            account_type=body.account_type,
            normal_balance=body.normal_balance,
            parent_account_id=body.parent_account_id,
            currency=body.currency,
            is_reconciliation=body.is_reconciliation,
            is_active=True,
            allow_posting=body.allow_posting,
        )
        self._session.add(account)
        await self._session.flush()
        return account

    async def get_account(self, *, tenant_id: UUID, account_id: UUID) -> AccountingAccount:
        res = await self._session.execute(
            select(AccountingAccount).where(
                AccountingAccount.tenant_id == tenant_id,
                AccountingAccount.id == account_id,
            )
        )
        acc = res.scalar_one_or_none()
        if acc is None:
            raise AccountNotFoundError(f"Account {account_id} not found")
        return acc

    async def list_accounts(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID | None = None,
        is_active: bool | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[AccountingAccount]:
        stmt = select(AccountingAccount).where(AccountingAccount.tenant_id == tenant_id)
        if company_id is not None:
            stmt = stmt.where(AccountingAccount.company_id == company_id)
        if is_active is not None:
            stmt = stmt.where(AccountingAccount.is_active == is_active)
        stmt = (
            stmt.order_by(AccountingAccount.account_code.asc(), AccountingAccount.id.asc())
            .limit(limit)
            .offset(offset)
        )
        res = await self._session.execute(stmt)
        return list(res.scalars().all())

    async def list_balances(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        as_of: date,
        limit: int,
        offset: int,
    ) -> list[AccountBalanceResponse]:
        # Page the chart before aggregating its posted lines. REVERSED originals
        # still contribute on their own dates, alongside the dated reversals.
        result = await self._session.execute(
            text(
                f"""
                WITH account_page AS (
                    SELECT id, account_code, account_name FROM accounting_accounts
                    WHERE tenant_id = :tenant_id AND company_id = :company_id
                    ORDER BY account_code, id LIMIT :limit OFFSET :offset
                )
                SELECT a.id, a.account_code, a.account_name,
                       totals.debit, totals.credit, totals.debit - totals.credit AS balance
                FROM account_page a
                CROSS JOIN LATERAL (
                    SELECT coalesce(sum(l.debit_amount), 0) AS debit,
                           coalesce(sum(l.credit_amount), 0) AS credit
                    FROM accounting_entry_lines l
                    JOIN accounting_entries e ON e.id = l.entry_id AND e.tenant_id = l.tenant_id
                    WHERE l.tenant_id = :tenant_id AND l.account_id = a.id
                      AND e.company_id = :company_id AND {_POSTED_THROUGH}
                ) totals
                ORDER BY a.account_code, a.id
                """
            ),
            {
                "tenant_id": tenant_id,
                "company_id": company_id,
                "as_of": as_of,
                "limit": limit,
                "offset": offset,
            },
        )
        return [AccountBalanceResponse.model_validate(row) for row in result.mappings()]

    async def list_activity(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        account_id: UUID,
        as_of: date,
        limit: int,
        offset: int,
    ) -> list[AccountActivityResponse]:
        result = await self._session.execute(
            text(
                f"""
                SELECT l.id, e.id AS entry_id, e.entry_number, e.entry_date,
                       e.status, e.reversal_of_entry_id,
                       l.debit_amount AS debit, l.credit_amount AS credit
                FROM accounting_entry_lines l
                JOIN accounting_entries e ON e.id = l.entry_id AND e.tenant_id = l.tenant_id
                JOIN accounting_accounts a ON a.id = l.account_id AND a.tenant_id = l.tenant_id
                WHERE l.tenant_id = :tenant_id AND l.account_id = :account_id
                  AND a.company_id = :company_id AND e.company_id = :company_id
                  AND {_POSTED_THROUGH}
                ORDER BY e.entry_date DESC, e.id, l.line_number, l.id
                LIMIT :limit OFFSET :offset
                """
            ),
            {
                "tenant_id": tenant_id,
                "company_id": company_id,
                "account_id": account_id,
                "as_of": as_of,
                "limit": limit,
                "offset": offset,
            },
        )
        return [AccountActivityResponse.model_validate(row) for row in result.mappings()]

    async def update_account(
        self, *, tenant_id: UUID, account_id: UUID, body: AccountUpdateBody
    ) -> AccountingAccount:
        account = await self.get_account(tenant_id=tenant_id, account_id=account_id)

        if body.parent_account_id is not None:
            if body.parent_account_id == account_id:
                raise AccountHierarchyCycleError("Account cannot be its own parent")
            # Check cycle: walk up new parent
            await self._validate_no_cycle(tenant_id, account_id, body.parent_account_id)
            account.parent_account_id = body.parent_account_id

        if body.account_name is not None:
            account.account_name = body.account_name
        if body.is_active is not None:
            account.is_active = body.is_active
        if body.allow_posting is not None:
            account.allow_posting = body.allow_posting

        await self._session.flush()
        return account

    async def _validate_no_cycle(
        self, tenant_id: UUID, current_id: UUID, target_parent_id: UUID
    ) -> None:
        visited = {current_id}
        curr: UUID | None = target_parent_id
        while curr is not None:
            if curr in visited:
                raise AccountHierarchyCycleError("Account hierarchy cycle detected")
            visited.add(curr)
            res = await self._session.execute(
                select(AccountingAccount.parent_account_id).where(
                    AccountingAccount.tenant_id == tenant_id,
                    AccountingAccount.id == curr,
                )
            )
            parent_id = res.scalar_one_or_none()
            curr = parent_id
