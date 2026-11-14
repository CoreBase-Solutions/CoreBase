"""Optional reference seam; implementations live outside the Projects module."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from corebase_core import PolicyService


@dataclass(frozen=True)
class RelatedRecord:
    title: str
    url: str


class ProjectReferences(Protocol):
    async def resolve(
        self, kind: str, reference_id: UUID, tenant_id: UUID, policy: PolicyService
    ) -> RelatedRecord | None: ...
