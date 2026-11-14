"""Per-company number series — Phase 2 (ADR-0019 §2.2, directive §7).

Human-readable document numbers are DISPLAY identity; internal identity stays
UUID (ADR-0021 §2 — no natural-key coupling). Design:

- one series per ``(tenant, company, doc_type)`` — scope enforced by a UNIQUE
  constraint, so concurrent first definitions cannot fork a series;
- allocation takes the transactional row lock (single-statement
  ``UPDATE … SET counter = counter + n … RETURNING`` — the UPDATE acquires the
  same row lock as ``SELECT … FOR UPDATE``): duplicates are structurally
  impossible, and a rolled-back document leaves an ordinary gap. No
  cross-transaction state, no sequence cache, no external broker;
- allocation runs inside the CALLER's tenant-scoped transaction: the number
  commits exactly when the document commits — never before;
- there is deliberately NO "next number" read API: any peek would either race
  the allocation or freeze numbers that may still roll back. Rendering of the
  format is a pure function exposed for display of ALREADY allocated counters;
- callers allocating several series in one transaction must order the calls by
  series id (stable ordering prevents lock-order deadlocks);
- no Redis/Kafka/RabbitMQ: PostgreSQL row locking is the concurrency control.
"""

from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: Zero-padding width of the numeric component (rendering concern only).
DEFAULT_NUMBER_WIDTH = 8
#: Upper bound for one batch allocation (bounded — never unbounded pulls).
MAX_BATCH_SIZE = 1000


class NumberSeriesError(ValueError):
    """A numbering request violates the number-series contract."""


def render_series_number(
    counter: int,
    *,
    prefix: str = "",
    year_scope: int | None = None,
    width: int = DEFAULT_NUMBER_WIDTH,
) -> str:
    """Render an allocated counter in the configured display format.

    Pure function of configuration + the allocated counter — deterministic,
    no I/O. Format: ``PREFIX-YEAR-COUNTER`` with empty components omitted
    (``INV-2026-00000042``, ``INV-00000042``). Callers render ONLY counters
    that were actually allocated by :meth:`NumberingService.allocate`.
    """
    if counter < 0:
        raise NumberSeriesError("counter must be non-negative")
    if width < 1 or width > 18:
        raise NumberSeriesError("width must be 1..18")
    parts: list[str] = []
    if prefix:
        parts.append(prefix)
    if year_scope is not None:
        parts.append(str(year_scope))
    parts.append(str(counter).zfill(width))
    return "-".join(parts)


class NumberingService:
    """Tenant-scoped document numbering (allocation inside caller's tx)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def ensure_series(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        doc_type: str,
        prefix: str = "",
        year_scope: int | None = None,
    ) -> UUID:
        """Declare (or return the existing) series for a doc type.

        Idempotent configuration act: concurrent creators are serialized by
        the scope UNIQUE constraint (``ON CONFLICT DO NOTHING`` + re-read).
        ``doc_type`` is open, bounded vocabulary — modules and packs introduce
        their own document types (invoice, prescription, waybill…) as DATA;
        no foundation schema change ever ships a new doc type.
        """
        if not doc_type or len(doc_type) > 100:
            raise NumberSeriesError("doc_type must be 1..100 characters")
        if len(prefix) > 20:
            raise NumberSeriesError("prefix must be at most 20 characters")
        existing = (
            await self._session.execute(
                text(
                    "SELECT id FROM number_series"
                    " WHERE tenant_id = :tid AND company_id = :cid AND doc_type = :dt"
                ),
                {"tid": str(tenant_id), "cid": str(company_id), "dt": doc_type},
            )
        ).first()
        if existing is not None:
            return UUID(str(existing[0]))
        series_id = uuid4()
        await self._session.execute(
            text(
                "INSERT INTO number_series"
                " (id, tenant_id, company_id, doc_type, prefix, year_scope, counter, active)"
                " VALUES (:id, :tid, :cid, :dt, :prefix, :ys, 0, true)"
                " ON CONFLICT (tenant_id, company_id, doc_type) DO NOTHING"
            ),
            {
                "id": str(series_id),
                "tid": str(tenant_id),
                "cid": str(company_id),
                "dt": doc_type,
                "prefix": prefix,
                "ys": year_scope,
            },
        )
        row = (
            await self._session.execute(
                text(
                    "SELECT id FROM number_series"
                    " WHERE tenant_id = :tid AND company_id = :cid AND doc_type = :dt"
                ),
                {"tid": str(tenant_id), "cid": str(company_id), "dt": doc_type},
            )
        ).first()
        if row is None:  # pragma: no cover - insert + conflict read cannot miss
            raise NumberSeriesError("series creation failed unexpectedly")
        return UUID(str(row[0]))

    async def allocate(
        self, *, tenant_id: UUID, company_id: UUID, doc_type: str, width: int = DEFAULT_NUMBER_WIDTH
    ) -> tuple[UUID, str]:
        """Atomically allocate the next number of a series.

        Returns ``(series_id, rendered_number)``. The row lock is held until
        the CALLER's transaction ends — concurrent allocators of the same
        series serialize (each gets a distinct counter); different series
        never contend. Missing series is an error: declare it first with
        :meth:`ensure_series` (configuration before use — no implicit series).
        """
        row = (
            await self._session.execute(
                text(
                    "UPDATE number_series"
                    " SET counter = counter + 1"
                    " WHERE tenant_id = :tid AND company_id = :cid AND doc_type = :dt"
                    "   AND active"
                    " RETURNING id, counter, prefix, year_scope"
                ),
                {"tid": str(tenant_id), "cid": str(company_id), "dt": doc_type},
            )
        ).first()
        if row is None:
            raise NumberSeriesError(f"no active number series declared for doc type '{doc_type}'")
        series_id, counter, prefix, year_scope = row
        return (
            UUID(str(series_id)),
            render_series_number(
                int(counter), prefix=str(prefix), year_scope=year_scope, width=width
            ),
        )

    async def allocate_batch(
        self,
        *,
        tenant_id: UUID,
        company_id: UUID,
        doc_type: str,
        count: int,
        width: int = DEFAULT_NUMBER_WIDTH,
    ) -> tuple[UUID, str, str]:
        """Allocate ``count`` consecutive numbers with ONE lock acquisition.

        Returns ``(series_id, first_number, last_number)``. Bounded batch size
        (one lock, deterministic span — the bulk-import shape). The first and
        last rendered numbers bound the inclusive allocated range.
        """
        if count < 1 or count > MAX_BATCH_SIZE:
            raise NumberSeriesError(f"count must be 1..{MAX_BATCH_SIZE}")
        row = (
            await self._session.execute(
                text(
                    "UPDATE number_series"
                    " SET counter = counter + :n"
                    " WHERE tenant_id = :tid AND company_id = :cid AND doc_type = :dt"
                    "   AND active"
                    " RETURNING id, counter, prefix, year_scope"
                ),
                {"n": count, "tid": str(tenant_id), "cid": str(company_id), "dt": doc_type},
            )
        ).first()
        if row is None:
            raise NumberSeriesError(f"no active number series declared for doc type '{doc_type}'")
        series_id, last, prefix, year_scope = row
        first = int(last) - count + 1
        return (
            UUID(str(series_id)),
            render_series_number(first, prefix=str(prefix), year_scope=year_scope, width=width),
            render_series_number(int(last), prefix=str(prefix), year_scope=year_scope, width=width),
        )

    async def deactivate_series(self, *, tenant_id: UUID, company_id: UUID, doc_type: str) -> None:
        """Retire a series (reference-data lifecycle — deactivate, never delete:
        allocated numbers must stay reconstructible forever)."""
        result = await self._session.execute(
            text(
                "UPDATE number_series SET active = false"
                " WHERE tenant_id = :tid AND company_id = :cid AND doc_type = :dt"
                "   AND active"
            ),
            {"tid": str(tenant_id), "cid": str(company_id), "dt": doc_type},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            raise NumberSeriesError("series not found or already inactive")


__all__ = [
    "DEFAULT_NUMBER_WIDTH",
    "MAX_BATCH_SIZE",
    "NumberSeriesError",
    "NumberingService",
    "render_series_number",
]
