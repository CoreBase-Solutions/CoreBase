"""Purchase ORM models — Phase 5 tables (§30 Purchase row; ADR-0019/0020/0021/0022).

Tenant model (ADR-0020 §2 — every row belongs to exactly one tenant):

=======================  ==================================================
Table                    Row owner / lifecycle / integrity
=======================  ==================================================
purchase_vendors         tenant-scoped; deactivate-only Party anchor;
                         vendor is a Party holding the ``vendor`` role
                         (DATA vocabulary, ADR-0021 §3) — composite FK to
                         parties; NO Foundation schema fork
purchase_rfqs            tenant-scoped; draft/sent/awarded/cancelled
                         lifecycle; composite FK to parties (vendor) and
                         users (owner); one-way award markers set once
purchase_rfq_lines       tenant-scoped; composite FK to its RFQ; exact
                         NUMERIC(20,6) target prices + line CHECKs
purchase_orders          tenant-scoped; open/confirmed/cancelled
                         lifecycle; composite FKs to parties (vendor),
                         companies (numbering scope + tenancy CHECK),
                         users (owner), and the awarded RFQ (provenance);
                         document numbers from the Foundation NumberSeries
purchase_order_lines     tenant-scoped; composite FK to its order; exact
                         NUMERIC(20,6) unit prices + line CHECKs
=======================  ==================================================

Cross-tenant references are structurally impossible: every child reference
is a COMPOSITE foreign key (parent_id, tenant_id) → parent (id, tenant_id),
exactly the ADR-0020 convention migrations 0006-0008 established. RLS
(migration 0009) is the access boundary; these composite FKs are the
integrity boundary — the two layers are independent.

The approval hook (§30 "approvals via the Phase 1 primitive") deliberately
stores NO Purchase-side approval state: a large order's confirmation reads
the Phase 1 approvals primitive (``corebase_core.approvals``), which owns
its own table, SoD, policy check, and audit. Purchase only reads the
decision through the primitive's API (Sales precedent).
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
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
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

#: All Phase 5 temporal columns use timestamptz (ARCHITECTURE §19.1).
TZDateTime = DateTime(timezone=True)

#: The canonical monetary column contract (ARCHITECTURE §19.1, INV-09) —
#: NUMERIC(20,6) with an ISO 4217 CHAR(3) code. Shared by every Purchase
#: money column and by the exact-decimal validation invariants.
MONEY_PRECISION = 20
MONEY_SCALE = 6
#: Largest valid integer magnitude: adjusted() must stay below this.
MONEY_INTEGER_DIGITS = MONEY_PRECISION - MONEY_SCALE


def _pk() -> Mapped[UUID]:
    return mapped_column(Uuid(), primary_key=True, default=uuid4)


def _tenant() -> Mapped[UUID]:
    return mapped_column(Uuid(), nullable=False, index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(TZDateTime, nullable=False, server_default="now()")


class PurchaseVendor(Base):
    """A vendor: an organization Party holding the ``vendor`` role (DATA).

    ADR-0021: Party is identity; ``vendor`` is a role the party HOLDS, and
    the role vocabulary is data contributed by the module — not a Party
    subtype and not a Foundation schema fork. This anchor row carries the
    Purchase lifecycle (deactivate-only) and optional display metadata; the
    authoritative identity stays the Foundation Party (composite FK).
    """

    __tablename__ = "purchase_vendors"
    __table_args__ = (
        CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_purchase_vendors_deactivate_after_create",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_vendors_id_tenant"),
        UniqueConstraint("tenant_id", "party_id", name="uq_purchase_vendors_tenant_party"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_purchase_vendors_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_purchase_vendors_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    #: Open vendor reference code (tenant vocabulary; §12 — no catalogs here).
    vendor_code: Mapped[str | None] = mapped_column(String(100))
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class PurchaseRFQ(Base):
    """A request for quotation to one vendor party; awardable one-way.

    The award records provenance on BOTH sides inside ONE transaction (the
    PO row and the RFQ's award markers), CHECK-enforced in migration 0009 —
    an RFQ cannot be double-awarded even under a race (Sales conversion
    precedent, M-P4-1-era hardening applied to the RFQ lifecycle).
    """

    __tablename__ = "purchase_rfqs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'sent', 'awarded', 'cancelled')",
            name="ck_purchase_rfqs_status",
        ),
        CheckConstraint(
            "(status = 'awarded') = (awarded_order_id IS NOT NULL AND awarded_at IS NOT NULL)",
            name="ck_purchase_rfqs_status_award",
        ),
        CheckConstraint(
            "(status IN ('draft', 'sent', 'cancelled')) = (awarded_order_id IS NULL)",
            name="ck_purchase_rfqs_status_not_awarded",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_rfqs_id_tenant"),
        # M1 prerequisite (mirrors migration 0009): unique (id, vendor_party_id,
        # tenant_id) is the FK target of the PO provenance relationship.
        UniqueConstraint(
            "id",
            "vendor_party_id",
            "tenant_id",
            name="uq_purchase_rfqs_id_vendor_tenant",
        ),
        ForeignKeyConstraint(
            ["vendor_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_purchase_rfqs_vendor_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_purchase_rfqs_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["awarded_order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_purchase_rfqs_awarded_order",
            ondelete="RESTRICT",
        ),
        Index("ix_purchase_rfqs_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    vendor_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    awarded_order_id: Mapped[UUID | None] = mapped_column(Uuid())
    awarded_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class PurchaseRFQLine(Base):
    """One requested line of an RFQ (exact target price optional)."""

    __tablename__ = "purchase_rfq_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_purchase_rfq_lines_quantity_positive",
        ),
        CheckConstraint(
            "target_price IS NULL OR target_price > 0",
            name="ck_purchase_rfq_lines_price_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_rfq_lines_id_tenant"),
        UniqueConstraint("rfq_id", "position", name="uq_purchase_rfq_lines_position"),
        CheckConstraint("position > 0", name="ck_purchase_rfq_lines_position_positive"),
        ForeignKeyConstraint(
            ["rfq_id", "tenant_id"],
            ["purchase_rfqs.id", "purchase_rfqs.tenant_id"],
            name="fk_purchase_rfq_lines_rfq",
            ondelete="RESTRICT",
        ),
        Index("ix_purchase_rfq_lines_rfq", "rfq_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    rfq_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Open-vocabulary UoM code resolved through the Foundation registry.
    unit_of_measure: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    #: Optional target price — an RFQ may ask "quote me" without a number.
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    #: L3 alignment: the DDL column (migration 0009, also used for line
    #: ordering) mirrored in metadata so ORM and migration agree.
    created_at: Mapped[datetime] = _created()


class PurchaseOrder(Base):
    """A purchase order to one vendor; confirmation is the numbered act.

    ``po_number`` comes from the Foundation NumberSeries at confirmation
    (per company, doc type ``PO``) — display identity only; UUID identity
    stays authoritative (ADR-0021 §2). ``company_id`` scopes the series and
    records the acting fiscal company (§13.2 direction) and is composite-FK'd
    with a tenancy CHECK. Confirmation of a large order goes through the
    Phase 1 approvals primitive first (§30 exit criterion).
    """

    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'confirmed', 'cancelled')",
            name="ck_purchase_orders_status",
        ),
        CheckConstraint(
            "(status = 'confirmed') = (confirmed_at IS NOT NULL)",
            name="ck_purchase_orders_status_confirmed_at",
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="ck_purchase_orders_status_cancelled_at",
        ),
        CheckConstraint(
            "received_at IS NULL OR status = 'confirmed'",
            name="ck_purchase_orders_receipt_confirmed",
        ),
        CheckConstraint("draft_version > 0", name="ck_purchase_orders_draft_version"),
        CheckConstraint(
            "receipt_note IS NULL OR (received_at IS NOT NULL AND length(trim(receipt_note)) > 0)",
            name="ck_purchase_orders_receipt_note",
        ),
        CheckConstraint(
            "(status IN ('open', 'cancelled')) = (confirmed_at IS NULL)",
            name="ck_purchase_orders_status_confirmed_at_pair",
        ),
        CheckConstraint(
            "company_id IS NOT NULL",
            name="ck_purchase_orders_company_present",
        ),
        # M1 provenance pairing (mirrors migration 0009): rfq_vendor_party_id
        # exists exactly when rfq_id does; the composite FK below makes an
        # order pointing at RFQ(X) while claiming vendor Y structurally
        # impossible.
        CheckConstraint(
            "(rfq_id IS NULL) = (rfq_vendor_party_id IS NULL)",
            name="ck_purchase_orders_rfq_vendor_pair",
        ),
        # REQA hardening (mirrors migration 0009): awarded orders must keep
        # the live vendor column equal to the provenance RFQ vendor, so a
        # privileged row-level UPDATE cannot drift PO.vendor away from
        # RFQ.vendor while the provenance composite FK stays satisfied.
        CheckConstraint(
            "rfq_id IS NULL OR vendor_party_id = rfq_vendor_party_id",
            name="ck_purchase_orders_vendor_matches_rfq_vendor",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_orders_id_tenant"),
        ForeignKeyConstraint(
            ["vendor_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_purchase_orders_vendor_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["rfq_id", "rfq_vendor_party_id", "tenant_id"],
            ["purchase_rfqs.id", "purchase_rfqs.vendor_party_id", "purchase_rfqs.tenant_id"],
            name="fk_purchase_orders_rfq",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["rfq_vendor_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_purchase_orders_rfq_vendor",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_purchase_orders_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_purchase_orders_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_purchase_orders_tenant_status", "tenant_id", "status"),
        Index("ix_purchase_orders_number", "tenant_id", "po_number"),
        # M3 backstop (mirrors migration 0009): at most one PO per awarded RFQ.
        Index(
            "uq_purchase_orders_rfq_award",
            "rfq_id",
            unique=True,
            postgresql_where=sa_text("rfq_id IS NOT NULL"),
        ),
        # NOTE: the FK target-side uniqueness uq_purchase_rfqs_id_vendor_tenant
        # lives on purchase_rfqs (see PurchaseRFQ) — the referenced side of
        # fk_purchase_orders_rfq. It must NOT be duplicated here: a
        # metadata-derived DDL for purchase_orders would then diverge from
        # migration 0009 (L3 alignment discipline).
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    vendor_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Provenance when the order was awarded from an RFQ (composite FK +
    #: status pairing CHECK keeps the award one-way and audit-complete).
    rfq_id: Mapped[UUID | None] = mapped_column(Uuid())
    #: M1 provenance: the RFQ's own vendor, set iff rfq_id is (CHECK-paired).
    rfq_vendor_party_id: Mapped[UUID | None] = mapped_column(Uuid())
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    #: Foundation NumberSeries rendering (display identity; nullable until
    #: confirmation — the series commits atomically with the confirm act).
    po_number: Mapped[str | None] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    received_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    receipt_note: Mapped[str | None] = mapped_column(String(500))
    draft_version: Mapped[int] = mapped_column(nullable=False, server_default=sa_text("1"))
    created_at: Mapped[datetime] = _created()


class PurchaseOrderLine(Base):
    """One priced line of a purchase order (copied from the RFQ at award)."""

    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_purchase_order_lines_quantity_positive",
        ),
        CheckConstraint(
            "unit_price > 0",
            name="ck_purchase_order_lines_price_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_purchase_order_lines_id_tenant"),
        UniqueConstraint("order_id", "position", name="uq_purchase_order_lines_position"),
        CheckConstraint("position > 0", name="ck_purchase_order_lines_position_positive"),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["purchase_orders.id", "purchase_orders.tenant_id"],
            name="fk_purchase_order_lines_order",
            ondelete="RESTRICT",
        ),
        Index("ix_purchase_order_lines_order", "order_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    order_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    created_at: Mapped[datetime] = _created()


__all__ = [
    "MONEY_INTEGER_DIGITS",
    "MONEY_PRECISION",
    "MONEY_SCALE",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "PurchaseRFQ",
    "PurchaseRFQLine",
    "PurchaseVendor",
]
