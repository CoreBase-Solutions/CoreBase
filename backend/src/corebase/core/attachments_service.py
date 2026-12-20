"""Tenant-scoped document attachment storage (local disk, SHA-256 verified, async I/O, RLS)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.config import get_settings
from corebase.core.errors import ConflictError, NotFoundError, ValidationError
from corebase.core.models import Attachment
from corebase.core.policy import Actor, PolicyService
from corebase.core.query import clamp_pagination

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB per document
DEFAULT_TENANT_STORAGE_QUOTA_BYTES = 500 * 1024 * 1024  # 500 MB per tenant
_STREAM_CHUNK_BYTES = 64 * 1024

# Optional per-resource hooks registered by app wiring (keeps core/ domain-neutral):
# returns (company_id | None, is_locked: bool) for a given (session, resource_id).
ResourceScopeGuard = Callable[[AsyncSession, str], Awaitable[tuple[UUID | None, bool]]]
_RESOURCE_GUARDS: dict[str, ResourceScopeGuard] = {}


def register_attachment_guard(resource_type: str, guard: ResourceScopeGuard) -> None:
    """Register a company-scope & immutability guard for a business resource type."""
    _RESOURCE_GUARDS[resource_type] = guard


SAFE_ATTACHMENT_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/webp",
        "image/gif",
        "text/plain",
        "text/csv",
        "application/csv",
        "application/zip",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/msword",
        "application/octet-stream",
    }
)

_RESOURCE_READ_PERM: dict[str, str] = {
    "party": "core.party.read",
    "company": "core.company.read",
    "deal": "crm.deal.read",
    "sales_order": "sales.order.read",
    "invoice": "invoicing.invoice.read",
    "purchase_order": "purchase.order.read",
    "purchase_bill": "purchase.bill.read",
    "journal_entry": "accounting.entry.read",
    "student": "education.student.read",
    "application": "education.abroad.read",
}

_RESOURCE_WRITE_PERM: dict[str, str] = {
    "party": "core.party.write",
    "company": "core.company.write",
    "deal": "crm.deal.write",
    "sales_order": "sales.order.write",
    "invoice": "invoicing.invoice.write",
    "purchase_order": "purchase.order.write",
    "purchase_bill": "purchase.bill.write",
    "journal_entry": "accounting.entry.draft",
    "student": "education.student.write",
    "application": "education.abroad.write",
}

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def _clean_filename(raw: str) -> str:
    base = Path(raw).name.strip()
    cleaned = _SAFE_NAME_RE.sub("_", base).strip(" .")
    return (cleaned or "document.bin")[:200]


def _safe_content_type(raw: str | None) -> str:
    base = (raw or "").split(";", 1)[0].strip().lower()
    if base in SAFE_ATTACHMENT_CONTENT_TYPES:
        return base
    return "application/octet-stream"


def _storage_root() -> Path:
    root = Path(get_settings().storage_local_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_blob_path(storage_key: str) -> Path:
    root = _storage_root()
    candidate = (root / storage_key).resolve()
    if not candidate.is_relative_to(root):
        raise ValidationError("Invalid attachment storage path.")
    return candidate


def _write_blob_sync(target: Path, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def _unlink_blob_sync(target: Path) -> None:
    target.unlink(missing_ok=True)


def _verify_file_sha256_sync(path: Path, expected_sha256: str) -> None:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            hasher.update(chunk)
    if hasher.hexdigest() != expected_sha256:
        raise ConflictError("Attachment integrity check failed (SHA-256 mismatch).")


async def _resolve_resource_scope(
    session: AsyncSession, resource_type: str, resource_id: str
) -> tuple[UUID | None, bool]:
    guard = _RESOURCE_GUARDS.get(resource_type)
    if guard is None:
        return None, False
    return await guard(session, resource_id)


async def list_attachments(
    session: AsyncSession,
    actor: Actor,
    *,
    resource_type: str,
    resource_id: str,
    limit: int = 100,
    offset: int = 0,
) -> list[Attachment]:
    perm = _RESOURCE_READ_PERM.get(resource_type)
    if perm is None:
        raise ValidationError(f"Unsupported attachment resource_type '{resource_type}'.")
    company_id, _ = await _resolve_resource_scope(session, resource_type, resource_id)
    await PolicyService.require(session, actor, perm, company_id=company_id)
    limit, offset = clamp_pagination(limit, offset, max_limit=200)
    return list(
        (
            await session.scalars(
                select(Attachment)
                .where(
                    Attachment.resource_type == resource_type,
                    Attachment.resource_id == resource_id,
                )
                .order_by(Attachment.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )


async def upload_attachment(
    session: AsyncSession,
    actor: Actor,
    *,
    resource_type: str,
    resource_id: str,
    filename: str,
    content_type: str,
    content: bytes,
) -> Attachment:
    perm = _RESOURCE_WRITE_PERM.get(resource_type)
    if perm is None:
        raise ValidationError(f"Unsupported attachment resource_type '{resource_type}'.")
    clean_resource_id = resource_id.strip()
    if not clean_resource_id:
        raise ValidationError("resource_id is required.")

    company_id, is_locked = await _resolve_resource_scope(session, resource_type, clean_resource_id)
    await PolicyService.require(session, actor, perm, company_id=company_id)
    if is_locked:
        raise ConflictError(f"Cannot modify attachments on a locked or posted {resource_type}.")

    if len(content) == 0:
        raise ValidationError("Uploaded file is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment exceeds the 10 MB maximum file size.")

    # P0-SEC-5: Per-tenant storage quota check
    used_bytes = int(
        (await session.scalar(select(func.coalesce(func.sum(Attachment.size_bytes), 0)))) or 0
    )
    if used_bytes + len(content) > DEFAULT_TENANT_STORAGE_QUOTA_BYTES:
        raise ConflictError("Tenant attachment storage quota exceeded.")

    att_id = uuid.uuid4()
    safe_name = _clean_filename(filename)
    safe_mime = _safe_content_type(content_type)
    digest = hashlib.sha256(content).hexdigest()
    storage_key = f"{actor.tenant_id}/{att_id}.bin"
    target = _resolve_blob_path(storage_key)
    await asyncio.to_thread(_write_blob_sync, target, content)

    att = Attachment(
        id=att_id,
        tenant_id=actor.tenant_id,
        resource_type=resource_type,
        resource_id=clean_resource_id,
        filename=safe_name,
        content_type=safe_mime[:120],
        size_bytes=len(content),
        sha256=digest,
        storage_key=storage_key,
        uploaded_by=actor.user_id,
    )
    try:
        session.add(att)
        await session.flush()

        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="core.attachment.uploaded",
            resource_type=resource_type,
            resource_id=clean_resource_id,
            payload={
                "attachment_id": str(att.id),
                "filename": safe_name,
                "size_bytes": len(content),
            },
        )
        await session.commit()
    except Exception:
        await asyncio.to_thread(_unlink_blob_sync, target)
        await session.rollback()
        raise
    return att


async def prepare_attachment_stream(
    session: AsyncSession,
    actor: Actor,
    attachment_id: UUID,
) -> tuple[Attachment, Path]:
    """Authorize and integrity-check an attachment before streaming from disk."""
    att = await session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    perm = _RESOURCE_READ_PERM.get(att.resource_type)
    if perm is None:
        raise ValidationError(f"Unsupported attachment resource_type '{att.resource_type}'.")
    company_id, _ = await _resolve_resource_scope(session, att.resource_type, att.resource_id)
    await PolicyService.require(session, actor, perm, company_id=company_id)

    blob_path = _resolve_blob_path(att.storage_key)
    if not await asyncio.to_thread(blob_path.is_file):
        raise NotFoundError("Attachment file missing from storage.")
    await asyncio.to_thread(_verify_file_sha256_sync, blob_path, att.sha256)
    return att, blob_path


async def stream_blob_chunks(blob_path: Path) -> AsyncIterator[bytes]:
    """Yield file chunks asynchronously without blocking the event loop."""
    with blob_path.open("rb") as fh:
        while True:
            chunk = await asyncio.to_thread(fh.read, _STREAM_CHUNK_BYTES)
            if not chunk:
                break
            yield chunk


async def download_attachment(
    session: AsyncSession,
    actor: Actor,
    attachment_id: UUID,
) -> tuple[Attachment, bytes]:
    att, blob_path = await prepare_attachment_stream(session, actor, attachment_id)
    blob = await asyncio.to_thread(blob_path.read_bytes)
    return att, blob


async def delete_attachment(
    session: AsyncSession,
    actor: Actor,
    attachment_id: UUID,
) -> None:
    att = await session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    perm = _RESOURCE_WRITE_PERM.get(att.resource_type)
    if perm is None:
        raise ValidationError(f"Unsupported attachment resource_type '{att.resource_type}'.")
    company_id, is_locked = await _resolve_resource_scope(
        session, att.resource_type, att.resource_id
    )
    await PolicyService.require(session, actor, perm, company_id=company_id)
    if is_locked:
        raise ConflictError(
            f"Cannot delete attachments from a locked or posted {att.resource_type}."
        )

    blob_path = _resolve_blob_path(att.storage_key)
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.attachment.deleted",
        resource_type=att.resource_type,
        resource_id=att.resource_id,
        payload={"attachment_id": str(att.id), "filename": att.filename},
    )
    await session.delete(att)
    await session.commit()
    await asyncio.to_thread(_unlink_blob_sync, blob_path)
