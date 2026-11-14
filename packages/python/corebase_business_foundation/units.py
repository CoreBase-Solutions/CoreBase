"""Unit of Measure registry + explicit conversions — Phase 2 (ADR-0019 §2.2).

Deterministic, tenant-scoped unit registry:
- a unit belongs to exactly one **dimension** (mass, length, time, volume,
  quantity, or ANY future data-defined dimension — the universe is open as
  DATA; no Platform Core change is ever needed for a new dimension);
- conversions are EXPLICIT edges between two units of the same dimension,
  stored as exact ``NUMERIC(20,10)`` factors (INV-09 discipline — no binary
  floats anywhere in conversion math);
- conversion between two units resolves through the explicit edge graph
  (BFS over deterministically ordered adjacency) — implicit "smart" defaults
  are deliberately absent: every conversion path is tenant-declared data;
- cross-dimension conversion is rejected structurally (no edge can exist).

Registry writes are maintenance/reference-data operations; reads run inside
the caller's tenant-scoped session (RLS is the access boundary; the composite
FKs declared in models/migration are the integrity boundary).
"""

from collections import deque
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: Exactness bound for stored conversion factors (NUMERIC(20,10)).
FACTOR_PRECISION = 20
FACTOR_SCALE = 10


class UnitError(ValueError):
    """A unit/conversion request violates the UoM contract."""


#: Permissions — namespaced under the foundation's own namespace.
UNIT_READ = "corebase.foundation.units.read"
UNIT_MANAGE = "corebase.foundation.units.manage"


def validate_factor(factor: Decimal | float | bool) -> Decimal:
    """Validate one conversion factor: exact Decimal, strictly positive.

    Floats are rejected outright — a float factor has already lost exactness
    before it could be stored (INV-09 discipline).
    """
    if isinstance(factor, bool | float) or not isinstance(factor, Decimal):
        raise UnitError("conversion factors must be exact Decimal values (no floats)")
    if not factor.is_finite() or factor <= 0:
        raise UnitError("conversion factor must be a finite positive decimal")
    quantized = factor.quantize(Decimal(1).scaleb(-FACTOR_SCALE))
    if quantized != factor:
        raise UnitError(f"factor {factor} exceeds the {FACTOR_SCALE}-digit exactness bound")
    return quantized


class UnitService:
    """Tenant-scoped unit registry and explicit conversion resolution."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def define_unit(self, *, tenant_id: UUID, code: str, dimension: str) -> UUID:
        """Create (or return the existing) unit ``code`` in ``dimension``.

        ``dimension`` is open vocabulary: known physical dimensions are listed
        for convenience, but ANY short identifier is accepted — a 2035 industry
        pack defines ``"warp"`` units without touching the foundation.
        """
        if not code or len(code) > 50:
            raise UnitError("unit code must be 1..50 characters")
        if not dimension or len(dimension) > 50:
            raise UnitError("dimension must be 1..50 characters")
        existing = (
            await self._session.execute(
                text("SELECT id FROM units_of_measure WHERE tenant_id = :tid AND code = :code"),
                {"tid": str(tenant_id), "code": code},
            )
        ).first()
        if existing is not None:
            return UUID(str(existing[0]))
        new_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO units_of_measure (id, tenant_id, code, dimension)"
                " VALUES (:id, :tid, :code, :dim)"
            ),
            {"id": str(new_id), "tid": str(tenant_id), "code": code, "dim": dimension},
        )
        return new_id

    async def get_unit(self, *, tenant_id: UUID, code: str) -> tuple[UUID, str] | None:
        """Return ``(unit_id, dimension)`` for a code, or ``None``."""
        row = (
            await self._session.execute(
                text(
                    "SELECT id, dimension FROM units_of_measure"
                    " WHERE tenant_id = :tid AND code = :code"
                ),
                {"tid": str(tenant_id), "code": code},
            )
        ).first()
        if row is None:
            return None
        return UUID(str(row[0])), str(row[1])

    async def deactivate_unit(self, *, tenant_id: UUID, code: str) -> None:
        """Deactivate (never delete) a unit — reference-data lifecycle."""
        result = await self._session.execute(
            text(
                "UPDATE units_of_measure SET deactivated_at = NOW()"
                " WHERE tenant_id = :tid AND code = :code AND deactivated_at IS NULL"
            ),
            {"tid": str(tenant_id), "code": code},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise UnitError(f"unit not found or already deactivated: {code}")

    async def define_conversion(
        self, *, tenant_id: UUID, from_code: str, to_code: str, factor: Decimal
    ) -> UUID:
        """Declare an explicit directed conversion ``from`` → ``to``.

        Both units must exist, be active, and share ONE dimension. The factor
        is exact decimal, strictly positive, within the 10-digit scale bound.

        Re-declaring an EXISTING edge is an atomic upsert: the single
        ``INSERT … ON CONFLICT … DO UPDATE`` statement replaces the stored
        factor in the same transaction — no second statement can run in an
        aborted transaction, no duplicate row can be created, and the
        returned row identity is stable across re-declarations. The conflict
        target is exactly ``uq_unit_conversions_edge`` (migration 0006), so
        every unrelated integrity failure still propagates unchanged.
        """
        validated = validate_factor(factor)
        src = await self.get_unit(tenant_id=tenant_id, code=from_code)
        dst = await self.get_unit(tenant_id=tenant_id, code=to_code)
        if src is None:
            raise UnitError(f"unknown unit: {from_code}")
        if dst is None:
            raise UnitError(f"unknown unit: {to_code}")
        if src[0] == dst[0]:
            raise UnitError("a unit converts to itself identically; no edge needed")
        if src[1] != dst[1]:
            raise UnitError(f"cross-dimension conversion rejected: {src[1]} → {dst[1]}")
        edge_id = uuid4()
        row = (
            await self._session.execute(
                text(
                    "INSERT INTO unit_conversions"
                    " (id, tenant_id, from_unit_id, to_unit_id, factor)"
                    " VALUES (:id, :tid, :f, :t, :factor)"
                    " ON CONFLICT (tenant_id, from_unit_id, to_unit_id)"
                    " DO UPDATE SET factor = EXCLUDED.factor"
                    " RETURNING id"
                ),
                {
                    "id": str(edge_id),
                    "tid": str(tenant_id),
                    "f": str(src[0]),
                    "t": str(dst[0]),
                    "factor": str(validated),
                },
            )
        ).first()
        if row is None:  # pragma: no cover - upsert + RETURNING always yields one row
            raise UnitError("conversion upsert failed unexpectedly")
        # RETURNING id yields the inserted id on first declaration and the
        # EXISTING edge's id on re-declaration (row identity is stable; only
        # the factor moves).
        return UUID(str(row[0]))

    async def convert(
        self, *, tenant_id: UUID, amount: Decimal | float | bool, from_code: str, to_code: str
    ) -> Decimal:
        """Convert an exact decimal amount through the explicit edge graph.

        Resolution is a deterministic BFS (adjacency iterated in sorted factor
        order, then edge id) so identical data always yields identical paths —
        same input, same output, no ambiguity. Cross-dimension requests fail
        before any search. Amounts must be exact decimals (floats rejected).
        """
        if isinstance(amount, bool | float) or not isinstance(amount, Decimal):
            raise UnitError("conversion amounts must be exact Decimal values")
        if not amount.is_finite():
            raise UnitError("conversion amount must be finite")
        src = await self.get_unit(tenant_id=tenant_id, code=from_code)
        dst = await self.get_unit(tenant_id=tenant_id, code=to_code)
        if src is None:
            raise UnitError(f"unknown unit: {from_code}")
        if dst is None:
            raise UnitError(f"unknown unit: {to_code}")
        if src[1] != dst[1]:
            raise UnitError(f"cross-dimension conversion rejected: {src[1]} → {dst[1]}")
        if src[0] == dst[0]:
            return amount

        # Load the tenant's explicit edges once (RLS scopes rows; composite
        # FKs guarantee both endpoints belong to the same tenant).
        rows = (
            await self._session.execute(
                text(
                    "SELECT c.from_unit_id, c.to_unit_id, c.factor"
                    " FROM unit_conversions c"
                    " JOIN units_of_measure f ON f.id = c.from_unit_id"
                    " JOIN units_of_measure t ON t.id = c.to_unit_id"
                    " WHERE c.tenant_id = :tid"
                    "   AND f.deactivated_at IS NULL AND t.deactivated_at IS NULL"
                ),
                {"tid": str(tenant_id)},
            )
        ).all()

        adjacency: dict[str, list[tuple[str, Decimal]]] = {}
        for f_id, t_id, factor in rows:
            adjacency.setdefault(str(f_id), []).append((str(t_id), Decimal(str(factor))))
        for edges in adjacency.values():
            edges.sort(key=lambda e: (e[1], e[0]))

        # Deterministic BFS from src to dst.
        queue: deque[str] = deque([str(src[0])])
        came_from: dict[str, tuple[str, Decimal]] = {}
        visited: set[str] = {str(src[0])}
        while queue:
            current = queue.popleft()
            for nxt, factor in adjacency.get(current, ()):  # sorted, deterministic
                if nxt in visited:
                    continue
                visited.add(nxt)
                came_from[nxt] = (current, factor)
                if nxt == str(dst[0]):
                    queue.clear()
                    break
                queue.append(nxt)
        if str(dst[0]) not in visited:
            raise UnitError(f"no explicit conversion path declared for {from_code} → {to_code}")

        result = amount
        step = str(dst[0])
        while step != str(src[0]):
            prev, factor = came_from[step]
            result = result * factor
            step = prev
        return result


__all__ = [
    "FACTOR_PRECISION",
    "FACTOR_SCALE",
    "UNIT_MANAGE",
    "UNIT_READ",
    "UnitError",
    "UnitService",
    "validate_factor",
]
