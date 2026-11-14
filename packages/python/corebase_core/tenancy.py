"""Tenancy & organization models — ARCHITECTURE.md §12, §13, ADR-0003/0008.

Every tenant-owned row carries ``tenant_id`` UUID NOT NULL and is protected by
forced RLS (INV-03). The **company** is the fiscal/localization boundary
(ADR-0008): it binds the country-pack selection; the user's locale stays
user-level. Branches are optional operational scopes under a company.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from .db_base import Base

TENANT_ID_ANNOTATION: type[UUID] = UUID


def utcnow() -> datetime:
    """Naive UTC timestamp (all storage is UTC; tz-aware only at the API edge)."""
    return datetime.now(UTC).replace(tzinfo=None)


class Tenant(Base):
    """The isolation boundary: all tenant-owned rows reference tenants.id."""

    __tablename__ = "tenants"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    #: Tenant is soft-disabled rather than deleted (audit preservation, §44).
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


class Organization(Base):
    """Tenant-level organization: grouping of companies under one tenant."""

    __tablename__ = "organizations"
    __table_args__ = ()  # RLS applied via migration; tenant_id NOT NULL

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


class Company(Base):
    """Legal entity — the fiscal & localization boundary (ADR-0008).

    ``country_pack`` declares the Country/Localization Pack id bound at the
    company level (e.g. ``corebase.localization.az``); the Platform Core
    contains zero country logic — packs attach through ADR-0013 ports.
    """

    __tablename__ = "companies"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    organization_id: Mapped[UUID | None] = mapped_column(Uuid(), ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(200))
    #: Country-pack binding (fiscal resolution happens ONLY here — ADR-0008).
    country_pack: Mapped[str | None] = mapped_column(String(100))
    currency: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


class Branch(Base):
    """Operational branch under a company (warehouse, office, store…)."""

    __tablename__ = "branches"

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("tenants.id"), nullable=False)
    company_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("companies.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now()
    )


__all__ = ["TENANT_ID_ANNOTATION", "Branch", "Company", "Organization", "Tenant"]
