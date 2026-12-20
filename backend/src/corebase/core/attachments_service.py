"""Tenant-scoped document attachment storage (local disk, SHA-256 verified, forced RLS)."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.config import get_settings
from corebase.core.errors import NotFoundError, ValidationError
from corebase.core.models import Attachment
from corebase.core.policy import Actor, PolicyService

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB per document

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


async def list_attachments(
    session: AsyncSession,
    actor: Actor,
    *,
    resource_type: str,
    resource_id: str,
) -> list[Attachment]:
    perm = _RESOURCE_READ_PERM.get(resource_type)
    if perm is None:
        raise ValidationError(f"Unsupported attachment resource_type '{resource_type}'.")
    await PolicyService.require(session, actor, perm)
    return list(
        (
            await session.scalars(
                select(Attachment)
                .where(
                    Attachment.resource_type == resource_type,
                    Attachment.resource_id == resource_id,
                )
                .order_by(Attachment.created_at.desc())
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
    await PolicyService.require(session, actor, perm)

    if not resource_id.strip():
        raise ValidationError("resource_id is required.")
    if len(content) == 0:
        raise ValidationError("Uploaded file is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment exceeds the 10 MB maximum file size.")

    att_id = uuid.uuid4()
    safe_name = _clean_filename(filename)
    digest = hashlib.sha256(content).hexdigest()
    storage_key = f"{actor.tenant_id}/{att_id}.bin"
    target = _resolve_blob_path(storage_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    att = Attachment(
        id=att_id,
        tenant_id=actor.tenant_id,
        resource_type=resource_type,
        resource_id=resource_id.strip(),
        filename=safe_name,
        content_type=(content_type or "application/octet-stream")[:120],
        size_bytes=len(content),
        sha256=digest,
        storage_key=storage_key,
        uploaded_by=actor.user_id,
    )
    session.add(att)
    await session.flush()

    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="core.attachment.uploaded",
        resource_type=resource_type,
        resource_id=resource_id.strip(),
        payload={"attachment_id": str(att.id), "filename": safe_name, "size_bytes": len(content)},
    )
    await session.commit()
    return att


async def download_attachment(
    session: AsyncSession,
    actor: Actor,
    attachment_id: UUID,
) -> tuple[Attachment, bytes]:
    att = await session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    perm = _RESOURCE_READ_PERM.get(att.resource_type, "core.party.read")
    await PolicyService.require(session, actor, perm)

    blob_path = _resolve_blob_path(att.storage_key)
    if not blob_path.is_file():
        raise NotFoundError("Attachment file missing from storage.")
    return att, blob_path.read_bytes()


async def delete_attachment(
    session: AsyncSession,
    actor: Actor,
    attachment_id: UUID,
) -> None:
    att = await session.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    perm = _RESOURCE_WRITE_PERM.get(att.resource_type, "core.party.write")
    await PolicyService.require(session, actor, perm)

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
    if blob_path.is_file():
        blob_path.unlink(missing_ok=True)
