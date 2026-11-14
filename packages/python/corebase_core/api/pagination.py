"""Bounded pagination for Phase 1 collection endpoints (§30, §56).

A deliberately SMALL contract — not an enterprise query framework:
- ``limit``: safe default, hard maximum (validated, non-negative);
- ``offset``: non-negative; deterministic ``ORDER BY`` accompanies every use
  (audit/events order by ``(occurred_at, id)`` — monotonic and stable even
  under concurrent inserts; rows added during paging appear on later pages
  rather than shifting earlier ones);
- offset/limit is sufficient for Phase 1 scale; cursor pagination remains an
  available future evolution without contract breakage (new query params).
"""

from typing import Annotated

from fastapi import Query

from ..pagination import DEFAULT_LIMIT, MAX_LIMIT


class Page:
    """Validated, bounded paging parameters (FastAPI query dependency)."""

    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> None:
        self.limit = limit
        self.offset = offset


__all__ = ["DEFAULT_LIMIT", "MAX_LIMIT", "Page"]
