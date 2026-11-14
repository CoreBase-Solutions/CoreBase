"""Projects domain operations: explicit policy, tenant transactions and audit."""

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_business_foundation import PartyService
from corebase_core import AuditService, PolicyService

from .schemas import ProjectCreate, ProjectUpdate, TaskCreate, TaskUpdate


class ProjectsError(ValueError):
    def __init__(self, detail: str, status: int = 409):
        super().__init__(detail)
        self.status = status


class ProjectsService:
    def __init__(
        self, session: AsyncSession, tenant_id: UUID, user_id: UUID, policy: PolicyService
    ):
        self.session, self.tenant, self.user, self.policy = session, tenant_id, user_id, policy

    async def audit(self, action: str, resource: str, resource_id: UUID | str) -> None:
        await AuditService(self.session).record(
            tenant_id=self.tenant,
            actor_type="user",
            actor_id=str(self.user),
            action=f"corebase.projects.{action}",
            resource_type=resource,
            resource_id=str(resource_id),
        )

    async def project(self, pid: UUID, *, lock: bool = False) -> dict[str, Any]:
        self.policy.require("corebase.projects.project.read")
        row = (
            (
                await self.session.execute(
                    text(
                        "SELECT * FROM projects_projects WHERE id = :id"
                        + (" FOR UPDATE" if lock else "")
                    ),
                    {"id": str(pid)},
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ProjectsError("Project not found", 404)
        return dict(row)

    async def task(self, tid: UUID, *, lock: bool = False) -> dict[str, Any]:
        self.policy.require("corebase.projects.task.read")
        row = (
            (
                await self.session.execute(
                    text(
                        "SELECT * FROM projects_tasks WHERE id = :id"
                        + (" FOR UPDATE" if lock else "")
                    ),
                    {"id": str(tid)},
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ProjectsError("Task not found", 404)
        return dict(row)

    async def active_user(self, uid: UUID | None) -> None:
        if (
            uid is not None
            and (
                await self.session.execute(
                    text("SELECT 1 FROM users WHERE id = :id AND disabled_at IS NULL"),
                    {"id": str(uid)},
                )
            ).first()
            is None
        ):
            raise ProjectsError("Assignee or owner is unavailable")

    async def customer(self, pid: UUID | None) -> None:
        if pid is None:
            return
        self.policy.require("corebase.foundation.parties.read")
        party = await PartyService(self.session).get_party(pid)
        if party is None or party["deactivated"]:
            raise ProjectsError("Customer is unavailable")

    async def create(self, table: str, values: dict[str, Any], key: UUID | None) -> dict[str, Any]:
        digest = hashlib.sha256(
            json.dumps(values, default=str, sort_keys=True).encode()
        ).hexdigest()
        # Table/column names are internal constants or keys from closed schemas.
        params = {
            **values,
            "id": str(uuid4()),
            "tenant_id": str(self.tenant),
            "request_id": str(key) if key else None,
            "request_hash": digest,
        }
        columns = list(params)
        sql = (
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({', '.join(':' + k for k in columns)}) "
            "ON CONFLICT (tenant_id, request_id) DO NOTHING RETURNING *"
        )
        row = (await self.session.execute(text(sql), params)).mappings().first()
        if row is None:
            row = (
                (
                    await self.session.execute(
                        text(f"SELECT * FROM {table} WHERE request_id = :key"), {"key": str(key)}
                    )
                )
                .mappings()
                .one()
            )
            if row["request_hash"] != digest:
                raise ProjectsError("This retry key belongs to different form data")
        else:
            await self.audit(
                "created", "project" if table == "projects_projects" else "task", str(row["id"])
            )
        return dict(row)

    async def replay(
        self, table: str, values: dict[str, Any], key: UUID | None
    ) -> dict[str, Any] | None:
        if key is None:
            return None
        row = (
            (
                await self.session.execute(
                    text(f"SELECT * FROM {table} WHERE request_id = :key"), {"key": key}
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        digest = hashlib.sha256(
            json.dumps(values, default=str, sort_keys=True).encode()
        ).hexdigest()
        if row["request_hash"] != digest:
            raise ProjectsError("This retry key belongs to different form data")
        return dict(row)

    async def create_project(self, body: ProjectCreate, key: UUID | None = None) -> dict[str, Any]:
        self.policy.require("corebase.projects.project.manage")
        self.policy.require("corebase.projects.project.read")
        data = body.model_dump()
        data["owner_user_id"] = (
            body.owner_user_id if "owner_user_id" in body.model_fields_set else self.user
        )
        previous = await self.replay("projects_projects", data, key)
        if previous:
            return previous
        await self.active_user(body.owner_user_id)
        await self.customer(body.customer_party_id)
        return await self.create("projects_projects", data, key)

    async def create_task(self, body: TaskCreate, key: UUID | None = None) -> dict[str, Any]:
        self.policy.require("corebase.projects.task.manage")
        self.policy.require("corebase.projects.task.read")
        self.policy.require("corebase.projects.project.read")
        previous = await self.replay("projects_tasks", body.model_dump(), key)
        if previous:
            return previous
        parent = await self.project(body.project_id, lock=True)
        if parent["status"] == "completed":
            raise ProjectsError("Reopen the project before adding or editing tasks")
        await self.active_user(body.assignee_user_id)
        return await self.create("projects_tasks", body.model_dump(), key)

    async def update_project(self, pid: UUID, body: ProjectUpdate) -> dict[str, Any]:
        self.policy.require("corebase.projects.project.manage")
        await self.project(pid, lock=True)
        if "owner_user_id" in body.model_fields_set:
            await self.active_user(body.owner_user_id)
        if "customer_party_id" in body.model_fields_set:
            await self.customer(body.customer_party_id)
        if (
            body.status == "completed"
            and (
                await self.session.execute(
                    text(
                        "SELECT 1 FROM projects_tasks WHERE project_id = :id AND status <> 'done' "
                        "LIMIT 1"
                    ),
                    {"id": str(pid)},
                )
            ).first()
        ):
            raise ProjectsError("Finish the project's tasks before marking it completed")
        return await self.update(
            "projects_projects",
            pid,
            body.model_dump(exclude_unset=True, exclude={"version"}),
            body.version,
        )

    async def update_task(self, tid: UUID, body: TaskUpdate) -> dict[str, Any]:
        self.policy.require("corebase.projects.task.manage")
        initial = await self.task(tid)
        parent = await self.project(UUID(str(initial["project_id"])), lock=True)
        if parent["status"] == "completed":
            raise ProjectsError("Reopen the project before adding or editing tasks")
        await self.task(tid, lock=True)
        data = body.model_dump(exclude_unset=True, exclude={"version"})
        if "title" in data:
            if not str(data["title"]).strip():
                raise ProjectsError("Task title cannot be blank", 422)
            data["title"] = str(data["title"]).strip()
        if "assignee_user_id" in data:
            await self.active_user(body.assignee_user_id)
        return await self.update("projects_tasks", tid, data, body.version)

    async def update(
        self, table: str, record_id: UUID, values: dict[str, Any], version: int
    ) -> dict[str, Any]:
        fields = ", ".join(f"{name} = :{name}" for name in values)
        sql = (
            f"UPDATE {table} SET {fields + ', ' if fields else ''}"
            "version = version + 1, updated_at = now() "
            "WHERE id = :id AND version = :version RETURNING *"
        )
        row = (
            (
                await self.session.execute(
                    text(sql), {**values, "id": str(record_id), "version": version}
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ProjectsError("This record changed. Reload it before saving again.")
        await self.audit(
            "updated", "project" if table == "projects_projects" else "task", record_id
        )
        return dict(row)

    async def list_projects(
        self, q: str, status: str | None, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        self.policy.require("corebase.projects.project.read")
        rows = await self.session.execute(
            text(
                "SELECT * FROM projects_projects WHERE strpos(lower(name), lower(:q)) > 0 "
                "AND (CAST(:status AS text) IS NULL OR status = :status) ORDER BY created_at "
                "DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {"q": q, "status": status, "limit": limit, "offset": offset},
        )
        return [dict(row) for row in rows.mappings()]

    async def list_tasks(
        self,
        *,
        q: str,
        project_id: UUID | None,
        status: str | None,
        mine: bool,
        overdue: bool,
        limit: int,
        offset: int,
        today: date | None = None,
    ) -> list[dict[str, Any]]:
        self.policy.require("corebase.projects.task.read")
        rows = await self.session.execute(
            text(
                "SELECT * FROM projects_tasks WHERE strpos(lower(title), lower(:q)) > 0 AND "
                "(CAST(:project AS uuid) IS NULL OR project_id = :project) AND (CAST(:status "
                "AS text) IS NULL OR status = :status) AND (:mine = false OR "
                "assignee_user_id = :uid) AND (:overdue = false OR (due_date < :today AND "
                "status <> 'done')) ORDER BY due_date ASC NULLS LAST, created_at DESC, id "
                "DESC LIMIT :limit OFFSET :offset"
            ),
            {
                "q": q,
                "project": project_id,
                "status": status,
                "mine": mine,
                "uid": self.user,
                "overdue": overdue,
                "today": today or datetime.now(UTC).date(),
                "limit": limit,
                "offset": offset,
            },
        )
        return [dict(row) for row in rows.mappings()]

    async def comments(self, tid: UUID, limit: int, offset: int) -> list[dict[str, Any]]:
        await self.task(tid)
        rows = await self.session.execute(
            text(
                "SELECT c.id, c.task_id, c.author_user_id, u.display_name AS author_name, "
                "c.body, c.created_at FROM projects_comments c JOIN users u ON u.id = "
                "c.author_user_id WHERE c.task_id = :id ORDER BY c.created_at, c.id LIMIT "
                ":limit OFFSET :offset"
            ),
            {"id": str(tid), "limit": limit, "offset": offset},
        )
        return [dict(row) for row in rows.mappings()]

    async def comment(self, tid: UUID, body: str) -> dict[str, Any]:
        self.policy.require("corebase.projects.task.comment")
        await self.task(tid)
        cid = uuid4()
        await self.session.execute(
            text(
                "INSERT INTO projects_comments (id, tenant_id, task_id, author_user_id, "
                "body) VALUES (:id, :tenant, :task, :user, :body)"
            ),
            {"id": cid, "tenant": self.tenant, "task": tid, "user": self.user, "body": body},
        )
        await self.audit("commented", "task", tid)
        row = (
            (
                await self.session.execute(
                    text(
                        "SELECT c.id, c.task_id, c.author_user_id, u.display_name AS author_name, "
                        "c.body, c.created_at FROM projects_comments c JOIN users u ON u.id = "
                        "c.author_user_id WHERE c.id = :id"
                    ),
                    {"id": cid},
                )
            )
            .mappings()
            .one()
        )
        return dict(row)
