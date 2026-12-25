"""Tests for the Open Data Products SDK namespace layout."""

import ast
import importlib.util
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_distribution_includes_all_python_package_directories():
    """Prevent an installed wheel from omitting importable SDK packages."""
    metadata = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r"(?ms)^packages\s*=\s*(\[.*?^\])", metadata)
    assert match is not None
    declared = set(ast.literal_eval(match.group(1)))
    root = REPO_ROOT / "open_data_products"
    actual = {
        ".".join(path.parent.relative_to(REPO_ROOT).parts)
        for path in root.rglob("__init__.py")
    }
    assert actual <= declared, "Undeclared packages: " + ", ".join(
        sorted(actual - declared)
    )


def test_public_spec_and_profile_namespaces_are_importable():
    from open_data_products import odpc, odpg, odpr, odps, odpv, profiles

    assert odps.SPEC_ID == "odps"
    assert odpc.SPEC_ID == "odpc"
    assert odpg.SPEC_ID == "odpg"
    assert odpr.SPEC_ID == "odpr"
    assert odpv.SPEC_ID == "odpv"
    assert profiles.profile_ref("ODPV-DCAT-3", "0.1.0").id == "ODPV-DCAT-3"


def test_top_level_package_exposes_version_alias():
    import open_data_products
    import open_data_products.odps

    assert isinstance(open_data_products.__version__, str)
    assert open_data_products.__version__
    assert open_data_products.version == open_data_products.__version__
    assert open_data_products.odps.__version__ == open_data_products.__version__


def test_development_version_for_plugin_uat():
    import open_data_products

    assert open_data_products.__version__ == "1.0.0.dev1"


def test_release_summary_matches_package_version():
    import open_data_products

    summary = (REPO_ROOT / "RELEASE_SUMMARY.md").read_text(encoding="utf-8")
    assert summary.startswith(
        "# Open Data Products Python SDK {0} Release Notes".format(
            open_data_products.__version__
        )
    )


def test_top_level_package_exposes_stable_workflow_facades():
    import open_data_products
    from open_data_products import agent, generation, odpr, portfolio
    from open_data_products.contracts import product as contracts_product
    from open_data_products.odpc import ai_product as odpc_ai_product
    from open_data_products.odpc import catalog as odpc_catalog
    from open_data_products.odpg import graph as odpg_graph
    from open_data_products.odpv import vocabulary as odpv_vocabulary
    from open_data_products.profiles import catalog as profiles_catalog

    assert "validate_document" in open_data_products.__all__
    assert open_data_products.validate_document is agent.validate_document
    assert open_data_products.build_catalog is odpc_catalog.build_catalog
    assert open_data_products.build_graph is odpg_graph.build_graph
    assert open_data_products.resolve_vocabulary_term is (
        odpv_vocabulary.resolve_vocabulary_term
    )
    assert open_data_products.transform_profile is profiles_catalog.transform_profile
    assert open_data_products.generate_local_artifacts_for_kind is (
        generation.generate_local_artifacts_for_kind
    )
    assert open_data_products.build_portfolio is portfolio.build_portfolio
    assert open_data_products.validate_recipe is odpr.validate_recipe
    assert open_data_products.validate_ai_product is odpc_ai_product.validate_ai_product
    assert (
        open_data_products.validate_ai_product_bundle
        is odpc_ai_product.validate_ai_product_bundle
    )
    assert open_data_products.generate_product_contract_report is (
        contracts_product.generate_product_contract_report
    )


def test_odpv_namespace_does_not_own_profile_operations():
    import open_data_products.odpv as odpv

    assert not hasattr(odpv, "profile_ref")
    assert not hasattr(odpv, "transform_profile")


def test_odps_namespace_exports_existing_api():
    from open_data_products.odps import OpenDataProduct
    from open_data_products.odps.core import OpenDataProduct as CoreOpenDataProduct

    assert OpenDataProduct is CoreOpenDataProduct


def test_top_level_package_does_not_export_odps_specific_models():
    import open_data_products

    assert not hasattr(open_data_products, "OpenDataProduct")


def test_legacy_odps_package_is_not_part_of_the_sdk():
    assert importlib.util.find_spec("odps") is None


def test_cli_uses_concrete_generation_namespace_internally():
    """Guard internal CLI imports from routing through the root package facade."""
    cli_path = REPO_ROOT / "open_data_products" / "cli.py"
    tree = ast.parse(cli_path.read_text(encoding="utf-8"))

    root_generation_imports = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module is None
        and node.level == 1
        and any(alias.name == "generation" for alias in node.names)
    ]

    assert root_generation_imports == []


def test_mcp_tools_use_concrete_modules_internally():
    """Guard MCP handlers from depending on the root public API barrel."""
    tools_path = REPO_ROOT / "open_data_products" / "mcp" / "tools.py"
    tree = ast.parse(tools_path.read_text(encoding="utf-8"))

    parent_barrel_imports = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is None and node.level == 2
    ]

    assert parent_barrel_imports == []


def test_dprod_namespace_does_not_import_dcat_implementation():
    """DPROD reuses neutral interop mechanics, never DCAT private helpers."""
    imports = []
    for path in (REPO_ROOT / "open_data_products" / "dprod").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports.extend(
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "dcat.catalog"
        )

    assert imports == []


def test_mcp_tool_registry_imports_interop_handlers_from_domain_module():
    """The registry aggregates handlers but does not own interop workflows."""
    source = (REPO_ROOT / "open_data_products" / "mcp" / "tools.py").read_text(
        encoding="utf-8"
    )

    assert "from .interop import" in source


def test_cli_delegates_dcat_and_dprod_commands_to_interop_module():
    """The root CLI aggregates DCAT/DPROD commands without owning them."""
    source = (REPO_ROOT / "open_data_products" / "cli.py").read_text(encoding="utf-8")

    assert "from .cli_interop import" in source
