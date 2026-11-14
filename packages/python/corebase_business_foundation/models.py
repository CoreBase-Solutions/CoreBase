"""Business Foundation ORM models — Phase 2 tables (ADR-0019/0020/0021).

Tenant model (§10 of the Phase 2 directive, answered per table):

===================  ======================================================
Table                Row owner / lifecycle / integrity
===================  ======================================================
parties              tenant-scoped; deactivate-only (referenced identity);
                     UNIQUE (id, tenant_id) enables child composite FKs
party_roles          tenant-scoped; row of the tenant; composite FK to
                     parties; vocabulary is extensible data
party_identifiers    tenant-scoped; composite FK to parties; unique per
                     (tenant, type, value)
party_relationships  tenant-scoped; composite FKs to both party ends;
                     effective interval
contact_points       tenant-scoped; composite FK to parties; deactivate
party_addresses      tenant-scoped; composite FK to parties; deactivate
number_series        tenant-scoped; company-bound; composite FK to
                     companies (Phase 1 parent); allocation state
units_of_measure     tenant-scoped; deactivate; UNIQUE (id, tenant_id)
unit_conversions     tenant-scoped; composite FKs to both units
===================  ======================================================

No table here may be global: every row belongs to exactly one tenant.
Missing tenant context fails closed (RLS predicate below in the migration).
Integrity is enforced by composite tenant-scoped foreign keys (ADR-0020),
independent of RLS. No polymorphic references exist in the foundation.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

#: All Phase 2 temporal columns use timestamptz (ARCHITECTURE §19.1).
TZDateTime = DateTime(timezone=True)


def _pk() -> Mapped[UUID]:
    return mapped_column(Uuid(), primary_key=True, default=uuid4)


def _tenant() -> Mapped[UUID]:
    return mapped_column(Uuid(), nullable=False, index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(TZDateTime, nullable=False, server_default="now()")


class Party(Base):
    """Canonical counterparty identity — person OR organization (ADR-0021).

    A Party is identity, not business role: customer/supplier/vendor and the
    vocabulary of any future industry are roles (``party_roles``) or
    module-owned projections. Identity is stable; referenced parties are
    deactivated, never deleted.
    """

    __tablename__ = "parties"
    __table_args__ = (
        CheckConstraint(
            "(party_kind = 'person' AND person_name IS NOT NULL AND org_name IS NULL)"
            " OR (party_kind = 'organization' AND org_name IS NOT NULL AND person_name IS NULL)",
            name="ck_parties_kind_exactly_one_name",
        ),
        CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_parties_deactivate_after_create",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_parties_id_tenant"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    #: Discriminator: 'person' | 'organization' (closed vocabulary).
    party_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Exactly one of these is populated (CHECK above) — no nullable spaghetti.
    person_name: Mapped[str | None] = mapped_column(String(300))
    org_name: Mapped[str | None] = mapped_column(String(300))
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class PartyRole(Base):
    """One typed role held by a party (extensible vocabulary — data, not schema).

    The foundation seeds only the truly generic ``contact`` role; modules and
    packs contribute further vocabulary through the module system without any
    Platform Core change (ADR-0021 §3).
    """

    __tablename__ = "party_roles"
    __table_args__ = (
        UniqueConstraint("party_id", "tenant_id", "role", name="uq_party_roles_party_tenant_role"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_party_roles_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    role: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = _created()


class PartyIdentifier(Base):
    """Typed identifier (tax number, registration number, external key…).

    Neutral data only: country-specific interpretation lives in country packs
    (ADR-0013). Uniqueness is scoped per (tenant, id_type, value).
    """

    __tablename__ = "party_identifiers"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "id_type", "value", name="uq_party_identifiers_tenant_type_value"
        ),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_party_identifiers_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    id_type: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = _created()


class PartyRelationship(Base):
    """Generic typed relationship between two parties of the SAME tenant.

    Effective-dated (nullable interval = open-ended). Industry relationship
    types are vocabulary/data, never new foundation schema.
    """

    __tablename__ = "party_relationships"
    __table_args__ = (
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_party_relationships_interval",
        ),
        ForeignKeyConstraint(
            ["from_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_party_relationships_from_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["to_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_party_relationships_to_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    from_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    to_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(100), nullable=False)
    valid_from: Mapped[datetime] = _created()
    valid_to: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class ContactPoint(Base):
    """Reachability entry for a party (email/phone/web/other + purpose).

    Neutral categories only; no country validation here — formatting and
    validation are country-pack/provider concerns (ADR-0013, ADR-0021 §9).
    """

    __tablename__ = "contact_points"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('email', 'phone', 'web', 'other')",
            name="ck_contact_points_kind",
        ),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_contact_points_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[str] = mapped_column(String(320), nullable=False)
    purpose: Mapped[str] = mapped_column(String(100), nullable=False, server_default="default")
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class PartyAddress(Base):
    """A neutral address attached to a party (ADR-0021 §9).

    The structure is deliberately country-agnostic: free-form lines plus the
    standard locality fields. ``country_code`` is INERT DATA (ISO 3166 text)
    — zero country logic lives in the foundation; interpretation belongs to
    ``AddressFormatProvider`` implementations (ADR-0013).
    """

    __tablename__ = "party_addresses"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_party_addresses_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_party_addresses_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Neutral, ordered address lines — explicit JSONB (typed list of short
    #: strings, validated at the service edge; a JSONB array of scalars).
    lines: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, default=list)
    postal_code: Mapped[str | None] = mapped_column(String(20))
    locality: Mapped[str | None] = mapped_column(String(200))
    region: Mapped[str | None] = mapped_column(String(200))
    #: Inert ISO 3166-1 alpha-2 text; providers interpret, foundation doesn't.
    country_code: Mapped[str | None] = mapped_column(CHAR(2))
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class NumberSeries(Base):
    """Per-company, per-document-type human numbering configuration.

    ``counter`` is allocation state: every allocation takes a transactional
    row lock (``SELECT … FOR UPDATE``) and increments it — duplicates are
    structurally impossible, rollbacks leave ordinary gaps, and no
    cross-transaction state exists. Format components (prefix/year) are
    display configuration, not storage identity.
    """

    __tablename__ = "number_series"
    __table_args__ = (
        UniqueConstraint("tenant_id", "company_id", "doc_type", name="uq_number_series_scope"),
        UniqueConstraint("id", "tenant_id", name="uq_number_series_id_tenant"),
        CheckConstraint("counter >= 0", name="ck_number_series_counter_nonneg"),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_number_series_company",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(100), nullable=False)
    prefix: Mapped[str] = mapped_column(String(20), nullable=False, server_default="")
    #: Reserved for date-scoped sequences; rendering stays configurable.
    year_scope: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counter: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _created()


class UnitOfMeasure(Base):
    """One unit belonging to a dimension (mass/length/time/volume/quantity/
    custom or future data-defined dimensions — the dimension universe is open
    as DATA; no industry unit is ever added to Platform Core)."""

    __tablename__ = "units_of_measure"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_units_of_measure_tenant_code"),
        UniqueConstraint("id", "tenant_id", name="uq_units_of_measure_id_tenant"),
    )
    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    dimension: Mapped[str] = mapped_column(String(50), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class UnitConversion(Base):
    """Explicit conversion between two units of the SAME dimension.

    ``factor`` is exact NUMERIC — no binary floats anywhere in conversion
    math (INV-09 discipline). Conversions are directional and explicit;
    cross-dimension conversions are rejected by the service layer.
    """

    __tablename__ = "unit_conversions"
    __table_args__ = (
        CheckConstraint("factor > 0", name="ck_unit_conversions_factor_positive"),
        UniqueConstraint(
            "tenant_id", "from_unit_id", "to_unit_id", name="uq_unit_conversions_edge"
        ),
        ForeignKeyConstraint(
            ["from_unit_id", "tenant_id"],
            ["units_of_measure.id", "units_of_measure.tenant_id"],
            name="fk_unit_conversions_from_unit",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["to_unit_id", "tenant_id"],
            ["units_of_measure.id", "units_of_measure.tenant_id"],
            name="fk_unit_conversions_to_unit",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    from_unit_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    to_unit_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    factor: Mapped[Decimal] = mapped_column(Numeric(20, 10), nullable=False)
    created_at: Mapped[datetime] = _created()


Index("ix_party_roles_tenant_party", PartyRole.tenant_id, PartyRole.party_id)
Index("ix_party_identifiers_tenant_party", PartyIdentifier.tenant_id, PartyIdentifier.party_id)
Index(
    "ix_party_relationships_tenant_from",
    PartyRelationship.tenant_id,
    PartyRelationship.from_party_id,
)
Index(
    "ix_party_relationships_tenant_to",
    PartyRelationship.tenant_id,
    PartyRelationship.to_party_id,
)
Index("ix_contact_points_tenant_party", ContactPoint.tenant_id, ContactPoint.party_id)
Index("ix_party_addresses_tenant_party", PartyAddress.tenant_id, PartyAddress.party_id)
Index("ix_number_series_tenant_company", NumberSeries.tenant_id, NumberSeries.company_id)
Index(
    "ix_unit_conversions_tenant_from",
    UnitConversion.tenant_id,
    UnitConversion.from_unit_id,
)
Index("ix_unit_conversions_tenant_to", UnitConversion.tenant_id, UnitConversion.to_unit_id)
