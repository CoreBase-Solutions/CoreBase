"""Equipment and maintenance request routes."""

from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import (
    AuditService,
    Page,
    SecurityContext,
    get_security_context,
    get_settings,
    require_permission,
    tenant_session,
)

router_maintenance = APIRouter(prefix="/maintenance", tags=["maintenance"])
read = Depends(require_permission("corebase.maintenance.read"))
manage = Depends(require_permission("corebase.maintenance.manage"))
Context = Annotated[SecurityContext, Depends(get_security_context)]
RequestStatus = Literal["reported", "in_progress", "repaired", "cancelled"]
RequestPriority = Literal["normal", "urgent"]
MaintenanceType = Literal["corrective", "preventive"]
creation_header = Header(alias="Idempotency-Key")
CreationKey = Annotated[UUID | None, creation_header]


class EquipmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class Equipment(EquipmentCreate):
    id: UUID
    archived_at: datetime | None = None


class EquipmentUpdate(EquipmentCreate):
    expected_name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    expected_location: Annotated[str, StringConstraints(max_length=120)]


class ArchiveChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    archived: Annotated[bool, Field(strict=True)]


class RequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equipment_id: UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    priority: RequestPriority = "normal"
    maintenance_type: MaintenanceType = "corrective"
    scheduled_on: date | None = None


class MaintenanceRequest(RequestCreate):
    id: UUID
    equipment_name: str
    status: RequestStatus
    status_version: int
    created_at: datetime


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_status: RequestStatus
    status: RequestStatus
    expected_version: Annotated[int, Field(strict=True, ge=1, le=2147483646)] | None = None


class PriorityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_priority: RequestPriority
    priority: RequestPriority


class ScheduleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_scheduled_on: date | None
    scheduled_on: date | None


async def session_for(ctx: Context) -> AsyncIterator[AsyncSession]:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        yield session


Session = Annotated[AsyncSession, Depends(session_for, scope="function")]
Pagination = Annotated[Page, Depends(Page)]
_request_columns = """
    SELECT r.id, r.equipment_id, e.name AS equipment_name, r.title, r.notes,
        r.status, r.status_version, COALESCE(r.priority_override, r.priority) AS priority,
        r.created_at, r.scheduled_on, r.maintenance_type
    FROM maintenance_requests r JOIN maintenance_equipment e
        ON e.tenant_id = r.tenant_id AND e.id = r.equipment_id
"""
_transitions = {"reported": "in_progress", "in_progress": "repaired", "repaired": "in_progress"}
_original_versions = {"reported": 1, "in_progress": 2}


def _record_id(ctx: SecurityContext, kind: str, key: UUID | None) -> UUID:
    if key is None:
        return uuid4()
    return uuid5(NAMESPACE_URL, f"corebase.maintenance:{ctx.tenant_id}:{ctx.user_id}:{kind}:{key}")


async def _audit(
    session: AsyncSession,
    ctx: SecurityContext,
    kind: str,
    action: str,
    id: UUID,
    payload: dict[str, str] | None = None,
) -> None:
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action=f"corebase.maintenance.{kind}.{action}",
        resource_type=f"maintenance_{kind}",
        resource_id=str(id),
        context=payload,
    )


async def _get_request(session: AsyncSession, id: UUID) -> MaintenanceRequest:
    row = (
        (await session.execute(text(_request_columns + " WHERE r.id = :id"), {"id": id}))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Maintenance request not found.")
    return MaintenanceRequest(**row)


@router_maintenance.get("/equipment", dependencies=[read])
async def list_equipment(
    session: Session,
    page: Pagination,
    q: Annotated[str, Query(max_length=120)] = "",
    state: Literal["active", "archived", "all"] = "active",
) -> list[Equipment]:
    rows = (
        await session.execute(
            text("""
        SELECT id, name, location, archived_at FROM maintenance_equipment
        WHERE (:state = 'all' OR (archived_at IS NOT NULL) = (:state = 'archived'))
            AND (:q = '' OR strpos(lower(name), lower(:q)) > 0
                OR strpos(lower(location), lower(:q)) > 0)
        ORDER BY name, id LIMIT :limit OFFSET :offset
    """),
            {"q": q.strip(), "state": state, "limit": page.limit, "offset": page.offset},
        )
    ).mappings()
    return [Equipment(**row) for row in rows]


async def _equipment(session: AsyncSession, id: UUID, *, lock: bool = False) -> Equipment:
    query = "SELECT id, name, location, archived_at FROM maintenance_equipment WHERE id = :id"
    row = (
        (
            await session.execute(
                text(query + (" FOR UPDATE" if lock else "")),
                {"id": id},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Equipment not found.")
    return Equipment(**row)


@router_maintenance.get("/equipment/{id}", dependencies=[read])
async def get_equipment(id: UUID, session: Session) -> Equipment:
    return await _equipment(session, id)


@router_maintenance.patch("/equipment/{id}/archive", dependencies=[manage])
async def change_archive(
    id: UUID, body: ArchiveChange, session: Session, ctx: Context
) -> Equipment:
    equipment = await _equipment(session, id, lock=True)
    if (equipment.archived_at is not None) == body.archived:
        return equipment
    archived_at = (
        await session.execute(
            text("""
                UPDATE maintenance_equipment
                SET archived_at = CASE WHEN :archived THEN now() ELSE NULL END
                WHERE id = :id
                RETURNING archived_at
            """),
            {"id": id, "archived": body.archived},
        )
    ).scalar_one()
    await _audit(session, ctx, "equipment", "archived" if body.archived else "restored", id)
    return equipment.model_copy(update={"archived_at": archived_at})


@router_maintenance.patch("/equipment/{id}", dependencies=[manage])
async def update_equipment(
    id: UUID, body: EquipmentUpdate, session: Session, ctx: Context
) -> Equipment:
    updated = (
        await session.execute(
            text("""
        UPDATE maintenance_equipment SET name = :name, location = :location,
            original_name = COALESCE(original_name, name),
            original_location = COALESCE(original_location, location)
        WHERE id = :id AND archived_at IS NULL
            AND name = :expected_name AND location = :expected_location
            AND (name <> :name OR location <> :location)
        RETURNING id
    """),
            {"id": id, **body.model_dump()},
        )
    ).scalar_one_or_none()
    result = await _equipment(session, id)
    if result.archived_at is not None:
        raise HTTPException(409, "Restore the equipment before editing it.")
    if updated is not None:
        await _audit(session, ctx, "equipment", "updated", id)
    elif (result.name, result.location) != (body.name, body.location):
        raise HTTPException(409, "Equipment details have changed. Reload the equipment.")
    return result


@router_maintenance.post("/equipment", status_code=201, dependencies=[manage])
async def create_equipment(
    body: EquipmentCreate,
    session: Session,
    ctx: Context,
    key: CreationKey = None,
) -> Equipment:
    id = _record_id(ctx, "equipment", key)
    inserted = (
        await session.execute(
            text("""
        INSERT INTO maintenance_equipment (id, tenant_id, name, location)
        VALUES (:id, :tenant, :name, :location)
        ON CONFLICT (id) DO NOTHING RETURNING id
    """),
            {"id": id, "tenant": ctx.tenant_id, **body.model_dump()},
        )
    ).scalar_one_or_none()
    if inserted is not None:
        await _audit(session, ctx, "equipment", "created", id)
        return Equipment(id=id, **body.model_dump())
    else:
        row = (
            (
                await session.execute(
                    text("""
                    SELECT name, location, archived_at,
                        COALESCE(original_name, name) AS creation_name,
                        COALESCE(original_location, location) AS creation_location
                    FROM maintenance_equipment WHERE id = :id
                    """),
                    {"id": id},
                )
            )
            .mappings()
            .first()
        )
        if row is None or (row["creation_name"], row["creation_location"]) != (
            body.name,
            body.location,
        ):
            raise HTTPException(409, "This save key was used for different equipment.")
        return Equipment(
            id=id, name=row["name"], location=row["location"], archived_at=row["archived_at"]
        )


@router_maintenance.get("/requests", dependencies=[read])
async def list_requests(
    session: Session,
    page: Pagination,
    status: RequestStatus | None = None,
    equipment_id: UUID | None = None,
    priority: RequestPriority | None = None,
    maintenance_type: MaintenanceType | None = None,
    scheduled_from: date | None = None,
    scheduled_by: date | None = None,
    scheduled_only: bool = False,
    q: Annotated[str, Query(max_length=160)] = "",
) -> list[MaintenanceRequest]:
    if scheduled_from and scheduled_by and scheduled_from > scheduled_by:
        raise HTTPException(422, "The start date must be on or before the end date.")
    rows = (
        await session.execute(
            text(
                _request_columns
                + """
        WHERE (CAST(:status AS text) IS NULL OR r.status = :status)
            AND (CAST(:equipment_id AS uuid) IS NULL OR r.equipment_id = :equipment_id)
            AND (CAST(:priority AS text) IS NULL
                OR COALESCE(r.priority_override, r.priority) = :priority)
            AND (CAST(:maintenance_type AS text) IS NULL
                OR r.maintenance_type = :maintenance_type)
            AND (CAST(:scheduled_by AS date) IS NULL
                OR (r.status IN ('reported', 'in_progress') AND r.scheduled_on <= :scheduled_by))
            AND (CAST(:scheduled_from AS date) IS NULL
                OR (r.status IN ('reported', 'in_progress') AND r.scheduled_on >= :scheduled_from))
            AND (NOT :scheduled_only
                OR (r.status IN ('reported', 'in_progress') AND r.scheduled_on IS NOT NULL))
            AND (:q = '' OR strpos(lower(r.title), lower(:q)) > 0
                OR strpos(lower(e.name), lower(:q)) > 0)
        ORDER BY CASE WHEN :scheduled_only THEN r.scheduled_on END,
            (CAST(:equipment_id AS uuid) IS NULL
            AND COALESCE(r.priority_override, r.priority) = 'urgent'
            AND r.status IN ('reported', 'in_progress')) DESC,
            CASE WHEN CAST(:scheduled_by AS date) IS NOT NULL THEN r.scheduled_on END,
            r.created_at DESC, r.id DESC
        LIMIT :limit OFFSET :offset
    """
            ),
            {
                "status": status,
                "priority": priority,
                "maintenance_type": maintenance_type,
                "scheduled_by": scheduled_by,
                "scheduled_from": scheduled_from,
                "scheduled_only": scheduled_only,
                "equipment_id": equipment_id,
                "q": q.strip(),
                "limit": page.limit,
                "offset": page.offset,
            },
        )
    ).mappings()
    return [MaintenanceRequest(**row) for row in rows]


@router_maintenance.post("/requests", status_code=201, dependencies=[manage])
async def create_request(
    body: RequestCreate,
    session: Session,
    ctx: Context,
    key: CreationKey = None,
) -> MaintenanceRequest:
    if body.maintenance_type == "preventive" and body.scheduled_on is None:
        raise HTTPException(422, "Choose a scheduled date for preventive maintenance.")
    equipment = await _equipment(session, body.equipment_id, lock=True)
    id = _record_id(ctx, "request", key)
    inserted = (
        await session.execute(
            text("""
        INSERT INTO maintenance_requests (
            id, tenant_id, equipment_id, title, notes, priority, maintenance_type,
            scheduled_on, initial_scheduled_on
        )
        SELECT CAST(:id AS uuid), e.tenant_id, e.id, :title, :notes, :priority,
            :maintenance_type, :scheduled_on, :scheduled_on
        FROM maintenance_equipment e
        WHERE e.id = :equipment_id AND e.archived_at IS NULL
        ON CONFLICT (id) DO NOTHING RETURNING id
    """),
            {"id": id, **body.model_dump()},
        )
    ).scalar_one_or_none()
    try:
        result = await _get_request(session, id)
    except HTTPException as exc:
        if equipment.archived_at is not None:
            raise HTTPException(
                409, "Restore the equipment before adding maintenance work."
            ) from exc
        raise
    if inserted is not None:
        await _audit(session, ctx, "request", "created", id)
    else:
        original_fields = (
            (
                await session.execute(
                    text("""SELECT priority, initial_scheduled_on AS scheduled_on
                    FROM maintenance_requests WHERE id = :id"""),
                    {"id": id},
                )
            )
            .mappings()
            .one()
        )
        original = result.model_dump(include=set(RequestCreate.model_fields))
        original.update(original_fields)
        if RequestCreate(**original) != body:
            raise HTTPException(409, "This save key was used for a different maintenance request.")
    return result


@router_maintenance.get("/requests/{id}", dependencies=[read])
async def get_request(id: UUID, session: Session) -> MaintenanceRequest:
    return await _get_request(session, id)


@router_maintenance.patch("/requests/{id}/priority", dependencies=[manage])
async def change_priority(
    id: UUID, body: PriorityChange, session: Session, ctx: Context
) -> MaintenanceRequest:
    updated = (
        await session.execute(
            text("""
        UPDATE maintenance_requests SET priority_override = NULLIF(:priority, priority)
        WHERE id = :id AND status <> 'cancelled'
            AND COALESCE(priority_override, priority) = :expected_priority
            AND COALESCE(priority_override, priority) <> :priority
        RETURNING id
    """),
            {"id": id, **body.model_dump()},
        )
    ).scalar_one_or_none()
    result = await _get_request(session, id)
    if updated is not None:
        await _audit(session, ctx, "request", "priority_changed", id, body.model_dump())
    elif result.priority != body.priority:
        raise HTTPException(409, "The repair priority has changed. Reload the request.")
    return result


@router_maintenance.patch("/requests/{id}/schedule", dependencies=[manage])
async def change_schedule(
    id: UUID, body: ScheduleChange, session: Session, ctx: Context
) -> MaintenanceRequest:
    updated = (
        await session.execute(
            text("""
        UPDATE maintenance_requests SET scheduled_on = :scheduled_on
        WHERE id = :id AND status <> 'cancelled'
            AND scheduled_on IS NOT DISTINCT FROM :expected_scheduled_on
            AND scheduled_on IS DISTINCT FROM :scheduled_on
            AND (maintenance_type <> 'preventive' OR CAST(:scheduled_on AS date) IS NOT NULL)
        RETURNING id
    """),
            {"id": id, **body.model_dump()},
        )
    ).scalar_one_or_none()
    result = await _get_request(session, id)
    if result.maintenance_type == "preventive" and body.scheduled_on is None:
        raise HTTPException(409, "Choose a scheduled date for preventive maintenance.")
    if updated is not None:
        await _audit(session, ctx, "request", "schedule_changed", id)
    elif result.scheduled_on != body.scheduled_on:
        raise HTTPException(409, "The repair schedule has changed. Reload the request.")
    return result


@router_maintenance.patch("/requests/{id}/status", dependencies=[manage])
async def change_status(
    id: UUID,
    body: StatusChange,
    session: Session,
    ctx: Context,
) -> MaintenanceRequest:
    cancelling = body.status == "cancelled" and body.expected_status in ("reported", "in_progress")
    if not cancelling and _transitions.get(body.expected_status) != body.status:
        raise HTTPException(409, "Choose the next repair status.")
    version = body.expected_version
    if cancelling and version is None:
        raise HTTPException(409, "Reload the request before cancelling it.")
    if version is None:
        # Legacy requests can only act on the original one-way repair cycle.
        version = _original_versions.get(body.expected_status)
        if version is None:
            raise HTTPException(409, "Reload the request before reopening the repair.")
    updated = (
        await session.execute(
            text("""
        UPDATE maintenance_requests SET status = :status, status_version = status_version + 1
        WHERE id = :id AND status = :expected_status AND status_version = :version RETURNING id
    """),
            {
                "id": id,
                "status": body.status,
                "expected_status": body.expected_status,
                "version": version,
            },
        )
    ).scalar_one_or_none()
    result = await _get_request(session, id)
    if updated is not None:
        await _audit(
            session,
            ctx,
            "request",
            "status_changed",
            id,
            {
                "expected_status": body.expected_status,
                "status": body.status,
                "version": str(version),
            },
        )
    elif result.status != body.status or result.status_version != version + 1:
        raise HTTPException(409, "The repair status has changed. Reload the request.")
    return result
