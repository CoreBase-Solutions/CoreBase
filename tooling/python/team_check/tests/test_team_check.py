"""Catch the schema collisions and history rewrites likely in parallel module work."""

import subprocess
from pathlib import Path

from team_check import MIGRATIONS, check_repository, validate_history


def migration(revision: str, parent: str | None) -> str:
    return f"revision: str = {revision!r}\ndown_revision = {parent!r}\n"


def test_parallel_module_migrations_must_be_serialized():
    sources = {
        "base.py": migration("base", None),
        "sales.py": migration("sales", "base"),
        "hr.py": migration("hr", "base"),
    }
    errors = validate_history(sources)
    assert any("Parallel revisions" in error for error in errors)
    sources["hr.py"] = migration("hr", "sales")
    assert validate_history(sources) == []


def test_invalid_and_disconnected_metadata_is_rejected_without_execution():
    cases = [
        {"a.py": "raise RuntimeError('must not execute')\nrevision = make_id()"},
        {"a.py": migration("same", None), "b.py": migration("same", "same")},
        {"a.py": migration("a", "missing")},
        {"a.py": migration("a", "b"), "b.py": migration("b", "a")},
        {"a.py": migration("a", None), "b.py": migration("b", None)},
        {"a.py": "revision = 'a'\ndown_revision = ('b', 'c')"},
        {},
    ]
    for sources in cases:
        assert validate_history(sources)


def test_published_history_is_immutable_but_new_forward_revisions_are_allowed(tmp_path: Path):
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.test")
    directory = tmp_path / MIGRATIONS
    directory.mkdir(parents=True)
    published = directory / "base.py"
    published.write_text(migration("base", None))
    git("add", ".")
    git("commit", "-m", "Published baseline")
    assert check_repository(tmp_path, "HEAD") == []
    (directory / "next.py").write_text(migration("next", "base"))
    assert check_repository(tmp_path, "HEAD") == []
    published.write_text(migration("base", None) + "# Changed published SQL\n")
    assert any("Published migration changed" in e for e in check_repository(tmp_path, "HEAD"))
    published.unlink()
    assert any("removed or renamed" in e for e in check_repository(tmp_path, "HEAD"))
