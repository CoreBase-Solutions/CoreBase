"""HelpdeskSlaService business operations."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import AuditService, Company

from .errors import (
    CompanyMismatchError,
    DefaultSlaPolicyConflictError,
    InvalidSlaRulesError,
    SlaPolicyNameConflictError,
    SlaPolicyNotFoundError,
)
from .models import (
    HelpdeskSlaPolicy,
    HelpdeskSlaRule,
)
from .schemas import (
    SlaPolicyCreateBody,
)
from .service_rules import _utcnow


class HelpdeskSlaService:
    """Domain service managing SLA policies and rules (create/read only)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_sla_policy(
        self,
        *,
        tenant_id: UUID,
        body: SlaPolicyCreateBody,
        actor: Actor,
    ) -> HelpdeskSlaPolicy:
        """Create an SLA policy with 4 priority rules."""
        # 1. Verify company exists
        company = (
            await self._session.execute(
                select(Company).where(Company.id == body.company_id, Company.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if company is None:
            raise CompanyMismatchError(f"Company {body.company_id} not found in tenant")

        # 2. Validate rules: exactly 4 unique priorities ('low', 'medium', 'high', 'urgent')
        required_priorities = {"low", "medium", "high", "urgent"}
        rule_priorities = {r.priority for r in body.rules}
        if rule_priorities != required_priorities or len(body.rules) != 4:
            raise InvalidSlaRulesError(
                "SLA policy must contain exactly 4 rules covering low, medium, high, urgent"
            )

        # 3. Check duplicate policy name in company
        existing_name = (
            await self._session.execute(
                select(HelpdeskSlaPolicy).where(
                    HelpdeskSlaPolicy.tenant_id == tenant_id,
                    HelpdeskSlaPolicy.company_id == body.company_id,
                    HelpdeskSlaPolicy.name == body.name,
                )
            )
        ).scalar_one_or_none()
        if existing_name is not None:
            raise SlaPolicyNameConflictError(
                f"SLA policy '{body.name}' already exists in company {body.company_id}"
            )

        # 4. If default=True, check if an active default policy already exists
        if body.is_default:
            existing_default = (
                await self._session.execute(
                    select(HelpdeskSlaPolicy).where(
                        HelpdeskSlaPolicy.tenant_id == tenant_id,
                        HelpdeskSlaPolicy.company_id == body.company_id,
                        HelpdeskSlaPolicy.is_default.is_(True),
                        HelpdeskSlaPolicy.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if existing_default is not None:
                raise DefaultSlaPolicyConflictError(
                    f"An active default SLA policy already exists for company {body.company_id}"
                )

        now = _utcnow()
        policy = HelpdeskSlaPolicy(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            name=body.name,
            description=body.description,
            is_default=body.is_default,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self._session.add(policy)
        await self._session.flush()

        # Add rules
        for r in body.rules:
            rule = HelpdeskSlaRule(
                id=uuid4(),
                tenant_id=tenant_id,
                sla_policy_id=policy.id,
                priority=r.priority,
                first_response_target_seconds=r.first_response_target_seconds,
                resolution_target_seconds=r.resolution_target_seconds,
                created_at=now,
                updated_at=now,
            )
            self._session.add(rule)

        await self._session.flush()

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.sla_policy.created",
            resource_type="sla_policy",
            resource_id=str(policy.id),
            context={"name": policy.name, "company_id": str(policy.company_id)},
        )

        return policy

    async def get_sla_policy(
        self, *, tenant_id: UUID, policy_id: UUID
    ) -> tuple[HelpdeskSlaPolicy, list[HelpdeskSlaRule]]:
        """Fetch SLA policy and rules within tenant."""
        policy = (
            await self._session.execute(
                select(HelpdeskSlaPolicy).where(
                    HelpdeskSlaPolicy.id == policy_id,
                    HelpdeskSlaPolicy.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if policy is None:
            raise SlaPolicyNotFoundError(f"SLA policy {policy_id} not found")

        rules = list(
            (
                await self._session.execute(
                    select(HelpdeskSlaRule)
                    .where(
                        HelpdeskSlaRule.tenant_id == tenant_id,
                        HelpdeskSlaRule.sla_policy_id == policy_id,
                    )
                    .order_by(HelpdeskSlaRule.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        return policy, rules

    async def list_sla_policies(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[tuple[HelpdeskSlaPolicy, list[HelpdeskSlaRule]]]:
        """List SLA policies for a company with their rules."""
        stmt = (
            select(HelpdeskSlaPolicy)
            .where(
                HelpdeskSlaPolicy.tenant_id == tenant_id,
                HelpdeskSlaPolicy.company_id == company_id,
            )
            .order_by(HelpdeskSlaPolicy.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        if is_active is not None:
            stmt = stmt.where(HelpdeskSlaPolicy.is_active == is_active)

        policies = list((await self._session.execute(stmt)).scalars().all())
        results: list[tuple[HelpdeskSlaPolicy, list[HelpdeskSlaRule]]] = []
        for p in policies:
            rules = list(
                (
                    await self._session.execute(
                        select(HelpdeskSlaRule)
                        .where(
                            HelpdeskSlaRule.tenant_id == tenant_id,
                            HelpdeskSlaRule.sla_policy_id == p.id,
                        )
                        .order_by(HelpdeskSlaRule.created_at.asc())
                    )
                )
                .scalars()
                .all()
            )
            results.append((p, rules))
        return results
