"""Projects HTTP adapter. Every route checks effective permissions and tenant scope."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import text

from corebase_core import (
    Page,
    PolicyService,
    SecurityContext,
    get_policy,
    get_security_context,
    get_settings,
    tenant_session,
)

from .schemas import (
    CommentCreate,
    CommentOut,
    LinkCreate,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    TaskCreate,
    TaskOut,
    TaskUpdate,
)
from .service import ProjectsError, ProjectsService

router_projects = APIRouter(prefix="/projects", tags=["projects"])


async def service(
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[PolicyService, Depends(get_policy)],
) -> AsyncIterator[ProjectsService]:
    try:
        async with tenant_session(get_settings(), ctx.tenant_id) as session:
            yield ProjectsService(session, ctx.tenant_id, ctx.user_id, policy)
    except ProjectsError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


Service = Annotated[ProjectsService, Depends(service)]


def project_out(row: dict[str, Any]) -> ProjectOut:
    return ProjectOut(**{key: row[key] for key in ProjectOut.model_fields})


def task_out(row: dict[str, Any]) -> TaskOut:
    return TaskOut(**{key: row[key] for key in TaskOut.model_fields})


@router_projects.get("/projects", response_model=list[ProjectOut])
async def projects(
    s: Service,
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    status: Literal["active", "on_hold", "completed"] | None = None,
) -> list[ProjectOut]:
    return [project_out(row) for row in await s.list_projects(q, status, page.limit, page.offset)]


@router_projects.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(
    body: ProjectCreate,
    s: Service,
    key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ProjectOut:
    return project_out(await s.create_project(body, key))


@router_projects.get("/projects/{id}", response_model=ProjectOut)
async def get_project(id: UUID, s: Service) -> ProjectOut:
    return project_out(await s.project(id))


@router_projects.patch("/projects/{id}", response_model=ProjectOut)
async def update_project(id: UUID, body: ProjectUpdate, s: Service) -> ProjectOut:
    return project_out(await s.update_project(id, body))


@router_projects.get("/tasks", response_model=list[TaskOut])
async def tasks(
    s: Service,
    page: Annotated[Page, Depends(Page)],
    q: Annotated[str, Query(max_length=200)] = "",
    project_id: UUID | None = None,
    status: Literal["todo", "in_progress", "done"] | None = None,
    mine: bool = False,
    overdue: bool = False,
    today: date | None = None,
) -> list[TaskOut]:
    return [
        task_out(row)
        for row in await s.list_tasks(
            q=q,
            project_id=project_id,
            status=status,
            mine=mine,
            overdue=overdue,
            limit=page.limit,
            offset=page.offset,
            today=today,
        )
    ]


@router_projects.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(
    body: TaskCreate,
    s: Service,
    key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> TaskOut:
    return task_out(await s.create_task(body, key))


@router_projects.get("/tasks/{id}", response_model=TaskOut)
async def get_task(id: UUID, s: Service) -> TaskOut:
    return task_out(await s.task(id))


@router_projects.patch("/tasks/{id}", response_model=TaskOut)
async def update_task(id: UUID, body: TaskUpdate, s: Service) -> TaskOut:
    return task_out(await s.update_task(id, body))


@router_projects.get("/tasks/{id}/comments", response_model=list[CommentOut])
async def comments(id: UUID, s: Service, page: Annotated[Page, Depends(Page)]) -> list[CommentOut]:
    return [CommentOut(**row) for row in await s.comments(id, page.limit, page.offset)]


@router_projects.post("/tasks/{id}/comments", response_model=CommentOut, status_code=201)
async def comment(id: UUID, body: CommentCreate, s: Service) -> CommentOut:
    return CommentOut(**await s.comment(id, body.body))


@router_projects.get("/assignees")
async def assignees(
    s: Service, page: Annotated[Page, Depends(Page)], q: Annotated[str, Query(max_length=200)] = ""
) -> list[dict[str, str]]:
    if not any(
        s.policy.check(key).allowed
        for key in ("corebase.projects.project.manage", "corebase.projects.task.manage")
    ):
        s.policy.require("corebase.projects.task.manage")
    rows = await s.session.execute(
        text(
            "SELECT id, display_name FROM users WHERE disabled_at IS NULL AND "
            "strpos(lower(display_name), lower(:q)) > 0 ORDER BY display_name, id LIMIT "
            ":limit OFFSET :offset"
        ),
        {"q": q, "limit": page.limit, "offset": page.offset},
    )
    return [{"id": str(row[0]), "display_name": str(row[1])} for row in rows]


@router_projects.get("/summary")
async def summary(s: Service, today: date | None = None) -> dict[str, int | None]:
    project_read = s.policy.check("corebase.projects.project.read").allowed
    task_read = s.policy.check("corebase.projects.task.read").allowed
    if not project_read and not task_read:
        s.policy.require("corebase.projects.project.read")
    result: dict[str, int | None] = {
        "active_projects": None,
        "open_tasks": None,
        "my_tasks": None,
        "overdue_tasks": None,
    }
    if project_read:
        result["active_projects"] = int(
            (
                await s.session.execute(
                    text("SELECT count(*) FROM projects_projects WHERE status = 'active'")
                )
            ).scalar_one()
        )
    if task_read:
        row = (
            await s.session.execute(
                text(
                    "SELECT count(*) FILTER (WHERE status <> 'done'), count(*) FILTER (WHERE "
                    "status <> 'done' AND assignee_user_id = :uid), count(*) FILTER (WHERE "
                    "status <> 'done' AND due_date < :today) FROM projects_tasks"
                ),
                {"uid": s.user, "today": today or datetime.now(UTC).date()},
            )
        ).one()
        result.update(open_tasks=int(row[0]), my_tasks=int(row[1]), overdue_tasks=int(row[2]))
    return result


async def resolve(
    request: Request, s: ProjectsService, kind: str, reference_id: UUID
) -> dict[str, str] | None:
    resolver = getattr(request.app.state, "project_references", None)
    if resolver is None:
        return None
    target = await resolver.resolve(kind, reference_id, s.tenant, s.policy)
    return {"title": target.title, "url": target.url} if target else None


@router_projects.get("/tasks/{id}/links")
async def links(
    id: UUID, request: Request, s: Service, page: Annotated[Page, Depends(Page)]
) -> list[dict[str, str]]:
    await s.task(id)
    rows = (
        await s.session.execute(
            text(
                "SELECT id, kind, reference_id FROM projects_links WHERE task_id = :id AND "
                "active ORDER BY created_at, id LIMIT :limit OFFSET :offset"
            ),
            {"id": id, "limit": page.limit, "offset": page.offset},
        )
    ).all()
    result = []
    for row in rows:
        try:
            target = await resolve(request, s, str(row[1]), UUID(str(row[2])))
        except PermissionError:
            target = None
        if target:
            result.append(
                {"id": str(row[0]), "kind": str(row[1]), "reference_id": str(row[2]), **target}
            )
    return result


@router_projects.post("/tasks/{id}/links")
async def add_link(id: UUID, body: LinkCreate, request: Request, s: Service) -> dict[str, str]:
    s.policy.require("corebase.projects.task.manage")
    task = await s.task(id)
    parent = await s.project(UUID(str(task["project_id"])), lock=True)
    if parent["status"] == "completed":
        raise ProjectsError("Reopen the project before editing links")
    target = await resolve(request, s, body.kind, body.reference_id)
    if not target:
        raise ProjectsError("Related record is unavailable", 404)
    row = (
        await s.session.execute(
            text(
                "INSERT INTO projects_links (id, tenant_id, task_id, kind, reference_id) "
                "VALUES (:id, :tenant, :task, :kind, :reference) ON CONFLICT (tenant_id, "
                "task_id, kind, reference_id) DO UPDATE SET active = true RETURNING id"
            ),
            {
                "id": uuid4(),
                "tenant": s.tenant,
                "task": id,
                "kind": body.kind,
                "reference": body.reference_id,
            },
        )
    ).one()
    await s.audit("linked", "task", id)
    return {"id": str(row[0]), "kind": body.kind, "reference_id": str(body.reference_id), **target}


@router_projects.post("/tasks/{id}/links/{link_id}/remove", status_code=204)
async def remove_link(id: UUID, link_id: UUID, s: Service) -> None:
    s.policy.require("corebase.projects.task.manage")
    task = await s.task(id)
    parent = await s.project(UUID(str(task["project_id"])), lock=True)
    if parent["status"] == "completed":
        raise ProjectsError("Reopen the project before editing links")
    result = await s.session.execute(
        text(
            "UPDATE projects_links SET active = false WHERE id = :link AND task_id = "
            ":task AND active"
        ),
        {"link": link_id, "task": id},
    )
    if result.rowcount != 1:  # type: ignore[attr-defined]
        raise ProjectsError("Link not found", 404)
    await s.audit("unlinked", "task", id)
