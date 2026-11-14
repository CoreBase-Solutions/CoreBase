"""Manifest validation pipeline — §8.4 stages as contracts.

Ports packages/manifest/src/validate.ts with its baseline repairs applied:
- permission keys namespaced by the module's own name (§13.2);
- self-dependency and self-conflict rejection;
- dependencies-first topological order (§8.4 "run migrations in dependency order");
- tier-direction checking (ADR-0007) and declared-conflict checking.
"""

from collections import deque
from collections.abc import Iterable

from pydantic import ValidationError

from .schema import ManifestV2
from .tiers import is_tier_dependency_allowed

ISSUE_SCHEMAS = (
    "SCHEMA_INVALID",
    "PERMISSION_KEY_MISMATCH",
    "CYCLE",
    "TIER_VIOLATION",
    "SELF_DEPENDENCY",
    "CONFLICTS_WITH_SELF",
    "CONFLICT",
)


class ManifestIssue:
    """A validation finding, carrying a stable machine-readable code."""

    __slots__ = ("code", "message", "subject")

    def __init__(self, code: str, message: str, subject: str | None = None) -> None:
        self.code = code
        self.message = message
        self.subject = subject

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, ManifestIssue)
            and self.code == other.code
            and self.message == other.message
            and self.subject == other.subject
        )

    def __repr__(self) -> str:
        return f"ManifestIssue({self.code!r}, {self.message!r}, subject={self.subject!r})"


class ValidationResult:
    """Outcome of validating a single manifest (schema + intra-manifest rules)."""

    __slots__ = ("issues", "manifest")

    def __init__(self, manifest: ManifestV2 | None, issues: list[ManifestIssue]) -> None:
        self.manifest = manifest
        self.issues = issues

    @property
    def valid(self) -> bool:
        return self.manifest is not None and not self.issues


def validate_manifest(input_: object) -> ValidationResult:
    """Validate a single manifest's schema + intra-manifest rules."""
    try:
        manifest = ManifestV2.model_validate(input_)
    except ValidationError as exc:
        message = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or '<root>'}: {err['msg']}"
            for err in exc.errors()
        )
        return ValidationResult(None, [ManifestIssue("SCHEMA_INVALID", message)])

    issues: list[ManifestIssue] = []

    # Permission keys must be namespaced by the module's own name (§13.2).
    for perm in manifest.permissions:
        if not perm.key.startswith(f"{manifest.name}."):
            issues.append(
                ManifestIssue(
                    "PERMISSION_KEY_MISMATCH",
                    f'permission key "{perm.key}" must start with module name "{manifest.name}."',
                    perm.key,
                )
            )

    if manifest.name in manifest.requires:
        issues.append(
            ManifestIssue(
                "SELF_DEPENDENCY",
                f'module "{manifest.name}" depends on itself',
            )
        )
    for conflict in manifest.conflicts:
        if conflict.module == manifest.name:
            issues.append(
                ManifestIssue(
                    "CONFLICTS_WITH_SELF",
                    f'module "{manifest.name}" declares a conflict with itself',
                )
            )

    return ValidationResult(None, issues) if issues else ValidationResult(manifest, [])


def dependency_edges(manifests: list[ManifestV2]) -> list[tuple[str, str, str]]:
    """Extract (from, to, version_range) edges from a set of manifests."""
    return [(m.name, to, range_) for m in manifests for to, range_ in m.requires.items()]


def detect_cycles(
    edges: list[tuple[str, str, str]],
) -> list[list[str]]:
    """Detect dependency cycles. Cycles are rejected at install per ADR-0004."""
    nodes: set[str] = set()
    for from_, to, _ in edges:
        nodes.add(from_)
        nodes.add(to)

    adj: dict[str, list[str]] = {n: [] for n in nodes}
    for from_, to, _ in edges:
        adj[from_].append(to)

    # Iterative DFS with stack-based cycle capture (white/gray/black sets).
    white, gray, black = 0, 1, 2
    color = {n: white for n in nodes}
    cycles: list[list[str]] = []
    stack: list[str] = []
    on_stack: set[str] = set()

    def dfs(start: str) -> None:
        call = [(start, iter(adj[start]))]
        color[start] = gray
        stack.append(start)
        on_stack.add(start)
        while call:
            node, it = call[-1]
            advanced = False
            for nxt in it:
                if color[nxt] == white:
                    color[nxt] = gray
                    stack.append(nxt)
                    on_stack.add(nxt)
                    call.append((nxt, iter(adj[nxt])))
                    advanced = True
                    break
                if color[nxt] == gray:
                    idx = stack.index(nxt)
                    cycles.append(list(stack[idx:]))
            if not advanced:
                color[node] = black
                stack.pop()
                on_stack.discard(node)
                call.pop()

    for n in sorted(nodes):
        if color[n] == white:
            dfs(n)
    return cycles


def topological_order(manifests: list[ManifestV2]) -> list[ManifestV2]:
    """Dependencies-first topological order (§8.4 migration order); raises on cycle.

    Edge from→to means ``from`` depends on ``to``; a module is emitted only after
    everything it depends on has been emitted.
    """
    by_name = {m.name: m for m in manifests}
    names = set(by_name)
    edges = [(f, t, r) for f, t, r in dependency_edges(manifests) if f in names and t in names]
    if cycles := detect_cycles(edges):
        raise ValueError(f"dependency cycle detected: {' -> '.join(cycles[0])}")

    pending_prereqs: dict[str, int] = {m.name: 0 for m in manifests}
    dependents_of: dict[str, list[str]] = {m.name: [] for m in manifests}
    for from_, to, _ in edges:
        pending_prereqs[from_] += 1
        dependents_of[to].append(from_)

    queue = deque(m.name for m in manifests if pending_prereqs[m.name] == 0)
    order: list[str] = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for dependent in dependents_of[n]:
            pending_prereqs[dependent] -= 1
            if pending_prereqs[dependent] == 0:
                queue.append(dependent)
    return [by_name[n] for n in order]


def check_tier_compatibility(
    manifests: list[ManifestV2],
    dependency_tiers: dict[str, str],
) -> list[ManifestIssue]:
    """Check tier direction (ADR-0007): a manifest may only depend on lower tiers.

    ``dependency_tiers`` maps module name → tier; unknown dependencies are
    resolved elsewhere (install-time resolution, Phase 1).
    """
    issues: list[ManifestIssue] = []
    for m in manifests:
        for dep in m.requires:
            dep_tier = dependency_tiers.get(dep)
            if dep_tier is None:
                continue
            if not is_tier_dependency_allowed(m.tier, dep_tier):
                issues.append(
                    ManifestIssue(
                        "TIER_VIOLATION",
                        f'{m.tier} "{m.name}" may not depend on {dep_tier} "{dep}"',
                        dep,
                    )
                )
    return issues


def check_conflicts(
    manifests: list[ManifestV2],
    installed_module_names: Iterable[str],
) -> list[ManifestIssue]:
    """Check declared conflicts against an installed set of module names."""
    installed = set(installed_module_names)
    issues: list[ManifestIssue] = []
    for m in manifests:
        for c in m.conflicts:
            if c.module in installed:
                issues.append(
                    ManifestIssue(
                        "CONFLICT",
                        f'"{m.name}" conflicts with installed module "{c.module}": {c.reason}',
                        c.module,
                    )
                )
    return issues


__all__ = [
    "ISSUE_SCHEMAS",
    "ManifestIssue",
    "ValidationResult",
    "check_conflicts",
    "check_tier_compatibility",
    "dependency_edges",
    "detect_cycles",
    "topological_order",
    "validate_manifest",
]
