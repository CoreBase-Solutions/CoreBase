"""Fleet's bounded vehicle and odometer endpoints."""

from collections.abc import AsyncIterator
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import (
    AuditService,
    Page,
    SecurityContext,
    get_security_context,
    get_settings,
    is_unique_violation,
    require_permission,
    tenant_session,
)

router_fleet = APIRouter(prefix="/fleet", tags=["fleet"])
read = Depends(require_permission("corebase.fleet.read"))
manage = Depends(require_permission("corebase.fleet.manage"))
Context = Annotated[SecurityContext, Depends(get_security_context)]
Pagination = Annotated[Page, Depends(Page)]
Key = Annotated[UUID | None, Header(alias="Idempotency-Key")]
DriverName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class VehicleIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    plate: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9 -]+$"
        ),
    ]


class VehicleCreate(VehicleIdentity):
    driver: DriverName = ""
    next_service_on: date | None = None


class VehicleUpdate(VehicleIdentity):
    expected_name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    expected_plate: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    driver: DriverName | None = None
    expected_driver: DriverName | None = None
    next_service_on: date | None = None
    expected_next_service_on: date | None = None


class Vehicle(VehicleCreate):
    id: UUID
    kilometers: int | None
    archived_at: datetime | None = None


class ArchiveChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    archived: Annotated[bool, Field(strict=True)]


class ReadingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kilometers: Annotated[int, Field(strict=True, ge=0, le=99_999_999)]


class Reading(ReadingCreate):
    id: UUID
    vehicle_id: UUID
    created_at: datetime


class ServiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serviced_on: date
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
    ]
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    provider: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    kilometers: Annotated[int, Field(strict=True, ge=0, le=99_999_999)] | None = None

    cost: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None

    @model_validator(mode="after")
    def require_currency_with_cost(self) -> "ServiceCreate":
        if (self.cost is None) != (self.currency is None):
            raise ValueError("Enter both the service cost and its currency.")
        return self


class ServiceRecord(ServiceCreate):
    id: UUID
    vehicle_id: UUID


class FleetService(ServiceRecord):
    vehicle_name: str
    plate: str
    archived_at: datetime | None


async def session_for(ctx: Context) -> AsyncIterator[AsyncSession]:
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        yield session


Session = Annotated[AsyncSession, Depends(session_for, scope="function")]
_vehicles = """
    SELECT v.id, v.name, v.plate, v.driver, v.next_service_on, v.archived_at, (
        SELECT r.kilometers FROM fleet_odometer r
        WHERE r.vehicle_id = v.id AND r.tenant_id = v.tenant_id
        ORDER BY r.kilometers DESC, r.id DESC LIMIT 1
    ) AS kilometers
    FROM fleet_vehicles v
"""
_readings = "SELECT id, vehicle_id, kilometers, created_at FROM fleet_odometer"
_service_columns = (
    "id, vehicle_id, serviced_on, description, notes, provider, kilometers, cost, currency"
)


async def _lock_vehicle(session: AsyncSession, ctx: SecurityContext, id: UUID) -> UUID:
    # Serialize changes to the vehicle and its histories.
    lock = uuid5(NAMESPACE_URL, f"corebase.fleet:{ctx.tenant_id}:{id}")
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:lock)"),
        {"lock": int.from_bytes(lock.bytes[:8], byteorder="big", signed=True)},
    )
    return lock


async def _vehicle(session: AsyncSession, id: UUID) -> Vehicle:
    row = (
        (await session.execute(text(_vehicles + " WHERE v.id = :id"), {"id": id}))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Vehicle not found.")
    return Vehicle(**row)


@router_fleet.get("/vehicles", dependencies=[read])
async def vehicles(
    session: Session,
    page: Pagination,
    q: Annotated[str, Query(max_length=120)] = "",
    state: Literal["active", "archived", "all"] = "active",
    service_by: date | None = None,
) -> list[Vehicle]:
    rows = (
        await session.execute(
            text(
                _vehicles
                + """
        WHERE (:state = 'all' OR (v.archived_at IS NOT NULL) = (:state = 'archived'))
            AND (:q = '' OR strpos(lower(v.name), lower(:q)) > 0
                OR strpos(lower(v.plate), lower(:q)) > 0
                OR strpos(lower(v.driver), lower(:q)) > 0)
            AND (CAST(:service_by AS date) IS NULL OR v.next_service_on <= :service_by)
        ORDER BY CASE WHEN CAST(:service_by AS date) IS NOT NULL THEN v.next_service_on END,
            v.name, v.id LIMIT :limit OFFSET :offset
    """
            ),
            {
                "q": q.strip(),
                "state": state,
                "service_by": service_by,
                "limit": page.limit,
                "offset": page.offset,
            },
        )
    ).mappings()
    return [Vehicle(**row) for row in rows]


@router_fleet.get("/vehicles/{id}", dependencies=[read])
async def get_vehicle(id: UUID, session: Session) -> Vehicle:
    return await _vehicle(session, id)


def _normalize_plate(value: str) -> str:
    plate = " ".join(value.upper().split())
    if not any(char.isalnum() for char in plate):
        raise HTTPException(422, "Enter a registration plate.")
    return plate


@router_fleet.patch("/vehicles/{id}", dependencies=[manage])
async def update_vehicle(id: UUID, body: VehicleUpdate, session: Session, ctx: Context) -> Vehicle:
    plate = _normalize_plate(body.plate)
    if body.driver is not None and body.expected_driver is None:
        raise HTTPException(422, "Reload the vehicle before changing its driver.")
    change_service_date = "next_service_on" in body.model_fields_set
    if change_service_date and "expected_next_service_on" not in body.model_fields_set:
        raise HTTPException(422, "Reload the vehicle before changing its service date.")
    await _lock_vehicle(session, ctx, id)
    vehicle = await _vehicle(session, id)
    if vehicle.archived_at is not None:
        raise HTTPException(409, "Restore the vehicle before editing it.")
    driver = vehicle.driver if body.driver is None else body.driver
    service_on = body.next_service_on if change_service_date else vehicle.next_service_on
    previous = (vehicle.name, vehicle.plate, vehicle.driver, vehicle.next_service_on)
    if previous == (body.name, plate, driver, service_on):
        return vehicle
    expected_driver = vehicle.driver if body.driver is None else body.expected_driver
    expected_service = (
        body.expected_next_service_on if change_service_date else vehicle.next_service_on
    )
    if previous != (
        body.expected_name,
        body.expected_plate,
        expected_driver,
        expected_service,
    ):
        raise HTTPException(409, "Vehicle details have changed. Reload the vehicle.")
    try:
        await session.execute(
            text("""UPDATE fleet_vehicles SET name = :name, plate = :plate, driver = :driver,
                        next_service_on = :service_on WHERE id = :id"""),
            {
                "name": body.name,
                "plate": plate,
                "driver": driver,
                "service_on": service_on,
                "id": id,
            },
        )
    except IntegrityError as exc:
        if not is_unique_violation(exc):
            raise
        raise HTTPException(409, "A vehicle with this registration plate already exists.") from exc
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action="corebase.fleet.vehicle.updated",
        resource_type="fleet_vehicle",
        resource_id=str(id),
        context={
            "previous_name": vehicle.name,
            "previous_plate": vehicle.plate,
            "driver_changed": vehicle.driver != driver,
            "service_date_changed": vehicle.next_service_on != service_on,
        },
    )
    return vehicle.model_copy(
        update={"name": body.name, "plate": plate, "driver": driver, "next_service_on": service_on}
    )


@router_fleet.patch("/vehicles/{id}/archive", dependencies=[manage])
async def change_archive(id: UUID, body: ArchiveChange, session: Session, ctx: Context) -> Vehicle:
    await _lock_vehicle(session, ctx, id)
    vehicle = await _vehicle(session, id)
    if (vehicle.archived_at is not None) == body.archived:
        return vehicle
    archived_at = (
        await session.execute(
            text("""UPDATE fleet_vehicles
            SET archived_at = CASE WHEN :archived THEN now() ELSE NULL END
            WHERE id = :id RETURNING archived_at"""),
            {"archived": body.archived, "id": id},
        )
    ).scalar_one()
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action="corebase.fleet.vehicle.archived"
        if body.archived
        else "corebase.fleet.vehicle.restored",
        resource_type="fleet_vehicle",
        resource_id=str(id),
    )
    return vehicle.model_copy(update={"archived_at": archived_at})


@router_fleet.post("/vehicles", status_code=201, dependencies=[manage])
async def create_vehicle(body: VehicleCreate, session: Session, ctx: Context) -> Vehicle:
    id = uuid4()
    plate = _normalize_plate(body.plate)
    inserted = (
        await session.execute(
            text("""
        INSERT INTO fleet_vehicles (id, tenant_id, name, plate, driver, next_service_on)
        VALUES (:id, :tenant, :name, :plate, :driver, :next_service_on)
        ON CONFLICT (tenant_id, plate) DO NOTHING RETURNING id
    """),
            {
                "id": id,
                "tenant": ctx.tenant_id,
                "name": body.name,
                "plate": plate,
                "driver": body.driver,
                "next_service_on": body.next_service_on,
            },
        )
    ).scalar_one_or_none()
    if inserted is None:
        raise HTTPException(409, "A vehicle with this registration plate already exists.")
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action="corebase.fleet.vehicle.created",
        resource_type="fleet_vehicle",
        resource_id=str(id),
    )
    return Vehicle(id=id, kilometers=None, **{**body.model_dump(), "plate": plate})


@router_fleet.get("/vehicles/{id}/odometer", dependencies=[read])
async def readings(id: UUID, session: Session, page: Pagination) -> list[Reading]:
    await _vehicle(session, id)
    rows = (
        await session.execute(
            text(
                _readings
                + """
        WHERE vehicle_id = :id ORDER BY kilometers DESC, id DESC LIMIT :limit OFFSET :offset
    """
            ),
            {"id": id, "limit": page.limit, "offset": page.offset},
        )
    ).mappings()
    return [Reading(**row) for row in rows]


@router_fleet.post("/vehicles/{id}/odometer", status_code=201, dependencies=[manage])
async def record_reading(
    id: UUID,
    body: ReadingCreate,
    session: Session,
    ctx: Context,
    key: Key = None,
) -> Reading:
    lock = await _lock_vehicle(session, ctx, id)
    vehicle = await _vehicle(session, id)
    reading_id = uuid5(lock, f"{ctx.user_id}:{key}") if key is not None else uuid4()
    if key is not None:
        existing = (
            (await session.execute(text(_readings + " WHERE id = :id"), {"id": reading_id}))
            .mappings()
            .first()
        )
        if existing is not None:
            if existing["kilometers"] != body.kilometers:
                raise HTTPException(409, "This save key was used for a different reading.")
            return Reading(**existing)
    if vehicle.archived_at is not None:
        raise HTTPException(409, "Restore this vehicle before adding a reading.")
    if vehicle.kilometers is not None and body.kilometers <= vehicle.kilometers:
        raise HTTPException(409, "Enter a reading higher than the current odometer.")
    row = (
        (
            await session.execute(
                text("""
        INSERT INTO fleet_odometer (id, tenant_id, vehicle_id, kilometers)
        VALUES (:id, :tenant, :vehicle, :km) RETURNING id, vehicle_id, kilometers, created_at
    """),
                {"id": reading_id, "tenant": ctx.tenant_id, "vehicle": id, "km": body.kilometers},
            )
        )
        .mappings()
        .one()
    )
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action="corebase.fleet.odometer.recorded",
        resource_type="fleet_vehicle",
        resource_id=str(id),
        context={"kilometers": body.kilometers},
    )
    return Reading(**row)


@router_fleet.get("/vehicles/{id}/services", dependencies=[read])
async def list_services(
    id: UUID,
    session: Session,
    page: Pagination,
    q: Annotated[str, Query(max_length=160)] = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ServiceRecord]:
    await _vehicle(session, id)
    rows = await _list_services(session, page, q, date_from, date_to, id)
    return [ServiceRecord(**{key: row[key] for key in ServiceRecord.model_fields}) for row in rows]


@router_fleet.get("/services", dependencies=[read])
async def fleet_services(
    session: Session,
    page: Pagination,
    q: Annotated[str, Query(max_length=160)] = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[FleetService]:
    rows = await _list_services(session, page, q, date_from, date_to)
    return [FleetService(**row) for row in rows]


async def _list_services(
    session: AsyncSession,
    page: Page,
    q: str,
    date_from: date | None,
    date_to: date | None,
    vehicle_id: UUID | None = None,
) -> list[dict[str, object]]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(422, "The start date must be on or before the end date.")
    rows = (
        await session.execute(
            text("""SELECT s.id, s.vehicle_id, s.serviced_on, s.description, s.notes, s.provider,
                       s.kilometers, s.cost, s.currency,
                       v.name AS vehicle_name, v.plate, v.archived_at
                FROM fleet_services s JOIN fleet_vehicles v
                    ON s.vehicle_id = v.id AND s.tenant_id = v.tenant_id
                WHERE (CAST(:vehicle_id AS uuid) IS NULL OR s.vehicle_id = :vehicle_id)
                    AND (:q = '' OR strpos(lower(s.description), lower(:q)) > 0
                        OR strpos(lower(s.notes), lower(:q)) > 0
                        OR strpos(lower(s.provider), lower(:q)) > 0
                        OR (CAST(:vehicle_id AS uuid) IS NULL AND (
                            strpos(lower(v.name), lower(:q)) > 0
                            OR strpos(lower(v.plate), lower(:q)) > 0)))
                    AND (CAST(:date_from AS date) IS NULL OR s.serviced_on >= :date_from)
                    AND (CAST(:date_to AS date) IS NULL OR s.serviced_on <= :date_to)
                ORDER BY s.serviced_on DESC, s.created_at DESC, s.id DESC
                LIMIT :limit OFFSET :offset"""),
            {
                "vehicle_id": vehicle_id,
                "q": q.strip(),
                "date_from": date_from,
                "date_to": date_to,
                "limit": page.limit,
                "offset": page.offset,
            },
        )
    ).mappings()
    return [dict(row) for row in rows]


@router_fleet.post("/vehicles/{id}/services", status_code=201, dependencies=[manage])
async def record_service(
    id: UUID,
    body: ServiceCreate,
    session: Session,
    ctx: Context,
    key: Key = None,
) -> ServiceRecord:
    await _lock_vehicle(session, ctx, id)
    vehicle = await _vehicle(session, id)
    service_id = (
        uuid5(NAMESPACE_URL, f"corebase.fleet.service:{ctx.tenant_id}:{ctx.user_id}:{id}:{key}")
        if key is not None
        else uuid4()
    )
    if key is not None:
        existing = (
            (
                await session.execute(
                    text(f"SELECT {_service_columns} FROM fleet_services WHERE id = :id"),
                    {"id": service_id},
                )
            )
            .mappings()
            .first()
        )
        if existing is not None:
            if (
                ServiceCreate(**{field: existing[field] for field in ServiceCreate.model_fields})
                != body
            ):
                raise HTTPException(409, "This save key was used for a different service.")
            return ServiceRecord(**existing)
    if vehicle.archived_at is not None:
        raise HTTPException(409, "Restore this vehicle before logging a service.")
    row = (
        (
            await session.execute(
                text(f"""INSERT INTO fleet_services
            (id, tenant_id, vehicle_id, serviced_on, description, notes, provider, kilometers,
                cost, currency)
            VALUES (:id, :tenant, :vehicle, :serviced_on, :description, :notes,
                :provider, :kilometers, :cost, :currency)
            RETURNING {_service_columns}"""),
                {"id": service_id, "tenant": ctx.tenant_id, "vehicle": id, **body.model_dump()},
            )
        )
        .mappings()
        .one()
    )
    await AuditService(session).record(
        tenant_id=ctx.tenant_id,
        actor_type="user",
        actor_id=str(ctx.user_id),
        action="corebase.fleet.service.recorded",
        resource_type="fleet_vehicle",
        resource_id=str(id),
        context={"service_id": str(service_id)},
    )
    return ServiceRecord(**row)
