"""R-CF-01..R-CF-12 — the Phase 6 counterfactual matrix (executable).

For every protection landed by the Phase 6 remediation this driver:

1. records the target file's SHA-256 (the PRE state);
2. applies ONE byte-precise weakening mutation (the protection is
   disabled, inverted, or bypassed — never "approximately" weakened);
3. runs the protection's permanent catcher — it MUST go RED (a catcher
   that stays green under its own weakening is not a catcher);
4. restores the file byte-exact in a ``finally`` block and verifies the
   POST SHA-256 equals the PRE SHA-256 (the working tree provably
   returns to its pre-matrix state).

Run: ``.venv/Scripts/python.exe tooling/python/invariant_suite/counterfactual_matrix.py``
Exit code 0 ⇔ every counterfactual RED and every restoration verified.

Design note: mutations are byte-level (the ``old``/``new`` pairs below are
matched against raw file bytes), so restoration is provable by hash — no
line-ending, encoding, or formatting drift can sneak in. The driver never
touches migration files 0001-0009 (immutable); migration 0010 is
uncommitted/evolvable and is restored byte-exact like every other target.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PYTHON = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
if not PYTHON.exists():  # POSIX checkout
    PYTHON = REPO_ROOT / ".venv" / "bin" / "python"

_W = "tooling/python/pg_test_harness/tests"


@dataclass
class Counterfactual:
    id: str
    protection: str
    target: str  # repo-relative file path
    catcher: str  # pytest node id
    mutations: list[tuple[str, str]]  # (old, new) byte-precise pairs
    notes: str = ""
    restorations: list[str] = field(default_factory=list)  # filled at runtime


CF_MATRIX: list[Counterfactual] = [
    Counterfactual(
        id="R-CF-01",
        protection=(
            "Registration endpoint admission gate — the ONE canonical "
            "_check_endpoint primitive (schema boundary + service, defense in depth)"
        ),
        target="packages/python/corebase_core/webhooks.py",
        catcher=(
            f"{_W}/test_webhook_gates.py::TestGateWebhookSsrf::"
            "test_default_policy_refuses_every_qa_reproduction_form_at_registration"
        ),
        mutations=[
            (
                "    try:\n        return inspect_endpoint(url, settings=get_settings())",
                "    return url  # COUNTERFACTUAL R-CF-01: admission gate disabled\n"
                "    try:\n        return inspect_endpoint(url, settings=get_settings())",
            ),
        ],
        notes="Hostile forms admitted at registration (201 instead of 422/409).",
    ),
    Counterfactual(
        id="R-CF-02",
        protection=(
            "Delivery-time SSRF re-check — the dispatcher re-runs the FULL "
            "policy (parse + resolve) immediately before every HTTP side effect"
        ),
        target="packages/python/corebase_integration_runtime/dispatcher.py",
        catcher=(
            f"{_W}/test_webhook_gates.py::TestGateWebhookSsrf::"
            "test_private_resolving_hostname_cannot_cause_actual_delivery"
        ),
        mutations=[
            (
                '                    if not is_safe_delivery_endpoint(sub["endpoint_url"], '
                "settings=self._settings):",
                "                    if False:  # COUNTERFACTUAL R-CF-02: delivery gate disabled",
            ),
        ],
        notes=(
            "Without the gate the endpoint goes straight to httpx: the pinned "
            "loopback resolver forces transport errors and the retry ladder "
            "runs to exhaustion (6 log rows) instead of the ONE controlled "
            "refusal the catcher asserts."
        ),
    ),
    Counterfactual(
        id="R-CF-03",
        protection=(
            "DNS resolution fails closed — ALL resolved addresses evaluated, "
            "mixed/failed/empty resolution refuse the delivery"
        ),
        target="packages/python/corebase_integration_runtime/endpoint_delivery.py",
        catcher="packages/python/corebase_integration_runtime/tests/test_endpoint_delivery.py",
        mutations=[
            (
                "    try:\n        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)",
                "    return None  # COUNTERFACTUAL R-CF-03: resolution gate disabled\n"
                "    try:\n        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)",
            ),
        ],
        notes="Private-resolving and unresolvable hostnames would be delivered to.",
    ),
    Counterfactual(
        id="R-CF-04",
        protection="Redirects are never followed (explicit follow_redirects=False SSRF posture)",
        target="packages/python/corebase_integration_runtime/dispatcher.py",
        catcher=(
            f"{_W}/test_webhook_gates.py::TestGateWebhookSsrf::"
            "test_redirect_to_private_target_is_never_followed"
        ),
        mutations=[
            (
                "httpx.AsyncClient(timeout=5.0, follow_redirects=False)",
                "httpx.AsyncClient(timeout=5.0, follow_redirects=True)",
            ),
        ],
        notes="The 307's private Location target would receive the signed webhook.",
    ),
    Counterfactual(
        id="R-CF-05",
        protection=(
            "Receipt-reversal availability guard — cancelling a receipt "
            "REMOVES stock and is guarded exactly like a shipment (CF-05)"
        ),
        target="packages/python/corebase_inventory/stock.py",
        catcher=(
            f"{_W}/test_inventory_gates.py::TestGateInventoryStockFlow::"
            "test_receipt_cancellation_reversal_is_availability_guarded"
        ),
        mutations=[
            (
                "            balance = await self._balance(UUID(str(warehouse_id)), product_id)\n"
                "            if balance < quantity:\n"
                "                raise StockError(\n"
                '                    f"insufficient stock to cancel receipt for product"',
                "            balance = await self._balance(UUID(str(warehouse_id)), product_id)\n"
                "            if False and balance < quantity:  # COUNTERFACTUAL R-CF-05\n"
                "                raise StockError(\n"
                '                    f"insufficient stock to cancel receipt for product"',
            ),
        ],
        notes="Cancelling an emptied receipt would drive balances negative (204 not 409).",
    ),
    Counterfactual(
        id="R-CF-06",
        protection=(
            "Advisory-claim delivery dedup (QA-F-MED-2) — per-(tenant, "
            "subscription, event) transaction-scoped claim serializes the "
            "HTTP side effect before the delivered-check"
        ),
        target="packages/python/corebase_integration_runtime/dispatcher.py",
        catcher=(
            f"{_W}/test_webhook_gates.py::TestGateWebhookDeliveryConcurrency::"
            "test_two_workers_never_duplicate_the_same_delivery"
        ),
        mutations=[
            (
                '        digest = hashlib.sha256(f"{tenant_id}|{subscription_id}|'
                '{event_id}".encode()).digest()',
                "        return True  # COUNTERFACTUAL R-CF-06: claim disabled\n"
                '        digest = hashlib.sha256(f"{tenant_id}|{subscription_id}|'
                '{event_id}".encode()).digest()',
            ),
        ],
        notes=(
            "Both workers deliver the raced event; the partial-unique backstop "
            "turns the second commit into an IntegrityError (worker error)."
        ),
    ),
    Counterfactual(
        id="R-CF-07",
        protection=(
            "Exact-decimal quantity primitive — finite positive gate BEFORE "
            "any context-sensitive quantize (INV-09)"
        ),
        target="packages/python/corebase_inventory/quantities.py",
        catcher=(
            f"{_W}/test_inventory_gates.py::TestGateInventoryThresholds::"
            "test_document_quantity_numeric_surface_is_controlled"
        ),
        mutations=[
            (
                "    if not value.is_finite() or value <= 0:\n"
                '        raise QuantityError(f"{field} must be a finite positive decimal")',
                "    if not value.is_finite():  # COUNTERFACTUAL R-CF-07: positivity gate removed\n"
                '        raise QuantityError(f"{field} must be a finite positive decimal")',
            ),
        ],
        notes="Zero/negative/empty-scale quantities would be accepted (201 instead of 422).",
    ),
    Counterfactual(
        id="R-CF-08",
        protection=(
            "Delivered-success uniqueness DB backstop (INV-19) — partial "
            "UNIQUE index uq_integration_webhook_deliveries_success, migration-owned"
        ),
        target=(
            "packages/python/corebase_core/migrations/versions/"
            "20260929_0010_phase6_inventory_integration.py"
        ),
        catcher=(
            f"{_W}/test_migration_0010_proofs.py::TestGateMigration0010::"
            "test_delivered_uniqueness_backstop_is_structural"
        ),
        mutations=[
            (
                "    op.create_index(\n"
                '        "uq_integration_webhook_deliveries_success",\n'
                '        "integration_webhook_deliveries",\n'
                '        ["subscription_id", "event_id"],\n'
                "        unique=True,\n"
                "        postgresql_where=sa.text(\"outcome = 'delivered'\"),\n"
                "    )\n",
                "    # COUNTERFACTUAL R-CF-08: backstop index removed\n",
            ),
        ],
        notes=(
            "The proof provisions a FRESH database from the mutated chain: the "
            "second delivered row commits (and the index-presence probe fails) "
            "— the backstop's absence is caught at the DDL level."
        ),
    ),
    Counterfactual(
        id="R-CF-09",
        protection=(
            "Service-boundary exact-decimal guard (QA-F-LOW-1) — bool/float "
            "rejected BEFORE any str()/Decimal() conversion could launder them"
        ),
        target="packages/python/corebase_inventory/stock.py",
        catcher=(
            f"{_W}/test_inventory_gates.py::TestGateInventoryQuantityServiceBoundary::"
            "test_service_rejects_float_and_bool_quantities_before_conversion"
        ),
        mutations=[
            (
                "            if isinstance(raw, bool | float) or "
                "not isinstance(raw, str | Decimal):",
                "            if isinstance(raw, bool) or "
                "not isinstance(raw, str | Decimal | float):"
                "  # COUNTERFACTUAL R-CF-09: floats admitted",
            ),
            (
                "                raw if isinstance(raw, Decimal) else Decimal(raw),",
                "                raw if isinstance(raw, Decimal) else Decimal(str(raw)),"
                "  # COUNTERFACTUAL R-CF-09: laundered",
            ),
        ],
        notes=(
            "The original QA-F-LOW-1 bug shape: floats admitted and laundered "
            "through Decimal(str(raw)) — 0.1 as a C double enters the ledger. "
            "(Merely dropping the bool|float disjunct is NOT a weakening: the "
            "str|Decimal branch already rejects floats.)"
        ),
    ),
    Counterfactual(
        id="R-CF-10",
        protection=(
            "SSRF default-deny flag — webhook_allow_private_networks defaults "
            "to False; loopback HTTP is admitted only behind an explicit flag"
        ),
        target="packages/python/corebase_core/settings.py",
        catcher=(
            f"{_W}/test_webhook_gates.py::TestGateWebhookSsrf::"
            "test_default_policy_refuses_every_qa_reproduction_form_at_registration"
        ),
        mutations=[
            (
                "    webhook_allow_private_networks: bool = False",
                "    webhook_allow_private_networks: bool = True  # COUNTERFACTUAL R-CF-10",
            ),
        ],
        notes=(
            "With the DEFAULT flipped, the flag-off API posture disappears and "
            "the QA reproduction forms are admitted."
        ),
    ),
    Counterfactual(
        id="R-CF-11",
        protection=(
            "The ONE canonical address-class classifier — metadata/loopback/"
            "link-local/private/multicast/reserved refusal predicate"
        ),
        target="packages/python/corebase_core/endpoint_security.py",
        catcher="packages/python/corebase_core/tests/test_endpoint_security.py",
        mutations=[
            (
                '    if str(address) == "169.254.169.254":\n        return True',
                "    return False  # COUNTERFACTUAL R-CF-11: classifier disabled\n"
                '    if str(address) == "169.254.169.254":\n        return True',
            ),
        ],
        notes="Every forbidden class (metadata, loopback, private) would be admitted.",
    ),
    Counterfactual(
        id="R-CF-12",
        protection=(
            "Harness environment hygiene (QA-F-LOW-2b/§24) — api_env "
            "package-scoped MonkeyPatch restore + settings-cache clear"
        ),
        target="tooling/python/pg_test_harness/tests/conftest.py",
        catcher=(
            "tooling/python/invariant_suite/tests/test_env_hygiene.py::"
            "test_harness_conftest_uses_monkeypatch_and_clears_cache"
        ),
        mutations=[
            (
                "    get_settings.cache_clear()\n    try:\n        yield {",
                "    try:  # COUNTERFACTUAL R-CF-12\n        yield {",
            ),
            (
                "        get_settings.cache_clear()\n        monkeypatch.undo()",
                "        monkeypatch.undo()",
            ),
        ],
        notes=(
            "Removing BOTH cache-clears trips the structural catcher (the "
            "MonkeyPatch setenv pin alone must remain — the mutation keeps "
            "setenv, removes the cache-clear mechanism the restore contract "
            "rests on)."
        ),
    ),
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_catcher(catcher: str) -> tuple[bool, str]:
    """Run one catcher. Returns (went_red, tail_of_output)."""
    proc = subprocess.run(
        [
            str(PYTHON),
            "-m",
            "pytest",
            catcher,
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "--tb=line",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()
    return proc.returncode != 0, "\n".join(tail[-6:])


def main() -> int:
    if not PYTHON.exists():
        print(f"venv python not found: {PYTHON}")
        return 2
    results: list[tuple[str, str, str, str, str, str]] = []
    failures = 0
    for cf in CF_MATRIX:
        path = REPO_ROOT / cf.target
        pre_sha = _sha256(path)
        original = path.read_bytes()
        mutated = original
        for old, new in cf.mutations:
            old_b, new_b = old.encode("utf-8"), new.encode("utf-8")
            count = mutated.count(old_b)
            if count != 1:
                print(
                    f"[{cf.id}] FATAL: mutation anchor found {count} times "
                    f"in {cf.target} (expected exactly 1):\n{old[:120]}"
                )
                return 2
            mutated = mutated.replace(old_b, new_b, 1)
        path.write_bytes(mutated)
        try:
            went_red, tail = _run_catcher(cf.catcher)
        finally:
            path.write_bytes(original)
        post_sha = _sha256(path)
        restored = post_sha == pre_sha
        if not restored:
            print(f"[{cf.id}] FATAL: restoration did not verify byte-exact!")
            failures += 1
        status = "RED" if went_red else "GREEN (NOT CAUGHT)"
        if not went_red:
            failures += 1
        results.append((cf.id, cf.protection, status, pre_sha[:16], post_sha[:16], tail))
        print(
            f"[{cf.id}] {status:18} pre={pre_sha[:16]} post={post_sha[:16]} "
            f"restored={'yes' if restored else 'NO'} — {cf.protection.split(' — ')[0]}"
        )
        if not went_red:
            print(f"    catcher output tail:\n{tail}")

    print("\n=== R-CF counterfactual matrix ===")
    print(f"{'id':8} {'catcher verdict':18} {'pre SHA-256':18} {'post SHA-256':18} protection")
    for cf_id, protection, status, pre, post, _tail in results:
        print(f"{cf_id:8} {status:18} {pre:18} {post:18} {protection.split(' — ')[0]}")
    print()
    if failures:
        print(f"RESULT: {failures} FAILURE(S) — matrix NOT satisfied")
        return 1
    print(
        "RESULT: 12/12 counterfactuals RED, 12/12 byte-exact restorations verified — "
        "every protection's catcher is live."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
