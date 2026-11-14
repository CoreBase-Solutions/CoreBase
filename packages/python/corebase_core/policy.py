"""PolicyService — the application authorization choke point (§53, INV-21).

Deny-by-default: a permission is granted ONLY when the actor's explicitly
assigned roles carry it. There is no other authorization path anywhere in
the platform — controllers, modules, AI, automation, and future commercial
entitlement all consume PolicyService; none of them reimplements it.

UI visibility is NOT authorization (§53); entitlement is NOT authorization
(§31/§32); module installation is NOT authorization (§32).
"""

from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .contracts_shim import Actor

#: Wildcard tail permission ("corebase.users.*") — supported for role
#: authoring convenience. Matching is strictly **segment-aware**: a wildcard
#: tail grants exactly ONE namespace segment beyond its prefix, never more.
#: ``corebase.users.*`` grants ``corebase.users.read`` but NOT
#: ``corebase.users.any.thing.deep`` (least privilege — wildcard scope must
#: never exceed what an explicit grant would have authorized). The bare
#: global wildcard "*" grants everything and is reserved for platform
#: operator roles; it is documented here so the semantics are explicit.
WILDCARD = "*"
#: Tail-wildcard suffix — the ONLY wildcard position supported.
_WILDCARD_SUFFIX = "." + WILDCARD


class PolicyDecision(BaseModel):
    """Explicit, auditable authorization decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: bool
    permission: str
    #: Role ids that supplied the grant (empty when denied).
    granted_by: tuple[UUID, ...] = ()
    #: Human-readable reason (for audit rendering, not for logic).
    reason: str = "deny-by-default"


@dataclass
class PolicyService:
    """Answers exactly one question: *may this actor perform this action?*

    Constructed per-request with the actor's permission set resolved from
    ``user_roles``/``role_permissions`` (tenant-scoped by RLS). ``role_map``
    records which role supplied each permission so decisions are auditable
    down to the granting role (INV-21 evidence).
    """

    actor: Actor
    tenant_id: UUID
    #: Permissions resolved server-side from explicit role assignments.
    permissions: frozenset[str] = field(default_factory=frozenset)
    #: permission → role ids granting it (provenance for PolicyDecision).
    role_map: dict[str, frozenset[UUID]] = field(default_factory=dict)
    #: Optional lifecycle/consent scope supplied by a composed HTTP deployment.
    #: Empty scopes deny a module even for a global administrator wildcard.
    module_permissions: dict[str, frozenset[str]] = field(default_factory=dict)
    active_modules: frozenset[str] = field(default_factory=frozenset)

    @staticmethod
    def _matches(granted: str, required: str) -> bool:
        """Segment-aware match: ``a.b.*`` grants ``a.b.c`` but not ``a.b.c.d``.

        Wildcards are supported ONLY as the trailing segment. fnmatch was
        deliberately NOT used: its ``*`` crosses ``.`` boundaries, which would
        let ``corebase.users.*`` silently authorize deep namespaces such as
        ``corebase.users.any.thing.deep`` (least-privilege violation).
        """
        if granted == required:
            return True
        if granted == WILDCARD:  # explicit global wildcard: grant everything
            return True
        if not granted.endswith(_WILDCARD_SUFFIX):
            return False  # non-tail wildcards (a.*.c) are not supported
        prefix = granted[: -len(_WILDCARD_SUFFIX)]
        if not required.startswith(prefix + "."):
            return False  # different branch (also rejects required == prefix)
        tail = required[len(prefix) + 1 :]
        return "." not in tail  # exactly ONE segment beyond the prefix

    def check(self, permission: str) -> PolicyDecision:
        """Decide ``permission`` for the bound actor. Deny-by-default."""
        for module, consented in self.module_permissions.items():
            if permission.startswith(module + ".") and permission not in consented:
                return PolicyDecision(
                    allowed=False, permission=permission, reason="module inactive or not consented"
                )
        if permission in self.permissions:
            return PolicyDecision(
                allowed=True,
                permission=permission,
                granted_by=tuple(sorted(self.role_map.get(permission, frozenset()))),
                reason="explicit grant",
            )
        for granted in sorted(self.permissions):
            if WILDCARD in granted and self._matches(granted, permission):
                return PolicyDecision(
                    allowed=True,
                    permission=permission,
                    granted_by=tuple(sorted(self.role_map.get(granted, frozenset()))),
                    reason="wildcard grant",
                )
        return PolicyDecision(allowed=False, permission=permission)

    def require(self, permission: str) -> PolicyDecision:
        """Check or raise — services call this before any privileged action."""
        decision = self.check(permission)
        if not decision.allowed:
            raise PermissionError(f"policy: {permission} denied for {self.actor.type}")
        return decision


__all__ = ["PolicyDecision", "PolicyService"]
