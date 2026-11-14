"""Atomic, bounded customer imports owned by the shared foundation."""

import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from corebase_core import (
    AuditService,
    PolicyService,
    SecurityContext,
    get_security_context,
    get_settings,
    require_permission,
    tenant_session,
)

from .parties import PartyService

router = APIRouter(tags=["foundation"])


class CustomerRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=300)
    party_kind: Literal["person", "organization"] = "organization"
    email: str = Field(default="", max_length=320, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(default="", max_length=320)

    @field_validator("email", "phone", mode="before")
    @classmethod
    def strip_contact(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Customer name must not be blank")
        return value.strip()


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[CustomerRow] = Field(min_length=1, max_length=200)


class ImportResult(BaseModel):
    count: int
    party_ids: list[str]


@router.post("/import", response_model=ImportResult)
async def import_customers(
    body: ImportRequest,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
    ctx: Annotated[SecurityContext, Depends(get_security_context)],
    policy: Annotated[
        PolicyService, Depends(require_permission("corebase.foundation.parties.manage"))
    ],
) -> ImportResult:
    rows = [row.model_dump() for row in body.rows]
    signatures = [json.dumps(row, sort_keys=True).casefold() for row in rows]
    if len(set(signatures)) != len(signatures):
        raise HTTPException(422, "The import contains duplicate rows")
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    async with tenant_session(get_settings(), ctx.tenant_id) as session:
        inserted = (
            await session.execute(
                text(
                    "INSERT INTO foundation_import_batches (id, tenant_id, payload_hash)"
                    " VALUES (:id, :tid, :hash) ON CONFLICT DO NOTHING RETURNING id"
                ),
                {"id": str(key), "tid": str(ctx.tenant_id), "hash": digest},
            )
        ).first()
        if inserted is None:
            previous = (
                await session.execute(
                    text(
                        "SELECT payload_hash, party_ids FROM foundation_import_batches"
                        " WHERE id = :id"
                    ),
                    {"id": str(key)},
                )
            ).one()
            if previous[0] != digest:
                raise HTTPException(409, "This import key belongs to a different file")
            return ImportResult(count=len(previous[1]), party_ids=list(previous[1]))
        service, audit = PartyService(session), AuditService(session)
        ids = []
        for row in body.rows:
            pid = await service.create_party(
                tenant_id=ctx.tenant_id,
                policy=policy,
                party_kind=row.party_kind,
                name=row.name,
                audit=audit,
                actor_id=str(ctx.user_id),
            )
            ids.append(str(pid))
            for kind, value in (("email", row.email), ("phone", row.phone)):
                if value:
                    await service.add_contact_point(
                        tenant_id=ctx.tenant_id,
                        policy=policy,
                        party_id=pid,
                        kind=kind,
                        value=value,
                        purpose="default",
                        audit=audit,
                        actor_id=str(ctx.user_id),
                    )
        await session.execute(
            text(
                "UPDATE foundation_import_batches SET party_ids = CAST(:ids AS jsonb)"
                " WHERE id = :id"
            ),
            {"id": str(key), "ids": json.dumps(ids)},
        )
        await audit.record(
            tenant_id=ctx.tenant_id,
            actor_type="user",
            actor_id=str(ctx.user_id),
            action="corebase.foundation.customers_imported",
            resource_type="customer_import",
            resource_id=str(key),
            context={"count": len(ids)},
        )
    return ImportResult(count=len(ids), party_ids=ids)
