"""H-06s — HARNESS RUN-ENTRY-POINT OWNERSHIP (threaded-misuse hardening).

``pg_test_harness.run()`` owns and disposes the process-global engine
registry. Called from a worker thread while sibling threads are mid-flight,
that disposal parks the sibling in the event loop's selector wait forever —
no HTTP status, no exception, a 120s join, then CI job cancellation (the CI #7
signature). The ownership invariant is therefore machine-enforced:

- sequential (main-thread) ``run()`` behavior is unchanged (proven here by
  executing a real coroutine end-to-end on the REAL PostgreSQL cluster);
- worker-thread ``run()`` raises ``ThreadedRunError`` eagerly — before any
  engine creation, disposal, or loop execution — so misuse fails fast and
  deterministically instead of hanging (no timing dependence, no fallback);
- ``run_isolated()`` remains the threaded-concurrency entry point and stays
  correct with worker-owned engines (proven concurrently here).

No mocks, no sleeps, no retries: the guard is structural, not timing-based.
"""

from __future__ import annotations

import threading

import pytest

from pg_test_harness import PG_BIN

pytestmark = pytest.mark.skipif(
    PG_BIN is None,
    reason="postgresql-binaries wheel not installed — real-PostgreSQL gate cannot run",
)


def test_sequential_run_still_executes_real_coroutine(api_env) -> None:
    """A: Sequential main-thread run() behavior is unchanged — a real coroutine
    runs to completion and its value is returned (real cluster DSN via api_env)."""
    import os
    from collections.abc import Coroutine
    from typing import Any

    from sqlalchemy import text

    from pg_test_harness import run

    def _probe() -> Coroutine[Any, Any, int]:
        from corebase_core.db import maintenance_session
        from corebase_core.settings import Settings

        async def _inner() -> int:
            settings = Settings(
                database_url=os.environ["COREBASE_DATABASE_URL"],
                database_migrator_url=os.environ["COREBASE_DATABASE_MIGRATOR_URL"],
                env="test",
            )
            async with maintenance_session(settings) as session:
                value = (await session.execute(text("SELECT 1"))).scalar()
                assert value is not None
                return int(value)

        return _inner()

    assert run(_probe()) == 1


def test_worker_thread_run_fails_fast_with_actionable_error() -> None:
    """B+C: Unsafe worker-thread run() cannot silently hang — it fails FAST
    (no loop starts, no engine disposal occurs) with the actionable
    ThreadedRunError pointing at run_isolated(). Deterministic: the guard is
    checked before any plumbing, so there is no timing dependence."""
    from pg_test_harness import ThreadedRunError, run

    outcome: list[str] = []

    def _misuse() -> None:
        async def _coro() -> int:
            return 1

        coro = _coro()
        try:
            run(coro)
        except ThreadedRunError as exc:
            coro.close()  # never started — close to silence the never-awaited warning
            outcome.append(str(exc))
        except Exception as exc:  # pragma: no cover — must not happen
            coro.close()
            outcome.append(f"WRONG-EXC {exc!r}")
        else:
            outcome.append("NO-ERROR")

    t = threading.Thread(target=_misuse, name="guard-misuse")
    t.start()
    t.join(10)
    assert not t.is_alive(), "guard did not fail fast — worker hung"
    assert len(outcome) == 1, outcome
    message = outcome[0]
    assert outcome != ["NO-ERROR"], "worker-thread run() did not raise"
    assert not message.startswith("WRONG-EXC"), message
    assert "run() was called from a worker thread" in message
    assert "process-global engine registry" in message
    assert "run_isolated()" in message


def test_run_isolated_remains_valid_for_threaded_workers(api_env) -> None:
    """D: The sanctioned threaded-concurrency entry point still works: two
    workers, each with a worker-owned engine, run concurrently through
    run_isolated() against real PostgreSQL and both terminate in bounded time."""
    import os
    import uuid

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from pg_test_harness import run_isolated

    dsn = os.environ["COREBASE_DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://")
    results: list[int] = []
    errors: list[str] = []
    barrier = threading.Barrier(2)

    def _worker(worker: int) -> None:
        async def _attempt() -> int:
            engine = create_async_engine(dsn, pool_pre_ping=True, future=True)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            try:
                async with factory() as session:
                    probe = f"guard-{uuid.uuid4().hex[:8]}"
                    rows = (
                        await session.execute(
                            text("SELECT count(*) FROM users WHERE email = :e"), {"e": probe}
                        )
                    ).scalar()
                    assert rows is not None
                    return int(rows)
            finally:
                await engine.dispose()

        try:
            barrier.wait(timeout=30)
            results.append(run_isolated(_attempt()))
        except Exception as exc:  # pragma: no cover — surfaced via assertion
            errors.append(repr(exc))

    t1 = threading.Thread(target=_worker, args=(1,))
    t2 = threading.Thread(target=_worker, args=(2,))
    t1.start()
    t2.start()
    t1.join(60)
    t2.join(60)
    alive = [t.name for t in (t1, t2) if t.is_alive()]
    assert not alive, f"workers still alive: {alive}"
    assert not errors, errors
    assert results == [0, 0], results


def test_threaded_run_guard_is_load_bearing() -> None:
    """F: The guard is load-bearing — the enforcement predicate itself is the
    thing under test. If the check is removed (or made permissive), the
    worker-thread misuse above would execute the global-disposal path again:
    this assertion pins the predicate so any weakening of the guard fails
    this test instead of silently re-enabling the CI #7 hang pattern."""
    import inspect

    from pg_test_harness import run

    source = inspect.getsource(run)
    assert "threading.current_thread() is not threading.main_thread()" in source
    assert "run_isolated()" in source
