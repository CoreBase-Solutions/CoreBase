"""File/storage foundation — §30 Phase 1, §58 (tenant isolation).

Objects are stored under ``<root>/<tenant_id>/<object_id>`` — the tenant scope
is derived from the caller's TRUSTED tenant context, never from client paths.
Object ids are server-generated UUIDs (no client-controlled file paths, no
traversal surface). Authorization goes through PolicyService; a module UI
showing a file is visibility, not access (§58).
"""

import re
from pathlib import Path
from uuid import UUID, uuid4

from .policy import PolicyService

#: Object ids are UUIDs — anything else is rejected (no traversal).
_OBJECT_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

_STORAGE_PERMISSION = "corebase.storage.objects.manage"


class StorageError(Exception):
    """Raised on invalid object references or policy denials."""


class LocalStorage:
    """Local-disk driver (Phase 1 default). Ports/adapters allow S3+ later."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).resolve()

    def _tenant_dir(self, tenant_id: UUID) -> Path:
        # Resolve + containment check: even a corrupted tenant id cannot
        # escape the storage root.
        tenant_dir = (self._root / str(tenant_id)).resolve()
        if self._root not in tenant_dir.parents:
            raise StorageError("tenant path escapes storage root")
        return tenant_dir

    def _object_path(self, tenant_id: UUID, object_id: str) -> Path:
        if not _OBJECT_ID_RE.match(object_id):
            raise StorageError("invalid object id")
        path = (self._tenant_dir(tenant_id) / object_id).resolve()
        if self._tenant_dir(tenant_id) not in path.parents:
            raise StorageError("object path escapes tenant scope")
        return path

    async def put(
        self,
        *,
        tenant_id: UUID,
        content: bytes,
        policy: PolicyService,
    ) -> str:
        """Store an object in the caller's tenant scope; returns the object id."""
        policy.require(_STORAGE_PERMISSION)
        object_id = str(uuid4())
        path = self._object_path(tenant_id, object_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return object_id

    async def get(
        self,
        *,
        tenant_id: UUID,
        object_id: str,
        policy: PolicyService,
    ) -> bytes:
        """Read an object; tenant scope comes from trusted context only."""
        policy.require(_STORAGE_PERMISSION)
        path = self._object_path(tenant_id, object_id)
        if not path.is_file():
            raise StorageError("object not found")
        return path.read_bytes()

    async def delete(
        self,
        *,
        tenant_id: UUID,
        object_id: str,
        policy: PolicyService,
    ) -> None:
        policy.require(_STORAGE_PERMISSION)
        path = self._object_path(tenant_id, object_id)
        if path.is_file():
            path.unlink()


__all__ = ["LocalStorage", "StorageError"]
