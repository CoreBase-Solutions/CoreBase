"""Sales ORM models — Phase 4 tables (§30 Sales row; ADR-0019/0020/0021/0022).

Tenant model (ADR-0020 §2 — every row belongs to exactly one tenant):

=======================  ==================================================
Table                    Row owner / lifecycle / integrity
=======================  ==================================================
sales_price_books        tenant-scoped; per-(party, product) ACTIVE price
                         rows (open vocabulary, exact NUMERIC(20,6));
                         deactivate-only (no destructive price deletes)
sales_quotes             tenant-scoped; open/converted one-way lifecycle;
                         composite FKs to parties (customer + optional
                         sell-to contact person — Foundation-owned identity,
                         ADR-0021); currency CHAR(3); conversion markers
                         set once
sales_quote_lines        tenant-scoped; composite FK to its quote;
                         exact unit_price NUMERIC(20,6) + line CHECKs
sales_orders             tenant-scoped; open/confirmed/delivered/cancelled
                         lifecycle; document numbers from the Foundation
                         NumberSeries (composite FK to companies + tenancy
                         CHECK); conversion provenance (quote_id) and the
                         copied customer anchor (customer_party_id) are
                         BOTH composite-FK'd — the quote cannot be
                         double-converted even under a conversion race
sales_order_lines        tenant-scoped; composite FK to its order;
                         exact unit_price NUMERIC(20,6) + line CHECKs
=======================  ==================================================

Cross-tenant references are structurally impossible: every child reference
is a COMPOSITE foreign key (parent_id, tenant_id) → parent (id, tenant_id),
exactly the ADR-0020 convention migration 0006/0007 established. RLS
(migration 0008) is the access boundary; these composite FKs are the
integrity boundary — the two layers are independent.

The approval hook (§30 "approval hooks") deliberately stores NO Sales-side
state: a large order's confirmation calls the Phase 1 approvals primitive
(``corebase_core.approvals``), which owns its own table, SoD, policy check,
and audit. Sales only reads the decision through the primitive's API.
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
from sqlalchemy.orm import Mapped, mapped_column

from corebase_core import Base

#: All Phase 4 temporal columns use timestamptz (ARCHITECTURE §19.1).
TZDateTime = DateTime(timezone=True)

#: The canonical monetary column contract (ARCHITECTURE §19.1, INV-09) —
#: NUMERIC(20,6) with an ISO 4217 CHAR(3) code. Shared by every Sales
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


class SalesPriceBook(Base):
    """An ACTIVE per-(party, product) price row — ERP sales data, not billing.

    ``product_code`` is open tenant vocabulary (§12): any short code the
    tenant uses; a product catalog is Foundation/Inventory territory, not
    Sales schema. Deactivation (``deactivated_at``) replaces deletion so
    historical quote/line pricing stays reconstructible (reference-data
    lifecycle convention).
    """

    __tablename__ = "sales_price_books"
    __table_args__ = (
        CheckConstraint(
            "unit_price > 0",
            name="ck_sales_price_books_price_positive",
        ),
        CheckConstraint(
            "deactivated_at IS NULL OR deactivated_at >= created_at",
            name="ck_sales_price_books_deactivate_after_create",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_sales_price_books_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_sales_price_books_party",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Exact unit price (INV-09): NUMERIC(20,6) + ISO currency — never float.
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class SalesQuote(Base):
    """A priced offer to one customer party; convertible one-way to an order.

    Customer identity stays Foundation-owned (ADR-0021): the quote anchors
    a Party. The optional sell-to contact is likewise a person Party —
    sibling-module schemas (e.g. CRM contacts) are deliberately NOT
    referenced: §7 routes module joins through Foundation primitives
    (identity + events), never through another module's tables.
    """

    __tablename__ = "sales_quotes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'converted')",
            name="ck_sales_quotes_status",
        ),
        CheckConstraint(
            "(status = 'open') = (converted_order_id IS NULL AND converted_at IS NULL)",
            name="ck_sales_quotes_status_conversion",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_sales_quotes_id_tenant"),
        ForeignKeyConstraint(
            ["party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_sales_quotes_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["contact_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_sales_quotes_contact_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_sales_quotes_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["converted_order_id", "tenant_id"],
            ["sales_orders.id", "sales_orders.tenant_id"],
            name="fk_sales_quotes_converted_order",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Optional sell-to contact person (a person Party — Foundation identity).
    contact_party_id: Mapped[UUID | None] = mapped_column(Uuid())
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    converted_order_id: Mapped[UUID | None] = mapped_column(Uuid())
    converted_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class SalesQuoteLine(Base):
    """One priced line of a quote (exact decimal unit price + UoM code)."""

    __tablename__ = "sales_quote_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_sales_quote_lines_quantity_positive",
        ),
        CheckConstraint(
            "unit_price > 0",
            name="ck_sales_quote_lines_price_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_sales_quote_lines_id_tenant"),
        UniqueConstraint("quote_id", "position", name="uq_sales_quote_lines_position"),
        CheckConstraint("position > 0", name="ck_sales_quote_lines_position_positive"),
        ForeignKeyConstraint(
            ["quote_id", "tenant_id"],
            ["sales_quotes.id", "sales_quotes.tenant_id"],
            name="fk_sales_quote_lines_quote",
            ondelete="RESTRICT",
        ),
        Index("ix_sales_quote_lines_quote", "quote_id"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    quote_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    #: Open-vocabulary UoM code resolved through the Foundation registry.
    unit_of_measure: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    created_at: Mapped[datetime] = _created()


class SalesOrder(Base):
    """A confirmed customer order; delivery handoff is a contract event.

    ``order_number`` comes from the Foundation NumberSeries at confirmation
    (per company, doc type ``SO``) — display identity only; UUID identity
    stays authoritative (ADR-0021 §2). ``company_id`` scopes the series and
    records the acting fiscal company (§13.2 direction). Confirmation of a
    large order goes through the Phase 1 approvals primitive first.
    """

    __tablename__ = "sales_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'confirmed', 'delivered', 'cancelled')",
            name="ck_sales_orders_status",
        ),
        CheckConstraint(
            "(status IN ('open', 'cancelled')) = (confirmed_at IS NULL)",
            name="ck_sales_orders_status_confirmed_at",
        ),
        CheckConstraint(
            "company_id IS NOT NULL",
            name="ck_sales_orders_company_present",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_sales_orders_id_tenant"),
        CheckConstraint(
            "draft_version > 0 AND ((draft_version = 1) = (draft_token IS NULL))",
            name="ck_sales_orders_draft_version",
        ),
        ForeignKeyConstraint(
            ["customer_party_id", "tenant_id"],
            ["parties.id", "parties.tenant_id"],
            name="fk_sales_orders_customer_party",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["quote_id", "tenant_id"],
            ["sales_quotes.id", "sales_quotes.tenant_id"],
            name="fk_sales_orders_quote",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_sales_orders_company",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_user_id", "tenant_id"],
            ["users.id", "users.tenant_id"],
            name="fk_sales_orders_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_sales_orders_number", "tenant_id", "order_number"),
    )

    id: Mapped[UUID] = _pk()
    tenant_id: Mapped[UUID] = _tenant()
    customer_party_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    #: Provenance when the order came from a quote (composite FK + status
    #: pairing CHECK keeps conversion one-way and audit-complete).
    quote_id: Mapped[UUID | None] = mapped_column(Uuid())
    company_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    owner_user_id: Mapped[UUID | None] = mapped_column(Uuid())
    #: Foundation NumberSeries rendering (display identity; nullable until
    #: confirmation — the series commits atomically with the confirm act).
    order_number: Mapped[str | None] = mapped_column(String(80))
    draft_version: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="1")
    draft_token: Mapped[UUID | None] = mapped_column(Uuid())
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    #: Delivery-handoff marker (§30 "delivery handoff (contract) to
    #: inventory"): set by the handoff act; stock effects are Phase 5.
    delivered_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    created_at: Mapped[datetime] = _created()


class SalesOrderLine(Base):
    """One priced line of an order (copied from the quote at conversion)."""

    __tablename__ = "sales_order_lines"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_sales_order_lines_quantity_positive",
        ),
        CheckConstraint(
            "unit_price > 0",
            name="ck_sales_order_lines_price_positive",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_sales_order_lines_id_tenant"),
        UniqueConstraint("order_id", "position", name="uq_sales_order_lines_position"),
        CheckConstraint("position > 0", name="ck_sales_order_lines_position_positive"),
        ForeignKeyConstraint(
            ["order_id", "tenant_id"],
            ["sales_orders.id", "sales_orders.tenant_id"],
            name="fk_sales_order_lines_order",
            ondelete="RESTRICT",
        ),
        Index("ix_sales_order_lines_order", "order_id"),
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
    "SalesOrder",
    "SalesOrderLine",
    "SalesPriceBook",
    "SalesQuote",
    "SalesQuoteLine",
]
