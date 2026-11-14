"""Effective-dated rule resolution — §19.4 platform convention, INV-22.

Tax rules, price lists, exchange rates, fiscal calendars, approval policies
are effective-dated rows with version history — queries resolve "as of" the
document date. This is a platform convention, not a per-module decision.
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EffectiveInterval(BaseModel):
    """Half-open interval [valid_from, valid_to) — `valid_to` may be None (open)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _check_order(self) -> "EffectiveInterval":
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from")
        return self

    def contains(self, at: date) -> bool:
        if at < self.valid_from:
            return False
        return self.valid_to is None or at < self.valid_to


class EffectiveDatedRule(BaseModel):
    """A versioned, effective-dated rule row (fiscal/reference data)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    interval: EffectiveInterval
    payload: dict[str, Any]


class ResolutionContext(BaseModel):
    """'As of' resolution request — the document date drives resolution (INV-22)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at: date


class EffectiveDatingError(ValueError):
    """Raised when no rule version covers the requested date."""


def resolve_rule(
    rules: list[EffectiveDatedRule], rule_id: str, ctx: ResolutionContext
) -> EffectiveDatedRule:
    """Resolve the rule version effective at ctx.at.

    Deterministic and side-effect free. Overlapping versions of the same rule
    id are a data integrity error (fail closed — never guess).
    """
    candidates = [r for r in rules if r.rule_id == rule_id and r.interval.contains(ctx.at)]
    if not candidates:
        raise EffectiveDatingError(
            f"no version of rule '{rule_id}' is effective at {ctx.at.isoformat()}"
        )
    if len(candidates) > 1:
        raise EffectiveDatingError(
            f"overlapping versions of rule '{rule_id}' effective at {ctx.at.isoformat()}"
        )
    return candidates[0]


__all__ = [
    "EffectiveDatedRule",
    "EffectiveDatingError",
    "EffectiveInterval",
    "ResolutionContext",
    "resolve_rule",
]
