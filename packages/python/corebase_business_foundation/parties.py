"""Party service — Phase 2 (ADR-0021, directive I4/I5).

The one service layer for party identity, roles, identifiers, relationships,
contact points, and addresses. Conventions:

- authorization flows through PolicyService (the single authorization choke
  point, INV-21) — mutating methods require explicit permissions; there is no
  other authorization path;
- every mutation is audited through the ONE AuditService (INV-08) — audit
  events are business events (``corebase.party.*``), not the platform's
  security-sensitive chain set;
- all data access runs inside the CALLER's tenant-scoped session (RLS is the
  access boundary; the ADR-0020 composite FKs are the integrity boundary —
  e.g. a contact point can never attach to another tenant's party, even if
  application code were buggy);
- lifecycle is deactivate/reactivate (never delete referenced identity);
- no industry vocabulary anywhere: roles, identifier types, relationship
  types, and contact purposes are open, bounded, tenant-declared DATA;
- no merge/dedup machinery (ADR-0021 §7 — design seam only).
"""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

#: Permissions — namespaced under the foundation's own namespace.
PARTY_READ = "corebase.foundation.parties.read"
PARTY_MANAGE = "corebase.foundation.parties.manage"

_KINDS = ("person", "organization")
_CONTACT_KINDS = ("email", "phone", "web", "other")
_MAX_LIST_LENGTH = 20
_MAX_TEXT = 300


class PartyError(ValueError):
    """A party request violates the party contract (validation, not authz)."""


class PartyNotFoundError(PartyError):
    """A referenced party does not exist in the caller's tenant context.

    Distinct subclass so the API layer can map an absent resource to 404
    while validation/state conflicts stay 409. RLS makes this indistinguishable
    from "exists in another tenant" - deliberately: no cross-tenant oracle.
    """


class PartyDeactivatedError(PartyError):
    """A referenced party is deactivated and cannot gain new references."""


_INACTIVE_PARTY_SQL = "SELECT 1 FROM parties WHERE id = :pid AND deactivated_at IS NULL"
_EXISTS_PARTY_SQL = "SELECT 1 FROM parties WHERE id = :pid"


async def _require_active_party(session: AsyncSession, party_id: UUID) -> None:
    """The referenced party must exist AND be active in THIS tenant (ADR-0021
    §8: deactivated identities cannot gain new child references). Raises
    :class:`PartyNotFoundError` when the party is invisible (absent or
    other-tenant - indistinguishable by design) and
    :class:`PartyDeactivatedError` when it exists but is deactivated."""
    active = (await session.execute(text(_INACTIVE_PARTY_SQL), {"pid": str(party_id)})).first()
    if active is not None:
        return
    exists = (await session.execute(text(_EXISTS_PARTY_SQL), {"pid": str(party_id)})).first()
    if exists is not None:
        raise PartyDeactivatedError("party is deactivated")
    raise PartyNotFoundError("party not found")


def _require(policy: PolicyService, permission: str) -> None:
    """Deny-by-default authorization through the ONE choke point."""
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise PartyError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise PartyError(f"{field} exceeds {max_length} characters")
    return value


def _check_optional_text(
    value: str | None, *, field: str, max_length: int = _MAX_TEXT
) -> str | None:
    if value is None:
        return None
    return _check_text(value, field=field, max_length=max_length)


def _check_list(lines: list[str] | None, *, field: str) -> list[str] | None:
    if lines is None:
        return None
    if len(lines) > _MAX_LIST_LENGTH:
        raise PartyError(f"{field} may contain at most {_MAX_LIST_LENGTH} entries")
    return [
        _check_text(line, field=f"{field}[{i}]", max_length=200) for i, line in enumerate(lines)
    ]


class PartyService:
    """Party identity, roles, identifiers, relationships, reachability."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # -- identity -----------------------------------------------------------

    async def create_party(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_kind: str,
        name: str,
        audit: AuditService,
        actor_id: str,
    ) -> UUID:
        """Create a person OR organization party (exactly one — ADR-0021 §2)."""
        _require(policy, PARTY_MANAGE)
        if party_kind not in _KINDS:
            raise PartyError(f"party_kind must be one of {_KINDS}")
        name = _check_text(name, field="name")
        person_name = name if party_kind == "person" else None
        org_name = name if party_kind == "organization" else None
        party_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO parties (id, tenant_id, party_kind, person_name, org_name)"
                " VALUES (:id, :tid, :kind, :pname, :oname)"
            ),
            {
                "id": str(party_id),
                "tid": str(tenant_id),
                "kind": party_kind,
                "pname": person_name,
                "oname": org_name,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.created",
            resource_type="party",
            resource_id=str(party_id),
            context={"party_kind": party_kind},
        )
        return party_id

    async def deactivate_party(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        audit: AuditService,
        actor_id: str,
    ) -> None:
        """Deactivate a referenced identity (deactivation, never deletion)."""
        _require(policy, PARTY_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE parties SET deactivated_at = NOW()"
                " WHERE id = :pid AND deactivated_at IS NULL"
            ),
            {"pid": str(party_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PartyError("party not found or already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.deactivated",
            resource_type="party",
            resource_id=str(party_id),
        )

    async def reactivate_party(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        audit: AuditService,
        actor_id: str,
    ) -> None:
        """Reactivate a previously deactivated party (ADR-0021 §8)."""
        _require(policy, PARTY_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE parties SET deactivated_at = NULL"
                " WHERE id = :pid AND deactivated_at IS NOT NULL"
            ),
            {"pid": str(party_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PartyError("party not found or not deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.reactivated",
            resource_type="party",
            resource_id=str(party_id),
        )

    async def get_party(self, party_id: UUID) -> dict[str, Any] | None:
        """Read one party (RLS scopes to the tenant; no authz on reads beyond
        the route's declared permission — PolicyService holds the choke point)."""
        row = (
            await self._session.execute(
                text(
                    "SELECT id, party_kind, person_name, org_name, deactivated_at, created_at"
                    " FROM parties WHERE id = :pid"
                ),
                {"pid": str(party_id)},
            )
        ).first()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "party_kind": str(row[1]),
            "name": row[2] if row[2] is not None else row[3],
            "deactivated": row[4] is not None,
            "created_at": str(row[5]),
        }

    async def list_parties(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        q: str = "",
        party_kind: str | None = None,
        active: bool | None = None,
        newest: bool = False,
    ) -> list[dict[str, Any]]:
        """Bounded, deterministically ordered party listing (RLS-scoped)."""
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, party_kind, person_name, org_name, deactivated_at, created_at"
                    " FROM parties WHERE"
                    " strpos(lower(coalesce(person_name, org_name)), lower(:q)) > 0"
                    " AND (CAST(:kind AS text) IS NULL OR party_kind = :kind)"
                    " AND (CAST(:active AS boolean) IS NULL OR (deactivated_at IS NULL) = :active)"
                    + (
                        " ORDER BY created_at DESC, id DESC"
                        if newest
                        else " ORDER BY created_at ASC, id ASC"
                    )
                    + " LIMIT :limit OFFSET :offset"
                ),
                {"limit": limit, "offset": offset, "q": q, "kind": party_kind, "active": active},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "party_kind": str(r[1]),
                "name": r[2] if r[2] is not None else r[3],
                "deactivated": r[4] is not None,
                "created_at": str(r[5]),
            }
            for r in rows
        ]

    # -- roles ---------------------------------------------------------------

    async def assign_role(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        role: str,
        audit: AuditService,
        actor_id: str,
    ) -> UUID:
        """Attach one typed role to a party (extensible DATA vocabulary).

        Concurrent duplicate assignments are serialized by the UNIQUE scope
        and surface as :class:`PartyError` (conflict), never a raw 500.
        """
        _require(policy, PARTY_MANAGE)
        role = _check_text(role, field="role", max_length=100)
        await _require_active_party(self._session, party_id)
        from corebase_core import is_unique_violation

        role_id = uuid4()
        try:
            await self._session.execute(
                text(
                    "INSERT INTO party_roles (id, tenant_id, party_id, role)"
                    " VALUES (:id, :tid, :pid, :role)"
                ),
                {"id": str(role_id), "tid": str(tenant_id), "pid": str(party_id), "role": role},
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise PartyError("role already assigned to this party") from exc
            raise
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.role_assigned",
            resource_type="party_role",
            resource_id=str(role_id),
            context={"party_id": str(party_id), "role": role},
        )
        return role_id

    async def list_roles(self, party_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT role, created_at FROM party_roles"
                    " WHERE party_id = :pid ORDER BY created_at ASC, role ASC"
                ),
                {"pid": str(party_id)},
            )
        ).all()
        return [{"role": str(r[0]), "created_at": str(r[1])} for r in rows]

    # -- identifiers ---------------------------------------------------------

    async def add_identifier(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        id_type: str,
        value: str,
        audit: AuditService,
        actor_id: str,
    ) -> UUID:
        """Attach a typed identifier; per-(tenant, type, value) uniqueness."""
        _require(policy, PARTY_MANAGE)
        id_type = _check_text(id_type, field="id_type", max_length=50)
        value = _check_text(value, field="value", max_length=200)
        await _require_active_party(self._session, party_id)
        from corebase_core import is_unique_violation

        identifier_id = uuid4()
        try:
            await self._session.execute(
                text(
                    "INSERT INTO party_identifiers (id, tenant_id, party_id, id_type, value)"
                    " VALUES (:id, :tid, :pid, :idt, :val)"
                ),
                {
                    "id": str(identifier_id),
                    "tid": str(tenant_id),
                    "pid": str(party_id),
                    "idt": id_type,
                    "val": value,
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise PartyError("identifier value already registered for this type") from exc
            raise
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.identifier_added",
            resource_type="party_identifier",
            resource_id=str(identifier_id),
            context={"party_id": str(party_id), "id_type": id_type},
        )
        return identifier_id

    async def list_identifiers(self, party_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id_type, value, created_at FROM party_identifiers"
                    " WHERE party_id = :pid ORDER BY id_type ASC, value ASC"
                ),
                {"pid": str(party_id)},
            )
        ).all()
        return [{"id_type": str(r[0]), "value": str(r[1]), "created_at": str(r[2])} for r in rows]

    # -- relationships -------------------------------------------------------

    async def add_relationship(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        from_party_id: UUID,
        to_party_id: UUID,
        relationship_type: str,
        audit: AuditService,
        actor_id: str,
        valid_to: Any = None,
    ) -> UUID:
        """Declare a typed relationship between two parties of THIS tenant.

        Both endpoints are composite-FK-bound to the tenant: a cross-tenant
        endpoint fails on the constraint even before RLS would deny it.
        """
        _require(policy, PARTY_MANAGE)
        relationship_type = _check_text(
            relationship_type, field="relationship_type", max_length=100
        )
        if from_party_id == to_party_id:
            raise PartyError("a party cannot relate to itself")
        for pid in (from_party_id, to_party_id):
            await _require_active_party(self._session, pid)
        relationship_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO party_relationships"
                " (id, tenant_id, from_party_id, to_party_id, relationship_type, valid_to)"
                " VALUES (:id, :tid, :f, :t, :rt, :vt)"
            ),
            {
                "id": str(relationship_id),
                "tid": str(tenant_id),
                "f": str(from_party_id),
                "t": str(to_party_id),
                "rt": relationship_type,
                "vt": valid_to,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.relationship_added",
            resource_type="party_relationship",
            resource_id=str(relationship_id),
            context={
                "from_party_id": str(from_party_id),
                "to_party_id": str(to_party_id),
                "relationship_type": relationship_type,
            },
        )
        return relationship_id

    async def end_relationship(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        relationship_id: UUID,
        audit: AuditService,
        actor_id: str,
    ) -> None:
        """Close an open relationship interval (effective-dated, never deleted)."""
        _require(policy, PARTY_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE party_relationships SET valid_to = NOW()"
                " WHERE id = :rid AND valid_to IS NULL"
            ),
            {"rid": str(relationship_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PartyError("relationship not found or already ended")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.relationship_ended",
            resource_type="party_relationship",
            resource_id=str(relationship_id),
        )

    # -- contact points ------------------------------------------------------

    async def add_contact_point(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        kind: str,
        value: str,
        audit: AuditService,
        actor_id: str,
        purpose: str = "default",
    ) -> UUID:
        """Attach a reachability entry (neutral categories only)."""
        _require(policy, PARTY_MANAGE)
        if kind not in _CONTACT_KINDS:
            raise PartyError(f"kind must be one of {_CONTACT_KINDS}")
        value = _check_text(value, field="value", max_length=320)
        purpose = _check_text(purpose, field="purpose", max_length=100)
        await _require_active_party(self._session, party_id)
        contact_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO contact_points (id, tenant_id, party_id, kind, value, purpose)"
                " VALUES (:id, :tid, :pid, :kind, :val, :purpose)"
            ),
            {
                "id": str(contact_id),
                "tid": str(tenant_id),
                "pid": str(party_id),
                "kind": kind,
                "val": value,
                "purpose": purpose,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.contact_added",
            resource_type="contact_point",
            resource_id=str(contact_id),
            context={"party_id": str(party_id), "kind": kind, "purpose": purpose},
        )
        return contact_id

    async def deactivate_contact_point(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        contact_point_id: UUID,
        audit: AuditService,
        actor_id: str,
    ) -> None:
        _require(policy, PARTY_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE contact_points SET deactivated_at = NOW()"
                " WHERE id = :cid AND deactivated_at IS NULL"
            ),
            {"cid": str(contact_point_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PartyError("contact point not found or already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.contact_deactivated",
            resource_type="contact_point",
            resource_id=str(contact_point_id),
        )

    async def list_contact_points(self, party_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, kind, value, purpose, deactivated_at FROM contact_points"
                    " WHERE party_id = :pid ORDER BY created_at ASC, id ASC"
                ),
                {"pid": str(party_id)},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "kind": str(r[1]),
                "value": str(r[2]),
                "purpose": str(r[3]),
                "deactivated": r[4] is not None,
            }
            for r in rows
        ]

    # -- addresses -----------------------------------------------------------

    async def add_address(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        party_id: UUID,
        audit: AuditService,
        actor_id: str,
        lines: list[str] | None = None,
        postal_code: str | None = None,
        locality: str | None = None,
        region: str | None = None,
        country_code: str | None = None,
    ) -> UUID:
        """Attach a neutral address (country_code is INERT ISO text — no
        country logic lives in the foundation; ADR-0013 providers interpret)."""
        _require(policy, PARTY_MANAGE)
        lines = _check_list(lines, field="lines")
        postal_code = _check_optional_text(postal_code, field="postal_code", max_length=20)
        locality = _check_optional_text(locality, field="locality", max_length=200)
        region = _check_optional_text(region, field="region", max_length=200)
        if country_code is not None:
            if len(country_code) != 2 or not country_code.isascii() or not country_code.isalpha():
                raise PartyError("country_code must be ISO 3166-1 alpha-2 text")
            country_code = country_code.upper()
        if lines is None and postal_code is None and locality is None and region is None:
            raise PartyError("an address requires at least one address component")
        await _require_active_party(self._session, party_id)
        address_id = uuid4()
        import json

        await self._session.execute(
            text(
                "INSERT INTO party_addresses"
                " (id, tenant_id, party_id, lines, postal_code, locality, region, country_code)"
                " VALUES (:id, :tid, :pid, CAST(:lines AS jsonb), :pc, :loc, :reg, :cc)"
            ),
            {
                "id": str(address_id),
                "tid": str(tenant_id),
                "pid": str(party_id),
                "lines": json.dumps(lines or []),
                "pc": postal_code,
                "loc": locality,
                "reg": region,
                "cc": country_code,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.address_added",
            resource_type="party_address",
            resource_id=str(address_id),
            context={"party_id": str(party_id), "country_code": country_code},
        )
        return address_id

    async def deactivate_address(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        address_id: UUID,
        audit: AuditService,
        actor_id: str,
    ) -> None:
        _require(policy, PARTY_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE party_addresses SET deactivated_at = NOW()"
                " WHERE id = :aid AND deactivated_at IS NULL"
            ),
            {"aid": str(address_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise PartyError("address not found or already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.party.address_deactivated",
            resource_type="party_address",
            resource_id=str(address_id),
        )

    async def list_addresses(self, party_id: UUID) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    "SELECT id, lines, postal_code, locality, region, country_code, deactivated_at"
                    " FROM party_addresses WHERE party_id = :pid"
                    " ORDER BY created_at ASC, id ASC"
                ),
                {"pid": str(party_id)},
            )
        ).all()
        return [
            {
                "id": str(r[0]),
                "lines": r[1] if isinstance(r[1], list) else [],
                "postal_code": r[2],
                "locality": r[3],
                "region": r[4],
                "country_code": r[5],
                "deactivated": r[6] is not None,
            }
            for r in rows
        ]


__all__ = [
    "PARTY_MANAGE",
    "PARTY_READ",
    "PartyDeactivatedError",
    "PartyError",
    "PartyNotFoundError",
    "PartyService",
]
