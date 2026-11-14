"""CRM deal service — §30 Phase 3 (pipeline stages + expected value).

``expected_value`` is exact ``Decimal`` mapped to ``NUMERIC(20,6)`` with an
ISO currency (INV-09 discipline: floats/bools rejected at this boundary,
scale AND integer magnitude must fit the column exactly, and the
value/currency pairing is NULL-IFF-NULL — ``resolve_expected_value`` is the
one canonical invariant, applied identically by the service and the API
schema). It is forecast DISPLAY data owned by CRM — pricing/discounting is
Sales' Phase 3 concern and does not exist here (no price lists, no billing,
no checkout).

Close semantics are one-way and CHECK-enforced: open → won | lost, with
``crm.deal.won``/``crm.deal.lost`` events through the ONE outbox. Stage
moves are only legal while a deal is open.
"""

from decimal import Decimal, InvalidOperation, localcontext
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_core import AuditService, PolicyService

from .events import emit_crm_event

DEAL_READ = "corebase.crm.deal.read"
DEAL_MANAGE = "corebase.crm.deal.manage"

_MAX_TEXT = 300
_VALUE_SCALE = 6
_CURRENCY_LENGTH = 3
#: The persistence column is authoritative for capacity: NUMERIC(20, 6)
#: (models.py / migration 0007) — precision 20, scale 6 → at most 14 integer
#: digits. A value whose integer magnitude cannot fit the column MUST be
#: rejected here, before PostgreSQL raises NumericValueOutOfRange.
_VALUE_PRECISION = 20
_VALUE_INTEGER_DIGITS = _VALUE_PRECISION - _VALUE_SCALE


class CrmDealError(ValueError):
    """A deal request violates the CRM deal contract."""


class CrmDealNotFoundError(CrmDealError):
    """Referenced deal is invisible in this tenant (no cross-tenant oracle)."""


class CrmDealStateError(CrmDealError):
    """The deal is not in the state the request requires (409 semantics)."""


def _require(policy: PolicyService, permission: str) -> None:
    policy.require(permission)


def _check_text(value: str, *, field: str, max_length: int = _MAX_TEXT) -> str:
    if not value or not value.strip():
        raise CrmDealError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise CrmDealError(f"{field} exceeds {max_length} characters")
    return value


def _check_expected_value(
    value: Decimal | float | bool | None, currency: str | None
) -> tuple[Decimal, str] | None:
    """Exact-value boundary: Decimal-only, positive, ≤6 fractional digits,
    ≤14 integer digits (NUMERIC(20,6) capacity), ISO-3 currency required
    alongside. Floats/bools are rejected outright — a float has already lost
    exactness (INV-09). No silent rounding, ever. Magnitude is rejected
    BEFORE any context-sensitive operation (M-NEW ordering)."""
    if value is None and currency is None:
        return None
    if (value is None) != (currency is None):
        raise CrmDealError("expected_value and currency must be provided together")
    if isinstance(value, bool | float) or not isinstance(value, Decimal):
        raise CrmDealError("expected_value must be an exact Decimal (no floats)")
    if not value.is_finite() or value <= 0:
        raise CrmDealError("expected_value must be a finite positive decimal")
    if currency is None or len(currency) != _CURRENCY_LENGTH or not currency.isalpha():
        raise CrmDealError("currency must be an ISO 4217 alpha-3 code")
    # Integer magnitude must fit the column exactly (M-1) — checked BEFORE any
    # quantize() (M-NEW): quantize() can itself raise a raw
    # decimal.InvalidOperation (an ArithmeticError, not a ValueError) for a
    # value whose quantized form exceeds the Decimal context precision
    # ("1e22", "1e300"), which escaped the parse guard and surfaced as an
    # unhandled 500. ``adjusted()`` is the exponent of the most significant
    # digit — 13 for the largest valid value (14 integer digits), 14 for the
    # first overflowing magnitude — and is pure inspection of the Decimal's
    # own digits, so this gate is context-independent and safe for any finite
    # input (sub-unit values have a negative adjusted() and never trip it).
    if value.adjusted() >= _VALUE_INTEGER_DIGITS:
        raise CrmDealError(
            f"expected_value exceeds the {_VALUE_INTEGER_DIGITS}-digit integer"
            f" magnitude of NUMERIC({_VALUE_PRECISION}, {_VALUE_SCALE})"
        )
    # Past the magnitude gate the value is < 10^14, so the quantized result
    # has at most (14 + 1 carry) integer + 6 fractional = 21 digits. A local
    # context pins precision above that ceiling so quantize() cannot raise
    # InvalidOperation regardless of the host's process-wide context (the
    # persistence contract is the column, not the ambient Decimal context).
    # The scope is exactly this quantize; rounding mode and traps are
    # inherited unchanged, and exactness is still enforced by the equality
    # check below — the wider precision cannot mask a scale violation.
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, _VALUE_PRECISION + _VALUE_SCALE)
        quantized = value.quantize(Decimal(1).scaleb(-_VALUE_SCALE))
    if quantized != value:
        raise CrmDealError(f"expected_value exceeds the {_VALUE_SCALE}-digit money scale")
    return quantized, currency.upper()


def resolve_expected_value(raw: str | None, currency: str | None) -> tuple[Decimal, str] | None:
    """THE canonical value/currency invariant (single source of truth).

    ``expected_value IS NULL IFF currency IS NULL``: neither provided is
    valid; both provided must be individually valid; either one alone is
    REJECTED — never silently dropped, never normalized to null (M-2).
    Magnitude/scale/type rules are those of ``_check_expected_value`` (M-1).

    Pure domain function: safe to call from the service AND from API schema
    validators (raised errors surface as 422 validation failures there and
    as :class:`CrmDealError` in direct service use).
    """
    if raw is None and currency is None:
        return None
    if raw is None:
        raise CrmDealError("expected_value and currency must be provided together")
    if raw is not None and currency is None:
        raise CrmDealError("expected_value and currency must be provided together")
    return _check_expected_value(_parse_expected_value(raw), currency)


def _parse_expected_value(raw: object) -> Decimal:
    """Parse a decimal-string amount from the API edge (exact; no float path).

    Annotated ``object`` deliberately: this is a runtime-validated hostile-
    input boundary (M-NEW defense in depth), so the type contract is enforced
    HERE, with the same predicate as ``_check_expected_value`` —
    ``Decimal(bool|float)`` would otherwise silently accept non-exact input
    the canonical invariant must reject. The trailing raise after the guard
    keeps the parser total for any input instead of leaking a constructor
    exception."""
    if not isinstance(raw, str):
        raise CrmDealError("expected_value must be a decimal string")
    try:
        parsed = Decimal(raw)
    except (InvalidOperation, AttributeError, ValueError) as exc:
        raise CrmDealError("expected_value must be a decimal string") from exc
    if not parsed.is_finite():
        raise CrmDealError("expected_value must be a finite decimal string")
    return parsed


def _row_to_dict(r: Any) -> dict[str, Any]:
    return {
        "id": str(r[0]),
        "title": str(r[1]),
        "party_id": str(r[2]),
        "lead_id": str(r[3]) if r[3] is not None else None,
        "stage": str(r[4]),
        "status": str(r[5]),
        "expected_value": str(r[6]) if r[6] is not None else None,
        "currency": r[7],
        "owner_user_id": str(r[8]) if r[8] is not None else None,
        "closed_at": str(r[9]) if r[9] is not None else None,
        "created_at": str(r[10]),
    }


_DEAL_COLUMNS = (
    "SELECT id, title, party_id, lead_id, stage, status, expected_value,"
    " currency, owner_user_id, closed_at, created_at FROM crm_deals"
)


class CrmDealService:
    """Opportunity pipeline."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _require_active_party(self, party_id: UUID) -> None:
        active = (
            await self._session.execute(
                text("SELECT 1 FROM parties WHERE id = :pid AND deactivated_at IS NULL"),
                {"pid": str(party_id)},
            )
        ).first()
        if active is None:
            raise CrmDealError("referenced party not found in this tenant")

    async def create_deal(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        title: str,
        party_id: UUID,
        stage: str = "new",
        expected_value: str | None = None,
        currency: str | None = None,
        lead_id: UUID | None = None,
        owner_user_id: UUID | None = None,
    ) -> UUID:
        _require(policy, DEAL_MANAGE)
        title = _check_text(title, field="title")
        stage = _check_text(stage, field="stage", max_length=50)
        # Canonical pairing + magnitude invariant (M-1/M-2): always evaluated,
        # so currency-only can never be silently dropped and an unrepresentable
        # magnitude can never reach PostgreSQL.
        value_pair = resolve_expected_value(expected_value, currency)
        await self._require_active_party(party_id)
        if lead_id is not None:
            lead = (
                await self._session.execute(
                    text("SELECT 1 FROM crm_leads WHERE id = :lid"), {"lid": str(lead_id)}
                )
            ).first()
            if lead is None:
                raise CrmDealError("referenced lead not found in this tenant")
        deal_id = uuid4()
        amount, ccy = value_pair if value_pair else (None, None)
        await self._session.execute(
            text(
                "INSERT INTO crm_deals (id, tenant_id, title, party_id, lead_id, stage,"
                " status, expected_value, currency, owner_user_id)"
                " VALUES (:id, :tid, :title, :pid, :lid, :stage, 'open', :val, :ccy, :oid)"
            ),
            {
                "id": str(deal_id),
                "tid": str(tenant_id),
                "title": title,
                "pid": str(party_id),
                "lid": str(lead_id) if lead_id else None,
                "stage": stage,
                "val": amount,
                "ccy": ccy,
                "oid": str(owner_user_id) if owner_user_id else None,
            },
        )
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.deal_created",
            resource_type="crm_deal",
            resource_id=str(deal_id),
            context={"party_id": str(party_id), "stage": stage},
        )
        await emit_crm_event(
            self._session,
            name="crm.deal.created",
            tenant_id=tenant_id,
            actor=actor,
            payload={"deal_id": str(deal_id), "party_id": str(party_id), "stage": stage},
        )
        return deal_id

    async def get_deal(self, deal_id: UUID) -> dict[str, Any] | None:
        row = (
            await self._session.execute(
                text(f"{_DEAL_COLUMNS} WHERE id = :did"),
                {"did": str(deal_id)},
            )
        ).first()
        if row is None:
            return None
        return _row_to_dict(row)

    async def list_deals(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        party_id: UUID | None = None,
        q: str = "",
        status: str | None = None,
        stage: str | None = None,
        newest: bool = False,
    ) -> list[dict[str, Any]]:
        rows = (
            await self._session.execute(
                text(
                    f"{_DEAL_COLUMNS} WHERE (CAST(:party AS uuid) IS NULL"
                    " OR party_id = CAST(:party AS uuid))"
                    " AND strpos(lower(title), lower(:q)) > 0"
                    " AND (CAST(:status AS text) IS NULL OR status = :status)"
                    " AND (CAST(:stage AS text) IS NULL OR stage = :stage)"
                    + (
                        " ORDER BY created_at DESC, id DESC"
                        if newest
                        else " ORDER BY created_at ASC, id ASC"
                    )
                    + " LIMIT :limit OFFSET :offset"
                ),
                {
                    "limit": limit,
                    "offset": offset,
                    "party": str(party_id) if party_id else None,
                    "q": q,
                    "status": status,
                    "stage": stage,
                },
            )
        ).all()
        return [_row_to_dict(r) for r in rows]

    async def move_stage(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        deal_id: UUID,
        stage: str,
    ) -> None:
        """Move an OPEN deal to another pipeline stage (data-driven vocabulary)."""
        _require(policy, DEAL_MANAGE)
        stage = _check_text(stage, field="stage", max_length=50)
        result = await self._session.execute(
            text("UPDATE crm_deals SET stage = :stage WHERE id = :did AND status = 'open'"),
            {"stage": stage, "did": str(deal_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM crm_deals WHERE id = :did"),
                    {"did": str(deal_id)},
                )
            ).first()
            if existing is None:
                raise CrmDealNotFoundError("deal not found")
            raise CrmDealStateError(f"deal is {existing[0]}; stage moves apply to open deals")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action="corebase.crm.deal_stage_moved",
            resource_type="crm_deal",
            resource_id=str(deal_id),
            context={"stage": stage},
        )
        await emit_crm_event(
            self._session,
            name="crm.deal.stage.changed",
            tenant_id=tenant_id,
            actor=actor,
            payload={"deal_id": str(deal_id), "stage": stage},
        )

    async def close_deal(
        self,
        *,
        tenant_id: UUID,
        policy: PolicyService,
        audit: AuditService,
        actor: Any,
        actor_id: str,
        deal_id: UUID,
        outcome: str,
    ) -> None:
        """Close an open deal as ``won`` or ``lost`` (one-way, CHECK-backed)."""
        _require(policy, DEAL_MANAGE)
        if outcome not in ("won", "lost"):
            raise CrmDealError("outcome must be 'won' or 'lost'")
        result = await self._session.execute(
            text(
                "UPDATE crm_deals SET status = :outcome, closed_at = NOW()"
                " WHERE id = :did AND status = 'open'"
            ),
            {"outcome": outcome, "did": str(deal_id)},
        )
        if result.rowcount == 0:  # type: ignore[attr-defined]
            existing = (
                await self._session.execute(
                    text("SELECT status FROM crm_deals WHERE id = :did"),
                    {"did": str(deal_id)},
                )
            ).first()
            if existing is None:
                raise CrmDealNotFoundError("deal not found")
            raise CrmDealStateError(f"deal is already {existing[0]}")
        await audit.record(
            tenant_id=tenant_id,
            actor_type="user",
            actor_id=actor_id,
            action=f"corebase.crm.deal_{outcome}",
            resource_type="crm_deal",
            resource_id=str(deal_id),
        )
        await emit_crm_event(
            self._session,
            name=f"crm.deal.{outcome}",
            tenant_id=tenant_id,
            actor=actor,
            payload={"deal_id": str(deal_id)},
        )


__all__ = [
    "DEAL_MANAGE",
    "DEAL_READ",
    "CrmDealError",
    "CrmDealNotFoundError",
    "CrmDealService",
    "CrmDealStateError",
    "resolve_expected_value",
]
