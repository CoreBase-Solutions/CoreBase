"""Purchase vendor service — §30 Purchase row ("Vendors").

A vendor is a Party (ADR-0021 identity) holding the ``vendor`` role as DATA
vocabulary. Registering a vendor does THREE things in ONE transaction: it
creates (or reuses) an active organization Party through the Foundation's
own PartyService semantics, records the ``vendor`` role row in the
Foundation's ``party_roles`` (module-contributed vocabulary, ADR-0021 §3),
and anchors THIS module's deactivate-only ``purchase_vendors`` row. No
Foundation schema fork; no module-local party model.

The vendor anchor is deactivate-only: historical RFQs/POs keep their
provenance reconstructible (reference-data lifecycle convention).
"""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .events import emit_purchase_event

VENDOR_READ = "corebase.purchase.vendor.read"
VENDOR_MANAGE = "corebase.purchase.vendor.manage"

_VENDOR_ROLE = "vendor"
_MAX_TEXT = 300


class VendorError(ValueError):
    """A vendor request violates the Purchase vendor contract."""


class VendorNotFoundError(VendorError):
    """Referenced vendor is invisible in this tenant (no cross-tenant oracle)."""


class VendorStateError(VendorError):
    """The vendor is not in the state the request requires (409 semantics)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise VendorError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise VendorError(f"{field} exceeds {max_length} characters")
    return value


_VENDOR_COLUMNS = (
    "SELECT v.id, v.party_id, v.owner_user_id, v.vendor_code, v.deactivated_at,"
    " v.created_at, p.org_name, p.person_name"
    " FROM purchase_vendors v JOIN parties p ON p.id = v.party_id"
)


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "party_id": str(r[1]),
        "owner_user_id": str(r[2]) if r[2] is not None else None,
        "vendor_code": str(r[3]) if r[3] is not None else None,
        "deactivated_at": str(r[4]) if r[4] is not None else None,
        "created_at": str(r[5]),
        "org_name": str(r[6]) if r[6] is not None else None,
        "person_name": str(r[7]) if r[7] is not None else None,
    }


class VendorService:
    """Vendor registration on Foundation Party identity (role-as-data)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register_vendor(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        actor: Any,
        org_name: str,
        vendor_code: str | None = None,
        owner_user_id: UUID | None = None,
    ) -> UUID:
        """Register a vendor: Party (if new) + ``vendor`` role + anchor row.

        The Party is created as an organization through the SAME table the
        Foundation API writes; the ``vendor`` role is DATA in
        ``party_roles``. One transaction: a failure leaves no half-registered
        vendor.
        """
        _require(policy, VENDOR_MANAGE)
        org_name = _check_text(org_name, field="org_name")
        code = (
            _check_text(vendor_code, field="vendor_code", max_length=100)
            if vendor_code is not None
            else None
        )

        from corebase_core import is_unique_violation

        # Reuse an active organization party with the SAME name when present
        # (Zero Re-Entry, INV-10: the party already exists — do not re-enter).
        existing = (
            await self._session.execute(
                text(
                    "SELECT p.id FROM parties p"
                    " JOIN party_roles r ON r.party_id = p.id AND r.tenant_id = p.tenant_id"
                    " WHERE p.tenant_id = :tid AND p.org_name = :name"
                    "   AND p.deactivated_at IS NULL AND r.role = :role"
                    " ORDER BY p.created_at ASC LIMIT 1"
                ),
                {"tid": str(tenant_id), "name": org_name, "role": _VENDOR_ROLE},
            )
        ).first()
        if existing is not None:
            party_id = UUID(str(existing[0]))
        else:
            party_id = uuid4()
            await self._session.execute(
                text(
                    "INSERT INTO parties (id, tenant_id, party_kind, org_name)"
                    " VALUES (:id, :tid, 'organization', :name)"
                ),
                {"id": str(party_id), "tid": str(tenant_id), "name": org_name},
            )
            await self._session.execute(
                text(
                    "INSERT INTO party_roles (id, tenant_id, party_id, role)"
                    " VALUES (:id, :tid, :pid, :role)"
                ),
                {
                    "id": str(uuid4()),
                    "tid": str(tenant_id),
                    "pid": str(party_id),
                    "role": _VENDOR_ROLE,
                },
            )

        vendor_id = uuid4()
        try:
            await self._session.execute(
                text(
                    "INSERT INTO purchase_vendors"
                    " (id, tenant_id, party_id, owner_user_id, vendor_code)"
                    " VALUES (:id, :tid, :pid, :oid, :code)"
                ),
                {
                    "id": str(vendor_id),
                    "tid": str(tenant_id),
                    "pid": str(party_id),
                    "oid": str(owner_user_id) if owner_user_id else None,
                    "code": code,
                },
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise VendorError("this party is already a registered vendor") from exc
            raise
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.vendor_registered",
            resource_type="purchase_vendor",
            resource_id=str(vendor_id),
            context={"party_id": str(party_id), "org_name": org_name},
        )
        await emit_purchase_event(
            self._session,
            name="purchase.vendor.registered",
            tenant_id=tenant_id,
            actor=actor,
            payload={"vendor_id": str(vendor_id), "party_id": str(party_id)},
        )
        return vendor_id

    async def _require_active_vendor(self, vendor_id: UUID) -> UUID:
        row = (
            await self._session.execute(
                text(
                    "SELECT party_id FROM purchase_vendors"
                    " WHERE id = :vid AND deactivated_at IS NULL"
                ),
                {"vid": str(vendor_id)},
            )
        ).first()
        if row is None:
            raise VendorNotFoundError("vendor not found in this tenant")
        return UUID(str(row[0]))

    async def deactivate_vendor(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        vendor_id: UUID,
    ) -> None:
        """Deactivate the vendor anchor (one-way; Party identity remains)."""
        _require(policy, VENDOR_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE purchase_vendors SET deactivated_at = NOW()"
                " WHERE id = :vid AND deactivated_at IS NULL"
            ),
            {"vid": str(vendor_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            row = (
                await self._session.execute(
                    text("SELECT deactivated_at FROM purchase_vendors WHERE id = :vid"),
                    {"vid": str(vendor_id)},
                )
            ).first()
            if row is None:
                raise VendorNotFoundError("vendor not found")
            raise VendorStateError("vendor is already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.purchase.vendor_deactivated",
            resource_type="purchase_vendor",
            resource_id=str(vendor_id),
        )

    async def get_vendor(self, vendor_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_VENDOR_COLUMNS} WHERE v.id = :vid"), {"vid": str(vendor_id)}
            )
        ).first()
        if row is None:
            return None
        return _row_to_dict(row)

    async def list_vendors(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        q: str = "",
        active: bool | None = None,
        party_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if party_id is not None:
            clauses.append("v.party_id = :pid")
            params["pid"] = str(party_id)
        if active is not None:
            condition = "(v.deactivated_at IS NULL AND p.deactivated_at IS NULL)"
            clauses.append(condition if active else f"NOT {condition}")
        if q.strip():
            clauses.append(
                "(strpos(lower(coalesce(p.org_name, p.person_name, '')), lower(:q)) > 0 "
                "OR strpos(lower(coalesce(v.vendor_code, '')), lower(:q)) > 0)"
            )
            params["q"] = q.strip()
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = (
            await self._session.execute(
                text(
                    f"{_VENDOR_COLUMNS}{where} ORDER BY v.created_at ASC, v.id ASC"
                    " LIMIT :limit OFFSET :offset"
                ),
                params,
            )
        ).all()
        return [_row_to_dict(r) for r in rows]


__all__ = [
    "VENDOR_MANAGE",
    "VENDOR_READ",
    "VendorError",
    "VendorNotFoundError",
    "VendorService",
    "VendorStateError",
]
