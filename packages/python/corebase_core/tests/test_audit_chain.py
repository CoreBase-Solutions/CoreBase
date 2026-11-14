"""Audit chain primitives — canonical serialization and tamper evidence (§54)."""

import hashlib
import itertools
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from corebase_core.audit import (
    GENESIS,
    canonical_json,
    canonical_timestamp,
    chain_digest,
    next_chain_timestamp,
    tenant_chain_lock_key,
)


class TestCanonicalJson:
    def test_sorted_keys_and_compact(self):
        assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'

    def test_identical_inputs_identical_output(self):
        one = canonical_json({"x": [1, 2], "y": {"k": "v"}})
        two = canonical_json({"y": {"k": "v"}, "x": [1, 2]})
        assert one == two

    def test_nested_ordering_is_deterministic(self):
        assert canonical_json({"z": {"b": 1, "a": 2}}) == '{"z":{"a":2,"b":1}}'


class TestCanonicalTimestamp:
    def test_utc_naive_rendering_with_z(self):
        dt = datetime(2026, 9, 19, 12, 30, 45, 123000)
        assert canonical_timestamp(dt) == "2026-09-19T12:30:45.123Z"

    def test_tz_aware_is_normalized_to_utc(self):
        from datetime import timedelta, timezone

        aware = datetime(2026, 9, 19, 14, 30, 0, tzinfo=timezone(timedelta(hours=2)))
        assert canonical_timestamp(aware) == "2026-09-19T12:30:00.000Z"


class TestChainDigest:
    def test_genesis_is_sha256_of_empty(self):
        assert hashlib.sha256(b"").hexdigest() == GENESIS

    def test_digest_depends_on_prev_hash(self):
        entry = {"action": "x", "id": "1"}
        a = chain_digest("aaaa", entry)
        b = chain_digest("bbbb", entry)
        assert a != b

    def test_digest_depends_on_entry_content(self):
        a = chain_digest("aaaa", {"action": "x"})
        b = chain_digest("aaaa", {"action": "y"})
        assert a != b

    def test_digest_is_deterministic(self):
        entry = {"action": "x", "n": 1}
        assert chain_digest("p", entry) == chain_digest("p", entry)

    def test_chain_is_tamper_evident(self):
        """Re-deriving the chain with one modified entry breaks the link."""
        e1 = {"id": "1", "action": "login"}
        e2 = {"id": "2", "action": "logout"}
        h1 = chain_digest(GENESIS, e1)
        h2 = chain_digest(h1, e2)
        # Tamper with e1 after the fact: recomputed h2' != stored h2.
        tampered_e1 = {"id": "1", "action": "login*TAMPERED*"}
        h1_bad = chain_digest(GENESIS, tampered_e1)
        assert chain_digest(h1_bad, e2) != h2


class TestNextChainTimestamp:
    """F-02 canonical ordering: chained entries are strictly monotonic per
    tenant, so verify order ((occurred_at, id)) equals construction order."""

    def test_no_previous_uses_wall_clock(self):
        now = datetime(2026, 9, 20, 12, 0, 0, 123000, tzinfo=UTC)
        assert next_chain_timestamp(now, None) == "2026-09-20T12:00:00.123Z"

    def test_same_millisecond_advances_by_one_millisecond(self):
        """Two chained events stamped within the same millisecond must verify
        in construction order — the second is advanced to prev + 1ms."""
        now = datetime(2026, 9, 20, 12, 0, 0, 123000, tzinfo=UTC)
        prev = "2026-09-20T12:00:00.123Z"
        assert next_chain_timestamp(now, prev) == "2026-09-20T12:00:00.124Z"

    def test_backwards_clock_follows_previous_entry(self):
        """Clock skew/adjustment must never place a later-constructed entry
        earlier in canonical order than the entry it links to."""
        now = datetime(2026, 9, 20, 11, 59, 59, 999000, tzinfo=UTC)
        prev = "2026-09-20T12:00:00.500Z"
        assert next_chain_timestamp(now, prev) == "2026-09-20T12:00:00.501Z"

    def test_advanced_clock_is_untouched(self):
        prev = "2026-09-20T12:00:00.100Z"
        now = datetime(2026, 9, 20, 12, 0, 5, 0, tzinfo=UTC)
        assert next_chain_timestamp(now, prev) == "2026-09-20T12:00:05.000Z"

    def test_strictly_increasing_over_a_sequence(self):
        """A rapid burst of chained events (bootstrap-style: several sensitive
        events in one transaction) yields strictly increasing timestamps."""
        stamps: list[str] = []
        base = datetime(2026, 9, 20, 9, 30, 0, 0, tzinfo=UTC)
        for i in range(25):
            now = base + timedelta(microseconds=i * 200)  # 0.2ms apart, ms-precision ties
            stamps.append(next_chain_timestamp(now, stamps[-1] if stamps else None))
        parsed = [datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ") for s in stamps]
        assert all(a < b for a, b in itertools.pairwise(parsed)), stamps

    def test_unparseable_previous_falls_back_to_wall_clock(self):
        now = datetime(2026, 9, 20, 12, 0, 0, 123000, tzinfo=UTC)
        assert next_chain_timestamp(now, "not-a-timestamp") == "2026-09-20T12:00:00.123Z"


class TestTenantChainLockKey:
    def test_key_is_deterministic(self):
        tenant = uuid4()
        assert tenant_chain_lock_key(tenant) == tenant_chain_lock_key(tenant)

    def test_key_fits_postgres_bigint_range(self):
        key = tenant_chain_lock_key(uuid4())
        assert 0 <= key < (1 << 63)

    def test_distinct_tenants_get_distinct_keys(self):
        """Different tenants must not serialize against each other."""
        assert tenant_chain_lock_key(uuid4()) != tenant_chain_lock_key(uuid4())
