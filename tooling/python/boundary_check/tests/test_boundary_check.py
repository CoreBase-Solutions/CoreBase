"""Negative + positive proofs for every boundary_check rule.

The invariant suite asserts ``scan_tree`` finds zero violations on the real
tree; these tests prove the scanner itself fires — i.e. that a green scan is
evidence and not a vacuous pass (charter §37: PASS requires actual evidence).
"""

from pathlib import Path
from textwrap import dedent

from boundary_check import scan_file, scan_tree


def _scan_source(source: str, *, is_core: bool = True) -> list[str]:
    """Scan an in-memory module, returning violation invariants."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(dedent(source))
        path = Path(f.name)
    try:
        return [v.invariant for v in scan_file(path, is_core=is_core)]
    finally:
        path.unlink(missing_ok=True)


class TestInv04DeepImportBan:
    def test_deep_import_into_sibling_core_package_is_flagged(self):
        found = _scan_source(
            """
            from corebase_contracts.money import Money
            """
        )
        assert "INV-04" in found

    def test_top_level_sibling_import_is_clean(self):
        found = _scan_source(
            """
            from corebase_contracts import Money
            """
        )
        assert "INV-04" not in found

    def test_dotted_stdlib_import_is_not_deep(self):
        found = _scan_source(
            """
            from collections.abc import Iterable
            """
        )
        assert "INV-04" not in found

    def test_core_importing_platform_seam_is_flagged(self):
        found = _scan_source(
            """
            from corebase_platform import Money
            """
        )
        assert "INV-04" in found


class TestInv11NetworkBan:
    def test_network_client_import_is_flagged(self):
        found = _scan_source(
            """
            import httpx
            """
        )
        assert "INV-11" in found

    def test_non_core_files_may_reference_network(self):
        found = _scan_source(
            """
            import httpx
            """,
            is_core=False,
        )
        assert "INV-11" not in found


class TestInv20DynamicExecBan:
    def test_eval_is_flagged(self):
        found = _scan_source(
            """
            def f(x):
                return eval(x)
            """
        )
        assert "INV-20" in found

    def test_import_module_is_flagged(self):
        found = _scan_source(
            """
            importlib.import_module("evil")
            """
        )
        assert "INV-20" in found

    def test_plain_import_importlib_is_flagged_in_core(self):
        found = _scan_source(
            """
            import importlib
            """
        )
        assert "INV-20" in found


class TestInv02CountryMarkers:
    def test_country_marker_in_core_is_flagged(self):
        found = _scan_source(
            """
            RATES = {"AZN_VAT": 18}
            """
        )
        assert "INV-02" in found

    def test_country_marker_outside_core_is_allowed(self):
        found = _scan_source(
            """
            RATES = {"AZN_VAT": 18}
            """,
            is_core=False,
        )
        assert "INV-02" not in found


class TestModuleLayerDirection:
    """ADR-0004/§6.2: business modules depend on sanctioned seams only —
    never on sibling modules or upward. Proven with the REAL registered
    module identity (corebase_crm), not a synthetic package name."""

    def test_module_importing_foundation_is_clean(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("from corebase_business_foundation import PartyService\n")
        violations = scan_file(path, is_core=False, pkg="corebase_crm")
        assert violations == []

    def test_module_importing_platform_seam_is_clean(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("from corebase_platform import Money\n")
        violations = scan_file(path, is_core=False, pkg="corebase_crm")
        assert violations == []

    def test_module_importing_sibling_module_is_flagged(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("import corebase_sales\n")
        violations = scan_file(path, is_core=False, pkg="corebase_crm")
        assert [v.invariant for v in violations] == ["INV-01"]

    def test_module_deep_import_into_foundation_is_flagged(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("from corebase_business_foundation.parties import PartyService\n")
        violations = scan_file(path, is_core=False, pkg="corebase_crm")
        assert [v.invariant for v in violations] == ["INV-04"]

    def test_foundation_importing_module_is_flagged(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("import corebase_crm\n")
        violations = scan_file(path, is_core=False, pkg="corebase_business_foundation")
        assert [v.invariant for v in violations] == ["INV-01"]

    def test_core_importing_module_is_flagged(self, tmp_path):
        from boundary_check import scan_file

        path = tmp_path / "probe.py"
        path.write_text("import corebase_crm\n")
        violations = scan_file(path, is_core=True, pkg="corebase_core")
        assert [v.invariant for v in violations] == ["INV-01"]


class TestScanTree:
    def test_nested_business_files_keep_their_package_identity(self, tmp_path):
        folder = tmp_path / "packages/python/corebase_crm/nested"
        folder.mkdir(parents=True)
        (folder / "bad.py").write_text("import corebase_sales\n")
        report = scan_tree(tmp_path)
        assert any(v.invariant == "INV-01" for v in report.violations)

    def test_composition_can_connect_layers_but_modules_cannot_import_it(self, tmp_path):
        composition = tmp_path / "composition.py"
        composition.write_text("from corebase_sales import router_sales\n")
        assert scan_file(composition, is_core=False, pkg="corebase_application") == []
        module = tmp_path / "module.py"
        module.write_text("import corebase_application\n")
        assert any(
            v.invariant == "INV-01" for v in scan_file(module, is_core=False, pkg="corebase_crm")
        )

    def test_real_tree_is_clean(self):
        repo_root = Path(__file__).resolve().parents[4]
        report = scan_tree(repo_root)
        assert report.ok, "\n".join(str(v) for v in report.violations)
