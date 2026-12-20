"""Shared query pagination, LIKE escaping, and bounded upload helpers."""

from __future__ import annotations

from typing import Protocol

from corebase.core.errors import ValidationError

MAX_PAGE_LIMIT = 100
_UPLOAD_CHUNK_BYTES = 64 * 1024


class _AsyncReadableUpload(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards (``, ``%``, ``_``) for safe ``ilike(..., escape='\\')``."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def clamp_pagination(
    limit: int, offset: int, *, max_limit: int = MAX_PAGE_LIMIT
) -> tuple[int, int]:
    """Clamp pagination bounds consistently across all list services."""
    return max(1, min(limit, max_limit)), max(0, offset)


async def read_upload_limited(
    upload: _AsyncReadableUpload,
    *,
    max_bytes: int,
    label: str = "Uploaded file",
) -> bytes:
    """Stream an upload in chunks and abort immediately if it exceeds ``max_bytes``."""
    buf = bytearray()
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            mb = max_bytes / (1024 * 1024)
            raise ValidationError(f"{label} exceeds the {mb:.0f} MB maximum file size.")
    return bytes(buf)
