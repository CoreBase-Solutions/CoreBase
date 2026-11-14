"""Inventory catalog service — warehouses, products, reorder policies.

§30 "Warehouses (branch-scoped), products/UoM": warehouses bind to a Phase 1
branch (composite FK + tenancy CHECK), products bind to a Foundation unit
(§30 "products/UoM" — the Foundation unit registry is the single UoM
authority; Inventory does NOT fork a second unit system). Reorder policies
are the tenant data behind the §30 "threshold events" exit criterion.

Permission vocabulary (declared in the manifest, seeded for tenant admins,
enforced through the ONE PolicyService choke point):
- ``corebase.inventory.warehouse.read`` / ``.manage``
- ``corebase.inventory.catalog.read``  / ``.manage``  (products)
- ``corebase.inventory.reorder.manage``             (reorder policies)
"""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .errors import (
    CatalogError,
    ProductNotFoundError,
    WarehouseNotFoundError,
)
from .quantities import _check_exact_nonnegative

WAREHOUSE_READ = "corebase.inventory.warehouse.read"
WAREHOUSE_MANAGE = "corebase.inventory.warehouse.manage"
CATALOG_READ = "corebase.inventory.catalog.read"
CATALOG_MANAGE = "corebase.inventory.catalog.manage"
REORDER_MANAGE = "corebase.inventory.reorder.manage"

_MAX_TEXT = 300
_MAX_CODE = 100


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise CatalogError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise CatalogError(f"{field} exceeds {max_length} characters")
    return value


_WAREHOUSE_COLUMNS = (
    "SELECT id, branch_id, company_id, code, name, deactivated_at, created_at"
    " FROM inventory_warehouses"
)

_PRODUCT_COLUMNS = (
    "SELECT id, code, name, unit_of_measure_id, deactivated_at, created_at,"
    " (SELECT code FROM units_of_measure u WHERE u.id = unit_of_measure_id) AS unit_of_measure"
    " FROM inventory_products"
)


def _warehouse_row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "branch_id": str(r[1]),
        "company_id": str(r[2]),
        "code": str(r[3]),
        "name": str(r[4]),
        "deactivated_at": str(r[5]) if r[5] is not None else None,
        "created_at": str(r[6]),
    }


def _product_row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "code": str(r[1]),
        "name": str(r[2]),
        "unit_of_measure_id": str(r[3]),
        "unit_of_measure": str(r[6]),
        "deactivated_at": str(r[4]) if r[4] is not None else None,
        "created_at": str(r[5]),
    }


class InventoryCatalogService:
    """Tenant-scoped catalog maintenance (reference data; audited)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # -- warehouses ---------------------------------------------------------

    async def create_warehouse(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        branch_id: UUID,
        company_id: UUID,
        code: str,
        name: str,
    ) -> UUID:
        _require(policy, WAREHOUSE_MANAGE)
        code = _check_text(code, field="code", max_length=_MAX_CODE)
        name = _check_text(name, field="name")
        # Branch and company must belong to THIS tenant (RLS scopes the
        # SELECT; the composite FK + tenancy CHECK in migration 0010 are the
        # structural backstop — these pre-checks keep the error a controlled
        # domain one).
        branch = (
            await self._session.execute(
                text("SELECT company_id FROM branches WHERE id = :bid"),
                {"bid": str(branch_id)},
            )
        ).first()
        if branch is None:
            raise WarehouseNotFoundError("referenced branch not found in this tenant")
        if UUID(str(branch[0])) != company_id:
            raise CatalogError("The branch belongs to a different company.")
        company = (
            await self._session.execute(
                text("SELECT 1 FROM companies WHERE id = :cid"),
                {"cid": str(company_id)},
            )
        ).first()
        if company is None:
            raise CatalogError("referenced company not found in this tenant")
        warehouse_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO inventory_warehouses"
                " (id, tenant_id, branch_id, company_id, code, name)"
                " VALUES (:id, :tid, :bid, :cid, :code, :name)"
            ),
            {
                "id": str(warehouse_id),
                "tid": str(tenant_id),
                "bid": str(branch_id),
                "cid": str(company_id),
                "code": code,
                "name": name,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.warehouse_created",
            resource_type="inventory_warehouse",
            resource_id=str(warehouse_id),
            context={"branch_id": str(branch_id), "code": code},
        )
        return warehouse_id

    async def get_warehouse(self, warehouse_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_WAREHOUSE_COLUMNS} WHERE id = :wid"),
                {"wid": str(warehouse_id)},
            )
        ).first()
        return _warehouse_row(row) if row is not None else None

    async def list_warehouses(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        q: str | None = None,
        active_only: bool = False,
        company_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    f"{_WAREHOUSE_COLUMNS}"
                    " WHERE (CAST(:query AS text) IS NULL"
                    " OR code ILIKE :query OR name ILIKE :query)"
                    " AND (NOT :active_only OR deactivated_at IS NULL)"
                    " AND (CAST(:cid AS uuid) IS NULL OR company_id = :cid)"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": min(max(limit, 1), 200),
                    "offset": max(offset, 0),
                    "query": "%"
                    + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    + "%"
                    if q
                    else None,
                    "active_only": active_only,
                    "cid": str(company_id) if company_id else None,
                },
            )
        ).all()
        return [_warehouse_row(r) for r in rows]

    async def deactivate_warehouse(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        warehouse_id: UUID,
    ) -> None:
        _require(policy, WAREHOUSE_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE inventory_warehouses SET deactivated_at = NOW()"
                " WHERE id = :wid AND deactivated_at IS NULL"
            ),
            {"wid": str(warehouse_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT deactivated_at FROM inventory_warehouses WHERE id = :wid"),
                    {"wid": str(warehouse_id)},
                )
            ).first()
            if existing is None:
                raise WarehouseNotFoundError("warehouse not found")
            raise CatalogError("warehouse is already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.warehouse_deactivated",
            resource_type="inventory_warehouse",
            resource_id=str(warehouse_id),
        )

    async def _require_active_warehouse(self, warehouse_id: UUID) -> None:
        row = (
            await self._session.execute(
                text(
                    "SELECT 1 FROM inventory_warehouses WHERE id = :wid AND deactivated_at IS NULL"
                ),
                {"wid": str(warehouse_id)},
            )
        ).first()
        if row is None:
            raise WarehouseNotFoundError("referenced warehouse not found in this tenant")

    # -- products -----------------------------------------------------------

    async def create_product(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        code: str,
        name: str,
        unit_of_measure: str,
    ) -> UUID:
        """Create a product; resolve its stock-keeping unit through the
        Foundation registry (auto-defining an inactive unit is NOT done —
        an unknown unit is a controlled error; declare the unit first)."""
        _require(policy, CATALOG_MANAGE)
        code = _check_text(code, field="code", max_length=_MAX_CODE)
        name = _check_text(name, field="name")
        if not unit_of_measure or len(unit_of_measure) > 50:
            raise CatalogError("unit_of_measure must be 1..50 characters")
        from corebase_business_foundation import UnitError, UnitService

        unit_service = UnitService(self._session)
        unit = await unit_service.get_unit(tenant_id=tenant_id, code=unit_of_measure)
        if unit is None:
            raise CatalogError(f"unknown unit of measure: {unit_of_measure}")
        if unit[1] == "":  # defensive: registry rows always carry a dimension
            raise UnitError("unit registry row is corrupt")
        product_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO inventory_products"
                " (id, tenant_id, code, name, unit_of_measure_id)"
                " VALUES (:id, :tid, :code, :name, :uom)"
            ),
            {
                "id": str(product_id),
                "tid": str(tenant_id),
                "code": code,
                "name": name,
                "uom": str(unit[0]),
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.product_created",
            resource_type="inventory_product",
            resource_id=str(product_id),
            context={"code": code, "unit_of_measure": unit_of_measure},
        )
        return product_id

    async def get_product(self, product_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_PRODUCT_COLUMNS} WHERE id = :pid"),
                {"pid": str(product_id)},
            )
        ).first()
        return _product_row(row) if row is not None else None

    async def list_products(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        q: str | None = None,
        active_only: bool = False,
    ) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    f"{_PRODUCT_COLUMNS}"
                    " WHERE (CAST(:query AS text) IS NULL"
                    " OR code ILIKE :query OR name ILIKE :query)"
                    " AND (NOT :active_only OR deactivated_at IS NULL)"
                    " ORDER BY created_at ASC, id ASC LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": min(max(limit, 1), 200),
                    "offset": max(offset, 0),
                    "query": "%"
                    + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    + "%"
                    if q
                    else None,
                    "active_only": active_only,
                },
            )
        ).all()
        return [_product_row(r) for r in rows]

    async def active_products_by_code(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(f"{_PRODUCT_COLUMNS} WHERE code = ANY(:codes) AND deactivated_at IS NULL"),
                {"codes": codes},
            )
        ).all()
        return {str(row[1]): _product_row(row) for row in rows}

    async def deactivate_product(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        product_id: UUID,
    ) -> None:
        _require(policy, CATALOG_MANAGE)
        result = await self._session.execute(
            text(
                "UPDATE inventory_products SET deactivated_at = NOW()"
                " WHERE id = :pid AND deactivated_at IS NULL"
            ),
            {"pid": str(product_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT deactivated_at FROM inventory_products WHERE id = :pid"),
                    {"pid": str(product_id)},
                )
            ).first()
            if existing is None:
                raise ProductNotFoundError("product not found")
            raise CatalogError("product is already deactivated")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.product_deactivated",
            resource_type="inventory_product",
            resource_id=str(product_id),
        )

    # -- reorder policies ----------------------------------------------------

    async def set_reorder_policy(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        warehouse_id: UUID,
        product_id: UUID,
        reorder_point: Decimal,
    ) -> UUID:
        """Upsert the (warehouse, product) threshold — atomic ON CONFLICT
        upsert on uq_inventory_reorder_policies_scope."""
        _require(policy, REORDER_MANAGE)
        await self._require_active_warehouse(warehouse_id)
        product_row = (
            await self._session.execute(
                text("SELECT 1 FROM inventory_products WHERE id = :pid AND deactivated_at IS NULL"),
                {"pid": str(product_id)},
            )
        ).first()
        if product_row is None:
            raise ProductNotFoundError("referenced product not found in this tenant")
        checked_point = _check_exact_nonnegative(reorder_point, field="reorder_point")
        policy_id = uuid4()
        row = (
            await self._session.execute(
                text(
                    "INSERT INTO inventory_reorder_policies"
                    " (id, tenant_id, warehouse_id, product_id, reorder_point,"
                    " low_stock_flag)"
                    " VALUES (:id, :tid, :wid, :pid, :rp, false)"
                    " ON CONFLICT (tenant_id, warehouse_id, product_id)"
                    " DO UPDATE SET reorder_point = EXCLUDED.reorder_point"
                    " RETURNING id"
                ),
                {
                    "id": str(policy_id),
                    "tid": str(tenant_id),
                    "wid": str(warehouse_id),
                    "pid": str(product_id),
                    "rp": str(checked_point),
                },
            )
        ).first()
        if row is None:  # pragma: no cover - upsert + RETURNING always yields one row
            raise CatalogError("reorder policy upsert failed unexpectedly")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.reorder_policy_set",
            resource_type="inventory_reorder_policy",
            resource_id=str(row[0]),
            context={
                "warehouse_id": str(warehouse_id),
                "product_id": str(product_id),
                "reorder_point": str(checked_point),
            },
        )
        return UUID(str(row[0]))

    async def get_reorder_policy(
        self, warehouse_id: UUID, product_id: UUID
    ) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(
                    "SELECT id, warehouse_id, product_id, reorder_point, low_stock_flag,"
                    " created_at FROM inventory_reorder_policies"
                    " WHERE warehouse_id = :wid AND product_id = :pid"
                ),
                {"wid": str(warehouse_id), "pid": str(product_id)},
            )
        ).first()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "warehouse_id": str(row[1]),
            "product_id": str(row[2]),
            "reorder_point": str(row[3]),
            "low_stock_flag": bool(row[4]),
            "created_at": str(row[5]),
        }

    async def delete_reorder_policy(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor_id: str,
        warehouse_id: UUID,
        product_id: UUID,
    ) -> None:
        _require(policy, REORDER_MANAGE)
        result = await self._session.execute(
            text(
                "DELETE FROM inventory_reorder_policies"
                " WHERE warehouse_id = :wid AND product_id = :pid"
            ),
            {"wid": str(warehouse_id), "pid": str(product_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise CatalogError("reorder policy not found")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.inventory.reorder_policy_deleted",
            resource_type="inventory_reorder_policy",
            resource_id=f"{warehouse_id}:{product_id}",
        )


__all__ = [
    "CATALOG_MANAGE",
    "CATALOG_READ",
    "REORDER_MANAGE",
    "WAREHOUSE_MANAGE",
    "WAREHOUSE_READ",
    "InventoryCatalogService",
]
