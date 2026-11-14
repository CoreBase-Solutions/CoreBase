"""Development-only checks for the team's single, immutable migration history."""

import ast
import subprocess
from pathlib import Path

MIGRATIONS = Path("packages/python/corebase_core/migrations/versions")


def validate_history(sources: dict[str, str]) -> list[str]:
    """Parse metadata without executing migrations or importing the application."""
    errors: list[str] = []
    revisions: dict[str, tuple[str, str | None]] = {}
    for name, source in sorted(sources.items()):
        try:
            tree = ast.parse(source, filename=name)
            values: dict[str, object] = {}
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    targets, value = node.targets, node.value
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    targets, value = [node.target], node.value
                else:
                    continue
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        if target.id in values:
                            raise ValueError(f"duplicate {target.id} declaration")
                        values[target.id] = ast.literal_eval(value)
            revision, parent = values.get("revision"), values.get("down_revision")
            if not isinstance(revision, str) or not revision.strip():
                raise ValueError("revision must be a non-empty literal string")
            if "down_revision" not in values or not (parent is None or isinstance(parent, str)):
                raise ValueError("down_revision must be one literal string or None")
            if revision in revisions:
                raise ValueError(f"duplicate revision {revision}")
            revisions[revision] = (name, parent)
        except (SyntaxError, ValueError, TypeError) as exc:
            errors.append(f"{name}: {exc}")
    if not revisions:
        return [*errors, "No migration revisions found"]
    children: dict[str, list[str]] = {revision: [] for revision in revisions}
    roots = []
    for revision, (name, parent) in revisions.items():
        if parent is None:
            roots.append(revision)
        elif parent not in revisions:
            errors.append(f"{name}: unknown parent {parent}")
        else:
            children[parent].append(revision)
    if len(roots) != 1:
        errors.append(f"Expected one migration root, found {len(roots)}")
    heads = [revision for revision, next_revisions in children.items() if not next_revisions]
    if len(heads) != 1:
        errors.append(f"Expected one migration head, found {len(heads)}: {', '.join(heads)}")
    for parent, next_revisions in children.items():
        if len(next_revisions) > 1:
            errors.append(f"Parallel revisions after {parent}: {', '.join(next_revisions)}")
    reachable: set[str] = set()
    pending = list(roots)
    while pending:
        revision = pending.pop()
        if revision in reachable:
            continue
        reachable.add(revision)
        pending.extend(children[revision])
    if set(revisions) - reachable:
        errors.append("Migration history contains a cycle or disconnected revisions")
    return errors


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, encoding="utf-8"
    ).stdout


def check_repository(root: Path, base: str | None = None) -> list[str]:
    directory = root / MIGRATIONS
    sources = {
        path.name: path.read_text(encoding="utf-8")
        for path in directory.glob("*.py")
        if path.name != "__init__.py"
    }
    errors = validate_history(sources)
    if base is None:
        return errors
    # Resolve a ref once; pass only the resulting commit to subsequent Git commands.
    revision = git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").strip()
    published = git(root, "ls-tree", "-r", "--name-only", revision, "--", MIGRATIONS.as_posix())
    for name in published.splitlines():
        if not name.endswith(".py") or name.endswith("/__init__.py"):
            continue
        path = root / name
        if not path.is_file():
            errors.append(f"Published migration removed or renamed: {name}")
        elif path.read_text(encoding="utf-8") != git(root, "show", f"{revision}:{name}"):
            errors.append(f"Published migration changed: {name}; add a forward revision instead")
    return errors
