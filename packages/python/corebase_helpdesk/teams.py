"""HelpdeskTeamService business operations."""

from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_contracts import Actor
from corebase_core import AuditService, Company, User

from .errors import (
    CompanyMismatchError,
    TeamNameConflictError,
    TeamNotFoundError,
    UserNotFoundError,
)
from .models import (
    HelpdeskTeam,
    HelpdeskTeamMember,
)
from .schemas import (
    TeamCreateBody,
)
from .service_rules import _utcnow


class HelpdeskTeamService:
    """Domain service managing support teams and memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_team(
        self,
        *,
        tenant_id: UUID,
        body: TeamCreateBody,
        actor: Actor,
    ) -> HelpdeskTeam:
        """Create a new support team for a company."""
        # 1. Verify company exists in caller tenant
        company = (
            await self._session.execute(
                select(Company).where(Company.id == body.company_id, Company.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if company is None:
            raise CompanyMismatchError(f"Company {body.company_id} not found in tenant")

        # 2. Verify lead_user_id if provided
        if body.lead_user_id is not None:
            user = (
                await self._session.execute(
                    select(User).where(User.id == body.lead_user_id, User.tenant_id == tenant_id)
                )
            ).scalar_one_or_none()
            if user is None:
                raise UserNotFoundError(f"Lead user {body.lead_user_id} not found in tenant")
            if user.disabled_at is not None:
                raise UserNotFoundError(f"Lead user {body.lead_user_id} is disabled")

        # 3. Check duplicate name within company
        existing = (
            await self._session.execute(
                select(HelpdeskTeam).where(
                    HelpdeskTeam.tenant_id == tenant_id,
                    HelpdeskTeam.company_id == body.company_id,
                    HelpdeskTeam.name == body.name,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise TeamNameConflictError(
                f"Team '{body.name}' already exists in company {body.company_id}"
            )

        now = _utcnow()
        team = HelpdeskTeam(
            id=uuid4(),
            tenant_id=tenant_id,
            company_id=body.company_id,
            name=body.name,
            description=body.description,
            lead_user_id=body.lead_user_id,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self._session.add(team)
        await self._session.flush()

        audit = AuditService(self._session)
        await audit.record(
            tenant_id=tenant_id,
            actor_type=actor.type,
            actor_id=actor.id,
            action="helpdesk.team.created",
            resource_type="team",
            resource_id=str(team.id),
            context={"name": team.name, "company_id": str(team.company_id)},
        )

        return team

    async def get_team(self, *, tenant_id: UUID, team_id: UUID) -> HelpdeskTeam:
        """Fetch team by ID within tenant (anti-enumeration 404)."""
        team = (
            await self._session.execute(
                select(HelpdeskTeam).where(
                    HelpdeskTeam.id == team_id, HelpdeskTeam.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if team is None:
            raise TeamNotFoundError(f"Team {team_id} not found")
        return team

    async def list_teams(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[HelpdeskTeam]:
        """List teams for a company with optional active filter."""
        stmt = (
            select(HelpdeskTeam)
            .where(
                HelpdeskTeam.tenant_id == tenant_id,
                HelpdeskTeam.company_id == company_id,
            )
            .order_by(HelpdeskTeam.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        if is_active is not None:
            stmt = stmt.where(HelpdeskTeam.is_active == is_active)

        return list((await self._session.execute(stmt)).scalars().all())

    async def list_team_members(
        self,
        *,
        tenant_id: UUID,
        team_id: UUID,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[HelpdeskTeamMember]:
        """List team members (DEF-11). Anti-enumeration 404 if team not found."""
        # Verify team exists in tenant
        await self.get_team(tenant_id=tenant_id, team_id=team_id)

        stmt = (
            select(HelpdeskTeamMember)
            .where(
                HelpdeskTeamMember.tenant_id == tenant_id,
                HelpdeskTeamMember.team_id == team_id,
            )
            .order_by(HelpdeskTeamMember.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        if is_active is not None:
            stmt = stmt.where(HelpdeskTeamMember.is_active == is_active)

        return list((await self._session.execute(stmt)).scalars().all())

    async def add_or_reactivate_member(
        self,
        *,
        tenant_id: UUID,
        team_id: UUID,
        user_id: UUID,
        actor: Actor,
    ) -> tuple[HelpdeskTeamMember, int]:
        """Add new team member or reactivate inactive member (DEF-06 concurrency discipline).

        Returns (member, status_code) where status_code is 201 for initial insert,
        200 for reactivation or idempotent no-op.
        """
        # 1. Verify team exists in tenant
        await self.get_team(tenant_id=tenant_id, team_id=team_id)

        # 2. Verify user exists in tenant
        user = (
            await self._session.execute(
                select(User).where(User.id == user_id, User.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if user is None:
            raise UserNotFoundError(f"User {user_id} not found in tenant")

        now = _utcnow()
        new_id = uuid4()

        # 3. Attempt insert with ON CONFLICT DO NOTHING RETURNING
        insert_sql = text(
            """
            INSERT INTO helpdesk_team_members (
                id, tenant_id, team_id, user_id, is_active, deactivated_at, created_at, updated_at
            ) VALUES (
                :id, :tid, :team_id, :uid, true, NULL, :now, :now
            )
            ON CONFLICT (tenant_id, team_id, user_id) DO NOTHING
            RETURNING id, is_active, deactivated_at, created_at, updated_at;
            """
        )
        result = (
            await self._session.execute(
                insert_sql,
                {
                    "id": str(new_id),
                    "tid": str(tenant_id),
                    "team_id": str(team_id),
                    "uid": str(user_id),
                    "now": now,
                },
            )
        ).first()

        audit = AuditService(self._session)

        # CASE A: Insert won (201 Created)
        if result is not None:
            await audit.record(
                tenant_id=tenant_id,
                actor_type=actor.type,
                actor_id=actor.id,
                action="helpdesk.team_member.added",
                resource_type="team_member",
                resource_id=str(new_id),
                context={"team_id": str(team_id), "user_id": str(user_id)},
            )
            member = (
                await self._session.execute(
                    select(HelpdeskTeamMember).where(HelpdeskTeamMember.id == new_id)
                )
            ).scalar_one()
            return member, 201

        # CASE B: Conflict occurred — lock row to inspect is_active
        select_lock_sql = text(
            """
            SELECT id, is_active FROM helpdesk_team_members
            WHERE tenant_id = :tid AND team_id = :team_id AND user_id = :uid
            FOR UPDATE;
            """
        )
        locked_row = (
            await self._session.execute(
                select_lock_sql,
                {"tid": str(tenant_id), "team_id": str(team_id), "uid": str(user_id)},
            )
        ).first()

        if locked_row is None:  # pragma: no cover - concurrent rollback edge case
            # Retry add recursively
            return await self.add_or_reactivate_member(
                tenant_id=tenant_id, team_id=team_id, user_id=user_id, actor=actor
            )

        existing_id = UUID(str(locked_row[0]))
        is_active = bool(locked_row[1])

        # If inactive -> reactivate with audit (200 OK)
        if not is_active:
            reactivate_sql = text(
                """
                UPDATE helpdesk_team_members
                SET is_active = true, deactivated_at = NULL, updated_at = clock_timestamp()
                WHERE id = :id AND tenant_id = :tid;
                """
            )
            await self._session.execute(
                reactivate_sql, {"id": str(existing_id), "tid": str(tenant_id)}
            )
            await audit.record(
                tenant_id=tenant_id,
                actor_type=actor.type,
                actor_id=actor.id,
                action="helpdesk.team_member.reactivated",
                resource_type="team_member",
                resource_id=str(existing_id),
                context={"team_id": str(team_id), "user_id": str(user_id)},
            )
            member = (
                await self._session.execute(
                    select(HelpdeskTeamMember).where(HelpdeskTeamMember.id == existing_id)
                )
            ).scalar_one()
            return member, 200

        # If already active -> Idempotent no-op: NO mutation, NO updated_at, NO audit (200 OK)
        member = (
            await self._session.execute(
                select(HelpdeskTeamMember).where(HelpdeskTeamMember.id == existing_id)
            )
        ).scalar_one()
        return member, 200

    async def deactivate_member(
        self,
        *,
        tenant_id: UUID,
        team_id: UUID,
        user_id: UUID,
        actor: Actor,
    ) -> HelpdeskTeamMember:
        """Deactivate team member under row lock (DEF-06)."""
        await self.get_team(tenant_id=tenant_id, team_id=team_id)

        select_lock_sql = text(
            """
            SELECT id, is_active FROM helpdesk_team_members
            WHERE tenant_id = :tid AND team_id = :team_id AND user_id = :uid
            FOR UPDATE;
            """
        )
        row = (
            await self._session.execute(
                select_lock_sql,
                {"tid": str(tenant_id), "team_id": str(team_id), "uid": str(user_id)},
            )
        ).first()

        if row is None:
            raise UserNotFoundError(f"Membership for user {user_id} in team {team_id} not found")

        member_id = UUID(str(row[0]))
        is_active = bool(row[1])

        if is_active:
            deactivate_sql = text(
                """
                UPDATE helpdesk_team_members
                SET is_active = false,
                    deactivated_at = clock_timestamp(),
                    updated_at = clock_timestamp()
                WHERE id = :id AND tenant_id = :tid;
                """
            )
            await self._session.execute(
                deactivate_sql, {"id": str(member_id), "tid": str(tenant_id)}
            )
            audit = AuditService(self._session)
            await audit.record(
                tenant_id=tenant_id,
                actor_type=actor.type,
                actor_id=actor.id,
                action="helpdesk.team_member.deactivated",
                resource_type="team_member",
                resource_id=str(member_id),
                context={"team_id": str(team_id), "user_id": str(user_id)},
            )

        # Already inactive -> idempotent no-op: NO mutation, NO updated_at, NO audit
        return (
            await self._session.execute(
                select(HelpdeskTeamMember).where(HelpdeskTeamMember.id == member_id)
            )
        ).scalar_one()
