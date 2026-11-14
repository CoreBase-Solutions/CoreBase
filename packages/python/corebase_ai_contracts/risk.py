"""AI risk classes and autonomy policy — ADR-0011, ARCHITECTURE.md §15.2.

The class is declared per tool by the owning module and enforced mechanically
by the future AI runtime. CRITICAL tools are analyze/recommend only — the
contract below makes autonomous execution of CRITICAL tools unrepresentable.
"""

from dataclasses import dataclass
from typing import Final, Literal

AI_RISK_CLASSES: Final = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
AiRiskClass = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]

Execution = Literal["auto", "policy-bounded", "approval-required", "analysis-only"]


@dataclass(frozen=True)
class AiAutonomy:
    """Autonomy the runtime may apply per class (ADR-0011 table)."""

    risk_class: AiRiskClass
    execution: Execution


_AUTONOMY: Final[dict[str, AiAutonomy]] = {
    "LOW": AiAutonomy("LOW", "auto"),
    "MEDIUM": AiAutonomy("MEDIUM", "policy-bounded"),
    "HIGH": AiAutonomy("HIGH", "approval-required"),
    "CRITICAL": AiAutonomy("CRITICAL", "analysis-only"),
}


def autonomy_for(cls: AiRiskClass) -> AiAutonomy:
    """Return the autonomy the ADR-0011 table grants for this class."""
    return _AUTONOMY[cls]


def can_execute_autonomously(cls: AiRiskClass) -> bool:
    """May the runtime execute this class without human approval?

    CRITICAL is always False — this predicate plus validate_tool_registration
    are the enforcement seam (INV-12).
    """
    return cls in ("LOW", "MEDIUM")


def assert_legal_autonomy(cls: AiRiskClass, requested_execution: str) -> None:
    """Raise if a tool registration attempts an illegal autonomy claim."""
    legal = autonomy_for(cls)
    if legal.execution != requested_execution:
        raise ValueError(
            f'illegal autonomy for {cls}: requested "{requested_execution}", '
            f'class permits "{legal.execution}"'
        )


__all__ = [
    "AI_RISK_CLASSES",
    "AiAutonomy",
    "AiRiskClass",
    "assert_legal_autonomy",
    "autonomy_for",
    "can_execute_autonomously",
]
