"""Conformance harness: SDK alignment with agenticpatterns.veso.ai prescriptions.

Each class targets one pattern from the catalog. These tests are the spec —
implementation is judged by their pass/fail status, not by code reading.
"""

from __future__ import annotations

import hashlib
import json
import re

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_installed_tool_owns_its_sdk_cli_root(monkeypatch, capsys):
    from importlib import metadata
    from types import SimpleNamespace

    from open_data_products.cli import main

    calls = []

    def run(argv, *, prog):
        calls.append((prog, argv))
        return 2

    def load():
        calls.append("load")
        return run

    entry = SimpleNamespace(name="duckdb", load=load)
    reserved = SimpleNamespace(name="product", load=load)
    entries = {"open_data_products.cli.v1": [entry, reserved]}
    monkeypatch.setattr(metadata, "entry_points", lambda: entries)

    with pytest.raises(SystemExit):
        main(["--help"])
    assert "duckdb" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["product", "--help"])
    capsys.readouterr()
    assert not calls

    args = ["inspect", "orders.parquet", "--date-column", "order_date", "--json"]
    assert main(["duckdb", *args]) == 2
    assert calls == ["load", ("open-data-products duckdb", args)]
    calls.clear()
    entries["open_data_products.cli.v1"].append(entry)
    assert main(["duckdb", *args]) != 0
    assert "duckdb" in json.loads(capsys.readouterr().out)["error"]
    assert not calls


def test_agent_surfaces_without_databricks_distribution():
    """The base CLI and MCP surface do not require the Databricks extra."""
    import subprocess
    import sys

    code = """
import importlib.abc
import sys
class BlockDatabricks(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_databricks" or fullname.startswith("open_data_products_databricks."):
            raise ModuleNotFoundError("Databricks extra blocked", name="open_data_products_databricks")
sys.meta_path.insert(0, BlockDatabricks())
import open_data_products
import open_data_products.mcp.tools
import open_data_products.integrations._datahub_write
from open_data_products.cli import main
exec("from open_data_products import *")
exec("from open_data_products.integrations import *")
assert "open_data_products.integrations.ontos" not in sys.modules
assert main(["manifest", "--json"]) == 0
assert main(["databricks", "ontos", "products", "list"]) == 1
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_agent_surfaces_without_openmetadata_distribution():
    """The base agent surface and DataHub load without the OpenMetadata extra."""
    import subprocess
    import sys

    code = """
import importlib.abc
import sys
class BlockOpenMetadata(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_openmetadata" or fullname.startswith("open_data_products_openmetadata."):
            raise ModuleNotFoundError("OpenMetadata extra blocked", name="open_data_products_openmetadata")
sys.meta_path.insert(0, BlockOpenMetadata())
import open_data_products.mcp.tools
import open_data_products.integrations._datahub_write
from open_data_products.cli import main
exec("from open_data_products import *")
exec("from open_data_products.integrations import *")
assert main(["manifest", "--json"]) == 0
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


# --- Instruction Files ------------------------------------------------------
# https://agenticpatterns.veso.ai/instruction-files


class TestInstructionFiles:
    def test_agents_md_exists(self):
        assert (REPO_ROOT / "AGENTS.md").exists(), "Missing AGENTS.md at repo root"

    def test_agents_md_under_200_lines(self):
        lines = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 200, f"AGENTS.md is {len(lines)} lines; max 200"

    def test_agents_md_has_required_sections(self):
        content = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").lower()
        for section in (
            "stack",
            "style",
            "testing",
            "git",
            "security",
            "structure",
            "pre-commit",
        ):
            assert section in content, f"AGENTS.md missing section: {section}"


# --- Skills & Reusable Workflows --------------------------------------------
# https://agenticpatterns.veso.ai/skills

REQUIRED_SKILLS = (
    "odp-validate",
    "odp-author",
    "odp-explore-graph",
    "odp-sdk-setup",
    "odp-databricks-discover",
    "odp-databricks-compare",
    "odp-jira-prepare",
    "odp-semantics-search",
    "odp-semantics-analyze",
    "odp-semantics-export",
    "odp-openspec-prepare",
    "odp-openspec-validate",
    "odp-github-handover",
    "odp-datazone-discover",
    "odp-datazone-compare",
    "odp-openmetadata",
    "odp-openmetadata-discover",
    "odp-openmetadata-write",
    "odp-openmetadata-contract",
    "odp-datahub",
    "odp-datahub-discover",
    "odp-datahub-write",
    "odp-datahub-contract",
)


class TestSkills:
    @pytest.mark.parametrize("skill", REQUIRED_SKILLS)
    def test_skill_bundle_exists(self, skill):
        assert (REPO_ROOT / "skills" / skill / "SKILL.md").exists()

    @pytest.mark.parametrize("skill", REQUIRED_SKILLS)
    def test_skill_frontmatter_is_valid(self, skill):
        text = (REPO_ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith("---\n"), f"{skill}: SKILL.md missing YAML frontmatter"
        _, fm, body = text.split("---\n", 2)
        meta = yaml.safe_load(fm)
        assert meta["name"] == skill, f"{skill}: name field must match directory"
        assert meta.get("description"), f"{skill}: description is required"
        assert body.strip(), f"{skill}: SKILL.md body is empty"

    @pytest.mark.parametrize(
        "skill", [s for s in REQUIRED_SKILLS if s != "odp-sdk-setup"]
    )
    def test_skill_links_to_available_setup(self, skill):
        skill_dir = REPO_ROOT / "skills" / skill
        body = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        targets = re.findall(r"\]\((\.\./[^)]+/SKILL\.md)\)", body)
        assert any(
            "setup" in target or "openmetadata" in target or "datahub" in target
            for target in targets
        )
        assert all((skill_dir / target).is_file() for target in targets)


# --- Tool Protocols (MCP) ---------------------------------------------------
# https://agenticpatterns.veso.ai/tool-protocols

EXPECTED_TOOLS = {
    "validate_document",
    "explain_document",
    "resolve_references",
    "list_resources",
    "get_resource",
    "get_config",
    "validate_config",
    "load_summary",
    "catalog_artifacts",
    "search_terms",
    "resolve_vocabulary_term",
    "explain_vocabulary_term",
    "check_vocabulary_relationship",
    "vocabulary_term_context",
    "list_odpv_vocabulary_releases",
    "validate_odpv_profile",
    "resolve_odpv_profile_mapping",
    "explain_odpv_profile_mapping",
    "transform_odpv_profile",
    "search_objects",
    "search_graph_objects",
    "summarize_graph",
    "traverse_graph",
    "analyze_graph",
    "agent_context",
    "resolve_product_contracts",
    "validate_product_contracts",
    "check_product_contract_alignment",
    "generate_product_contract_report",
    "summarize_product_contract_risks",
    "validate_data_contract",
    "summarize_data_contract",
    "extract_data_contract_schema",
    "list_recipes",
    "list_starter_recipes",
    "check_starter_catalog",
    "init_starter_recipe",
    "build_portfolio",
    "explain_recipe",
    "validate_recipe",
    "plan_recipe_run",
    "search_recipe_guidance",
    "wrap_odcs_contract",
    "discover_contract_portfolio",
    "discover_dcat_catalog",
    "wrap_dcat_resource",
    "discover_dprod_catalog",
    "validate_dprod",
    "wrap_dprod_resource",
    "export_dprod",
    "preview_implementation_handover",
    "preview_business_handover",
    "create_business_odps_draft",
    "create_implementation_handover",
    "review_jira_issue",
    "create_jira_issue",
    "review_jira_handover",
    "deliver_jira_handover",
}


class TestMCPToolDefinitions:
    def test_shared_catalog_mapping_tools_support_explicit_language(self):
        from open_data_products.mcp.tools import TOOLS

        tools = {tool["name"]: tool for tool in TOOLS}
        assert tools["catalog_compare"]["class"] == "safe"
        assert tools["catalog_export"]["class"] == "state-changing"
        for name in ("catalog_compare", "catalog_export"):
            assert "language" in tools[name]["inputSchema"]["properties"]

    def test_aws_discovery_tools_are_read_only(self):
        from open_data_products.mcp.tools import TOOLS

        tools = {tool["name"]: tool for tool in TOOLS}
        for name in ("aws_search_products", "aws_get_product"):
            assert tools[name]["class"] == "safe"
            assert "connection" in tools[name]["inputSchema"]["properties"]
        assert "product_id" in tools["aws_get_product"]["inputSchema"]["required"]
        assert "cursor" in tools["aws_search_products"]["inputSchema"]["properties"]

    def test_catalog_tools_expose_separate_read_review_and_write_classes(self):
        from open_data_products.mcp.tools import TOOLS

        tools = {tool["name"]: tool for tool in TOOLS}
        expected = {
            "catalog_list": "safe",
            "catalog_search": "safe",
            "catalog_get": "safe",
            "catalog_compare": "safe",
            "catalog_review": "safe",
            "catalog_review_batch": "safe",
            "catalog_get_contracts": "safe",
            "catalog_review_contract": "safe",
            "catalog_export": "state-changing",
            "catalog_apply": "state-changing",
            "catalog_apply_batch": "state-changing",
            "catalog_import_contract": "state-changing",
            "catalog_export_contract": "state-changing",
            "catalog_delete": "destructive",
        }
        for name, classification in expected.items():
            assert tools[name]["class"] == classification
        for name in (
            "catalog_apply",
            "catalog_apply_batch",
            "catalog_import_contract",
            "catalog_delete",
        ):
            required = tools[name]["inputSchema"]["required"]
            assert "reviewed_sha256" in required and "approved" in required
        assert "confirm_permanent" in tools["catalog_delete"]["inputSchema"]["required"]

    def test_portfolio_lifecycle_mcp_tools_classify_writes(self):
        from open_data_products.mcp.tools import TOOLS

        tools = {tool["name"]: tool for tool in TOOLS}
        assert tools["explain_portfolio"]["class"] == "safe"
        for name in (
            "refresh_portfolio",
            "sync_portfolio",
            "render_portfolio",
            "localize_portfolio",
        ):
            assert tools[name]["class"] == "state-changing"
            assert "approved" in tools[name]["inputSchema"]["required"]

    def test_business_draft_mcp_accepts_both_odps_versions(self):
        from open_data_products.mcp.tools import TOOLS

        tools = {tool["name"]: tool for tool in TOOLS}
        for name in ("preview_business_handover", "create_business_odps_draft"):
            assert tools[name]["inputSchema"]["properties"]["odps_version"]["enum"] == [
                "4.1",
                "4.2",
            ]

    def test_manifest_describes_platform_catalog_mcp_operations(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        capability = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "platform-catalogs"
        )
        assert set(capability["platforms"]) == {"openmetadata", "databricks-ontos"}
        assert "mcp" in capability["interfaces"]
        workflows = {item["id"]: item for item in manifest["workflows"]}
        assert "catalog_review" in workflows["review-platform-product"]["mcp_tools"]
        assert "catalog_delete" in workflows["delete-platform-product"]["mcp_tools"]
        assert "version-ontos-product" not in workflows

    def test_portfolio_summary_distinguishes_pending_generation_from_validation(
        self, tmp_path
    ):
        import hashlib

        from open_data_products.mcp.tools import _portfolio_build_summary

        source_id = str(tmp_path / "brief.md") + "#file-1"
        summary = _portfolio_build_summary(
            {"valid": True, "pendingSources": {"objectives": [source_id]}},
            str(tmp_path / "workspace"),
        )
        assert summary["valid"] is True
        assert summary["source_generation_complete"] is False
        assert summary["pending_sources"]["objectives"] == [
            "source-" + hashlib.sha256(source_id.encode("utf-8")).hexdigest()
        ]
        assert str(tmp_path) not in json.dumps(summary)
        complete = _portfolio_build_summary(
            {"valid": False}, str(tmp_path / "workspace")
        )
        assert complete["source_generation_complete"] is True
        assert complete["pending_sources"] == {}

    def test_tools_module_importable(self):
        from open_data_products.mcp import tools  # noqa: F401

    def test_tool_count_meets_minimum(self):
        from open_data_products.mcp.tools import TOOLS

        assert len(TOOLS) >= len(EXPECTED_TOOLS)

    def test_each_tool_self_describes(self):
        from open_data_products.mcp.tools import TOOLS

        for tool in TOOLS:
            assert tool["name"], "tool missing name"
            assert tool["description"], f"{tool['name']}: missing description"
            schema = tool["inputSchema"]
            assert schema["type"] == "object", f"{tool['name']}: inputSchema not object"
            assert (
                "properties" in schema
            ), f"{tool['name']}: inputSchema missing properties"
            assert callable(tool["handler"]), f"{tool['name']}: handler not callable"

    def test_expected_tools_present(self):
        from open_data_products.mcp.tools import TOOLS

        names = {t["name"] for t in TOOLS}
        missing = EXPECTED_TOOLS - names
        assert not missing, f"Missing tools: {missing}"

    def test_handler_returns_mcp_content_envelope(self):
        from open_data_products.mcp.tools import TOOLS

        list_resources = next(t for t in TOOLS if t["name"] == "list_resources")
        result = list_resources["handler"]({})
        assert isinstance(result, dict)
        assert isinstance(result.get("content"), list)
        assert result["content"][0]["type"] == "text"
        assert isinstance(result["content"][0]["text"], str)

    def test_validate_document_tool_works_end_to_end(self, tmp_path):
        from open_data_products.mcp.tools import TOOLS

        path = tmp_path / "p.yaml"
        path.write_text(
            "schema: https://opendataproducts.org/v4.1/schema/odps.json\n"
            "version: '4.1'\n"
            "product:\n"
            "  details:\n"
            "    en:\n"
            "      name: X\n"
            "      productID: x\n"
            "      visibility: public\n"
            "      status: production\n"
            "      type: dataset\n",
            encoding="utf-8",
        )

        tool = next(t for t in TOOLS if t["name"] == "validate_document")
        result = tool["handler"]({"path": str(path)})
        payload = json.loads(result["content"][0]["text"])
        assert payload["valid"] is True
        assert payload["spec"] == "odps"

    def test_wrap_odcs_contract_is_state_changing_and_redacts_paths(self, tmp_path):
        from open_data_products.mcp.tools import TOOLS

        contract = tmp_path / "orders.yaml"
        output = tmp_path / "draft.yaml"
        contract.write_text(
            "apiVersion: v3.2.0\nkind: DataContract\nid: orders\ndataProduct: Orders\n",
            encoding="utf-8",
        )
        tool = next(tool for tool in TOOLS if tool["name"] == "wrap_odcs_contract")
        result = tool["handler"]({"contract": str(contract), "output": str(output)})
        payload = json.loads(result["content"][0]["text"])

        assert tool["class"] == "state-changing"
        assert payload["valid"] is True
        assert payload["output"] == "draft.yaml"
        assert str(tmp_path) not in result["content"][0]["text"]

    @pytest.mark.parametrize(
        ("tool_name", "query"),
        [
            ("search_terms", "data product"),
            ("search_objects", "business objective"),
            ("search_graph_objects", "data product"),
        ],
    )
    def test_search_tools_work_end_to_end(self, tool_name, query):
        from open_data_products.mcp.tools import TOOLS

        tool = next(t for t in TOOLS if t["name"] == tool_name)
        result = tool["handler"]({"query": query, "limit": 1})
        payload = json.loads(result["content"][0]["text"])

        assert isinstance(payload, list)
        assert len(payload) == 1

    def test_search_tool_null_limit_uses_default(self):
        from open_data_products.mcp.tools import TOOLS

        tool = next(t for t in TOOLS if t["name"] == "search_objects")
        result = tool["handler"]({"query": "catalog data", "limit": None})
        payload = json.loads(result["content"][0]["text"])

        assert isinstance(payload, list)
        assert payload


class TestCodexProjectConfig:
    def test_codex_mcp_config_points_to_sdk_server(self):
        path = REPO_ROOT / ".codex" / "config.toml"

        config = tomllib.loads(path.read_text(encoding="utf-8"))
        server = config["mcp_servers"]["open_data_products"]

        assert server["command"] == "open-data-products"
        assert server["args"] == ["serve"]
        assert server["enabled"] is True
        assert server["startup_timeout_sec"] == 10
        assert server["tool_timeout_sec"] == 60
        assert server["default_tools_approval_mode"] == "writes"
        assert "/" not in server["command"]


class TestContinuousIntegration:
    def test_installed_wheel_smoke_covers_odpv_v1_1_resources_and_adapter(self):
        workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )

        for expected in (
            'get_resource("odpv.v1_1.vocabulary")',
            'get_resource("odpv.v1_1.profile-schema")',
            'validate_vocabulary_release("1.1.0")',
            'validate_profile(profile_ref("ODPV-DCAT-3", "0.1.0"))',
            "transform_profile(",
        ):
            assert expected in workflow


class TestClaudeCodeProjectConfig:
    def test_claude_code_mcp_config_points_to_sdk_server(self):
        path = REPO_ROOT / ".mcp.json"

        config = json.loads(path.read_text(encoding="utf-8"))
        server = config["mcpServers"]["open_data_products"]

        assert server["command"] == "open-data-products"
        assert server["args"] == ["serve"]
        assert "/" not in server["command"]


class TestLlmsText:
    def test_preinstall_discovery_describes_installed_interfaces(self):
        discovery = json.loads((REPO_ROOT / "agent-discovery.json").read_text())
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        assert discovery["name"] == manifest["name"]
        assert discovery["interfaces"]["cli"]["discovery"] == (
            "open-data-products manifest --json"
        )
        assert discovery["interfaces"]["mcp"]["command"] == (
            manifest["interfaces"]["mcp"]["command"]
        )
        assert "0.9.0" in discovery["release_compatibility"]
        assert "authority" in discovery["security"]
        assert "include agent-discovery.json" in (REPO_ROOT / "MANIFEST.in").read_text()

    def test_validation_and_explanation_do_not_return_absolute_input_path(
        self, tmp_path
    ):
        from open_data_products.mcp.server import handle

        source = REPO_ROOT / "examples" / "product.yaml"
        product = tmp_path / "product.yaml"
        product.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        for name in ("validate_document", "explain_document"):
            result = handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": {"path": str(product)}},
                }
            )
            assert str(tmp_path) not in json.dumps(result)
            assert "product.yaml" in json.dumps(result)

    def test_llms_txt_exists_and_routes_agents_to_sdk_surfaces(self):
        path = REPO_ROOT / "llms.txt"

        content = path.read_text(encoding="utf-8")

        for expected in (
            "open-data-products serve",
            "open-data-products manifest --json",
            ".codex/config.toml",
            ".mcp.json",
            "validate_document",
            "traverse_graph",
            "load_summary",
            "plan_recipe_run",
            "search_recipe_guidance",
            "docs/user/dcat-catalog-intelligence.md",
            "docs/user/dprod-interoperability.md",
            "discover_dprod_catalog",
            "open-data-products product wrap-dcat",
            "open-data-products product export-dprod",
            "AGENTS.md",
        ):
            assert expected in content

    def test_api_reference_documents_recipe_helpers(self):
        path = REPO_ROOT / "docs" / "user" / "API.md"

        content = path.read_text(encoding="utf-8")

        for expected in (
            "ODPR Recipe Workflow Helpers",
            "list_recipes",
            "validate_recipe",
            "plan_recipe_run",
            "execute_recipe_run",
            "recipes.defaultRecipe",
            "recipeSelection",
        ):
            assert expected in content


# --- Agent-Readable Web (ARWS) ----------------------------------------------
# https://agenticpatterns.veso.ai/arws

VALID_TOOL_CLASSES = {"safe", "state-changing", "destructive"}


class TestAgentManifest:
    def test_manifest_function_exists(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        for required in (
            "name",
            "description",
            "interfaces",
            "standards",
            "capabilities",
            "workflows",
            "resources",
            "safety",
            "tools",
        ):
            assert required in manifest

    def test_manifest_tools_match_mcp_tools(self):
        from open_data_products.mcp.manifest import generate_agent_manifest
        from open_data_products.mcp.tools import TOOLS

        manifest_names = {t["name"] for t in generate_agent_manifest()["tools"]}
        sdk_names = {t["name"] for t in TOOLS}
        assert manifest_names == sdk_names

    def test_manifest_tools_carry_arws_classification(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        for tool in generate_agent_manifest()["tools"]:
            assert (
                tool["class"] in VALID_TOOL_CLASSES
            ), f"{tool['name']}: class must be one of {VALID_TOOL_CLASSES}"

    def test_manifest_includes_inputschema_per_tool(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        for tool in generate_agent_manifest()["tools"]:
            assert tool["inputSchema"]["type"] == "object"

    def test_manifest_describes_sdk_capabilities(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        capability_ids = {item["id"] for item in manifest["capabilities"]}

        assert capability_ids >= {
            "document-validation",
            "artifact-generation",
            "fragment-workflows",
            "llm-runtime-support",
            "portfolio-workspaces",
            "recipe-workflows",
            "catalog-and-graph-builds",
            "compact-context-sidecars",
            "okf-context-bundles",
            "vocabulary-context",
            "product-contracts",
            "dcat-catalog-intelligence",
            "dprod-beta2-interoperability",
            "reviewed-handover-jira",
        }
        assert {item["id"] for item in manifest["standards"]} == {
            "odps",
            "odpc",
            "odpg",
            "odpv",
            "odpr",
            "dcat",
            "dprod",
        }

    def test_manifest_describes_workflows_and_interfaces(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        workflow_ids = {item["id"] for item in manifest["workflows"]}

        assert workflow_ids >= {
            "validate-artifact",
            "configure-generation",
            "configure-recipes",
            "discover-resources",
            "plan-recipe-workflow",
            "generate-odpc-fragments",
            "generate-odps-product",
            "build-portfolio",
            "localize-portfolio",
            "build-odpc-catalog",
            "build-odpg-graph",
            "inspect-odpg-graph",
            "convert-odpg-graph",
            "validate-okf-bundle",
            "export-okf-bundle",
            "import-okf-bundle",
            "explore-vocabulary",
            "inspect-product-contracts",
            "preview-business-handover",
            "create-business-odps-draft",
            "preview-implementation-handover",
            "create-implementation-handover",
            "review-jira-issue",
            "create-jira-issue",
            "review-jira-handover",
            "deliver-jira-handover",
        }
        workflows = {item["id"]: item for item in manifest["workflows"]}
        assert workflows["configure-recipes"]["mcp_tools"] == [
            "get_config",
            "validate_config",
        ]
        assert workflows["plan-recipe-workflow"]["mcp_tools"] == [
            "list_recipes",
            "list_starter_recipes",
            "init_starter_recipe",
            "explain_recipe",
            "search_recipe_guidance",
            "validate_recipe",
            "plan_recipe_run",
        ]
        assert workflows["build-portfolio"]["mcp_tools"] == ["build_portfolio"]
        assert manifest["interfaces"]["cli"]["command"] == "open-data-products"
        assert manifest["interfaces"]["mcp"]["command"] == "open-data-products serve"
        assert manifest["interfaces"]["manifest"]["command"] == (
            "open-data-products manifest --json"
        )

    def test_manifest_describes_full_portfolio_lifecycle(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        portfolio = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "portfolio-workspaces"
        )
        workflow_ids = {item["id"] for item in manifest["workflows"]}

        assert portfolio["lifecycle"] == [
            "build",
            "refresh",
            "sync",
            "localize",
            "render",
            "explain",
        ]
        assert portfolio["interfaces"] == ["cli", "mcp"]
        assert portfolio["lifecycle_by_interface"] == {
            "cli": ["build", "refresh", "sync", "localize", "render", "explain"],
            "mcp": ["build", "refresh", "sync", "localize", "render", "explain"],
        }
        assert workflow_ids >= {
            "build-portfolio",
            "refresh-portfolio",
            "sync-portfolio",
            "localize-portfolio",
            "render-portfolio",
            "explain-portfolio",
        }

    def test_portfolio_workflows_only_advertise_tools_that_perform_them(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        workflows = {
            item["id"]: item for item in generate_agent_manifest()["workflows"]
        }
        assert workflows["build-portfolio"]["mcp_tools"] == ["build_portfolio"]
        for operation in ("refresh", "sync", "localize", "render", "explain"):
            workflow = workflows[operation + "-portfolio"]
            assert workflow["commands"]
            assert workflow["mcp_tools"] == [operation + "_portfolio"]

    def test_cli_manifest_exposes_accurate_portfolio_mcp_support(self, capsys):
        from open_data_products.cli import main

        assert main(["manifest", "--json"]) == 0
        manifest = json.loads(capsys.readouterr().out)
        portfolio = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "portfolio-workspaces"
        )
        assert portfolio["lifecycle_by_interface"]["mcp"] == [
            "build",
            "refresh",
            "sync",
            "localize",
            "render",
            "explain",
        ]
        workflows = {item["id"]: item for item in manifest["workflows"]}
        assert workflows["localize-portfolio"]["mcp_tools"] == ["localize_portfolio"]

    def test_manifest_describes_fragment_generation_and_assembly(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        fragment_capability = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "fragment-workflows"
        )
        workflows = {item["id"]: item for item in manifest["workflows"]}

        assert fragment_capability["fragment_kinds"] == [
            "product-reference",
            "use-case",
            "objective",
            "signal",
            "graph",
        ]
        assert workflows["generate-odpc-fragments"]["commands"] == [
            "open-data-products generate --input source_docs/ --kind product-reference --output fragments/",
            "open-data-products generate --input use-case.md --kind use-case --output fragments/",
            "open-data-products generate --input objective.md --kind objective --output fragments/",
            "open-data-products generate --input signal.md --kind signal --output fragments/",
            "open-data-products generate --input fragments/ --kind graph --output fragments/",
        ]
        assert workflows["build-odpc-catalog"]["commands"][0].startswith(
            "open-data-products odpc-build fragments/"
        )
        assert workflows["build-odpg-graph"]["commands"][0].startswith(
            "open-data-products odpg-build fragments/"
        )

    def test_manifest_describes_toon_and_gcf_sidecars(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        compact_context = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "compact-context-sidecars"
        )
        workflows = {item["id"]: item for item in manifest["workflows"]}

        assert compact_context["formats"] == ["toon", "gcf"]
        assert compact_context["sidecar_outputs"] == [
            "catalog.toon",
            "catalog.gcf",
            "graph.toon",
            "graph.gcf",
        ]
        assert workflows["build-odpc-catalog"]["context_formats"] == ["toon", "gcf"]
        assert workflows["build-odpc-catalog"]["sidecar_outputs"] == [
            "catalog.toon",
            "catalog.gcf",
        ]
        assert workflows["build-odpg-graph"]["context_formats"] == ["toon", "gcf"]
        assert workflows["build-odpg-graph"]["sidecar_outputs"] == [
            "graph.toon",
            "graph.gcf",
        ]

    def test_manifest_describes_local_and_hosted_llm_runtime_support(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        llm_runtime = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "llm-runtime-support"
        )
        workflows = {item["id"]: item for item in manifest["workflows"]}

        assert llm_runtime["local_providers"] == [
            "ollama",
            "lmstudio",
            "vllm",
            "nvidia-nim",
            "llamacpp-embedded",
        ]
        assert llm_runtime["hosted_providers"] == [
            "openai",
            "openrouter",
            "groq",
            "together",
            "cerebras",
            "sambanova",
            "mistral",
            "gemini",
            "xai",
            "zai",
            "sakana-fugu",
            "claude",
        ]
        assert llm_runtime["provider_types"] == [
            "ollama",
            "openai",
            "openai-chat",
            "anthropic",
            "llama-cpp",
        ]
        assert "configure-generation" in workflows
        assert "generate-odpc-fragments" in workflows
        assert "generate-odps-product" in workflows
        assert workflows["configure-generation"]["provider_modes"] == [
            "local",
            "hosted",
        ]

    def test_manifest_describes_product_contract_lifecycle(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        product_contracts = next(
            item
            for item in manifest["capabilities"]
            if item["id"] == "product-contracts"
        )

        assert product_contracts["lifecycle"] == [
            "resolve-contracts",
            "contract-report",
            "audit",
            "check-contract",
            "align-contract",
            "contract-schema",
            "export-contract",
        ]

    def test_manifest_workflow_tool_references_exist(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        manifest = generate_agent_manifest()
        tool_names = {tool["name"] for tool in manifest["tools"]}

        for workflow in manifest["workflows"]:
            missing = set(workflow["mcp_tools"]) - tool_names
            assert not missing, f"{workflow['id']} references unknown tools: {missing}"

    def test_manifest_resources_are_logical_not_filesystem_paths(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        resources = generate_agent_manifest()["resources"]

        assert {resource["id"] for resource in resources} >= {
            "odps.schema.json",
            "odpr.schema.yaml",
            "odpr.schema.json",
            "odpr.recipe-config-template",
            "odpr.recipes",
            "odpv.terms",
            "generation.prompt.system",
            "okf.spec",
        }
        for resource in resources:
            assert set(resource) == {"id", "spec", "type", "description"}
            assert "/" not in resource["id"]

    def test_manifest_safety_distinguishes_mcp_and_cli_surfaces(self):
        from open_data_products.mcp.manifest import generate_agent_manifest

        safety = generate_agent_manifest()["safety"]

        assert safety["mcp_tool_class"] == "mixed"
        assert safety["mcp_is_read_only"] is False
        assert safety["mcp_state_changing_tools"] == [
            "init_starter_recipe",
            "build_portfolio",
            "discover_contract_portfolio",
            "wrap_odcs_contract",
            "wrap_dcat_resource",
            "wrap_dprod_resource",
            "export_dprod",
            "create_implementation_handover",
            "create_business_odps_draft",
            "create_jira_issue",
            "deliver_jira_handover",
            "catalog_export",
            "catalog_apply",
            "catalog_apply_batch",
            "catalog_import_contract",
            "catalog_export_contract",
            "refresh_portfolio",
            "sync_portfolio",
            "render_portfolio",
            "localize_portfolio",
        ]
        assert safety["mcp_destructive_tools"] == ["catalog_delete"]
        assert "state-changing" in safety["cli_note"]


# --- ARWS: enum semantic verbosity ------------------------------------------


class TestEnumSemanticVerbosity:
    def test_product_status_descriptions(self):
        from open_data_products.odps.enums import ProductStatus

        for member in ProductStatus:
            assert member.description, f"{member.name}: missing description"
            assert len(member.description) > 10

    def test_product_visibility_descriptions(self):
        from open_data_products.odps.enums import ProductVisibility

        for member in ProductVisibility:
            assert member.description

    def test_describe_helper_emits_full_taxonomy(self):
        from open_data_products.odps.enums import ProductStatus

        rendered = ProductStatus.describe()
        for member in ProductStatus:
            assert member.value in rendered


# --- Context Management: artifact references --------------------------------
# https://agenticpatterns.veso.ai/context-management


class TestLoadSummary:
    def test_load_summary_returns_lightweight_metadata(self, tmp_path):
        from open_data_products import load_summary

        path = tmp_path / "p.yaml"
        path.write_text(
            "schema: https://opendataproducts.org/v4.1/schema/odps.yaml\n"
            "version: '4.1'\nproduct:\n  productID: x\n",
            encoding="utf-8",
        )
        summary = load_summary(path)
        for key in ("path", "byte_size", "line_count", "sha256", "spec"):
            assert key in summary, f"summary missing key: {key}"
        assert summary["byte_size"] > 0
        assert summary["spec"] in {"odps", "odpc", "odpg", "odpv", "unknown"}
        assert len(summary["sha256"]) == 64

    def test_load_summary_does_not_return_document_body(self, tmp_path):
        from open_data_products import load_summary

        path = tmp_path / "p.yaml"
        path.write_text("schema: odpg\nkind: Graph\n", encoding="utf-8")
        path.with_suffix(".gcf").write_text("gcf body", encoding="utf-8")
        summary = load_summary(path)
        assert "document" not in summary
        assert "body" not in summary
        assert "content" not in json.dumps(summary)

    def test_load_summary_counts_empty_file_as_zero_lines(self, tmp_path):
        from open_data_products import load_summary

        path = tmp_path / "empty.yaml"
        path.write_text("", encoding="utf-8")

        assert load_summary(path)["line_count"] == 0

    def test_load_summary_references_compact_context_sidecars(self, tmp_path):
        from open_data_products import load_summary

        path = tmp_path / "graph.yaml"
        path.write_text("schema: odpg\nkind: Graph\n", encoding="utf-8")
        gcf = path.with_suffix(".gcf")
        toon = path.with_suffix(".toon")
        gcf.write_text("gcf body", encoding="utf-8")
        toon.write_text("toon body\nline two", encoding="utf-8")
        gcf_bytes = gcf.read_bytes()
        toon_bytes = toon.read_bytes()

        summary = load_summary(path)

        assert summary["context_artifacts"] == [
            {
                "format": "gcf",
                "path": str(gcf),
                "byte_size": len(gcf_bytes),
                "line_count": 1,
                "sha256": hashlib.sha256(gcf_bytes).hexdigest(),
                "preferred": True,
            },
            {
                "format": "toon",
                "path": str(toon),
                "byte_size": len(toon_bytes),
                "line_count": 2,
                "sha256": hashlib.sha256(toon_bytes).hexdigest(),
                "preferred": False,
            },
        ]


# --- Agent Payments (HTTP 402) ----------------------------------------------
# https://agenticpatterns.veso.ai/agent-payments


class TestPricing402:
    def test_helper_exists(self):
        from open_data_products.pricing import pricing_to_402

        assert callable(pricing_to_402)

    def test_emits_402_status_and_payment_headers(self):
        from open_data_products.odps import OpenDataProduct
        from open_data_products.odps.models import (
            PricingPlan,
            PricingPlans,
            ProductDetails,
        )
        from open_data_products.pricing import pricing_to_402

        product = OpenDataProduct(
            ProductDetails(
                name="Premium Feed",
                product_id="pp-1",
                visibility="public",
                status="production",
                type="dataset",
            )
        )
        product.pricing_plans = PricingPlans(
            plans=[
                PricingPlan(
                    name={"en": "Starter"},
                    price_currency="USD",
                    price=5.00,
                    billing_duration="month",
                )
            ]
        )
        response = pricing_to_402(product)
        assert response["status"] == 402
        headers = response["headers"]
        assert "X-Payment-Required" in headers
        body = json.loads(headers["X-Payment-Required"])
        assert body["price"] == 5.00
        assert body["currency"] == "USD"

    def test_returns_none_when_no_pricing(self):
        from open_data_products.odps import OpenDataProduct
        from open_data_products.odps.models import ProductDetails
        from open_data_products.pricing import pricing_to_402

        product = OpenDataProduct(
            ProductDetails(
                name="Free",
                product_id="free",
                visibility="public",
                status="production",
                type="dataset",
            )
        )
        assert pricing_to_402(product) is None


# --- CLI consolidation: manifest subcommand ---------------------------------


class TestCLIManifest:
    def test_connection_help_shows_local_status_command(self, capsys):
        from open_data_products.cli import main

        with pytest.raises(SystemExit) as exc:
            main(["connect", "--help"])
        assert exc.value.code == 0
        assert "connect status" in capsys.readouterr().out

    def test_top_level_help_shows_aws_and_shared_catalog(self, capsys):
        from open_data_products.cli import main

        with pytest.raises(SystemExit) as exc:
            main(["--help"])
        assert exc.value.code == 0
        output = capsys.readouterr().out
        assert "    catalog " in output
        assert "    aws " in output
        with pytest.raises(SystemExit) as exc:
            main(["aws", "--help"])
        assert exc.value.code == 0
        assert "products" in capsys.readouterr().out

    def test_common_catalog_discovery_help_is_available(self, capsys):
        from open_data_products.cli import main

        with pytest.raises(SystemExit) as exc:
            main(["catalog", "--help"])
        assert exc.value.code == 0
        output = capsys.readouterr().out
        assert all(
            command in output
            for command in ("list", "search", "get", "revisions", "asset", "schema")
        )
        assert "capabilities" not in output

    def test_manifest_subcommand(self, capsys):
        from open_data_products.cli import main

        rc = main(["manifest", "--json"])
        out = capsys.readouterr().out
        payload = json.loads(out)
        assert payload["name"]
        assert payload["tools"]
        assert rc == 0


class TestMcpServerSecurityBoundary:
    def test_read_only_surface_excludes_and_rejects_mutating_tools(self):
        from open_data_products.mcp.server import handle

        listing = handle(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, read_only=True
        )
        tools = listing["result"]["tools"]
        assert tools and all(item["annotations"]["readOnlyHint"] for item in tools)
        denied = handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "catalog_delete", "arguments": {"approved": True}},
            },
            read_only=True,
        )
        assert "error" in denied or denied["result"].get("isError")

    def test_server_announces_discovery_and_host_approval_boundary(self):
        from open_data_products.mcp.server import handle

        result = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})["result"]
        assert "catalog" in result["instructions"].lower()
        assert "approval" in result["instructions"].lower()

    def test_modern_mcp_is_optional_and_keeps_legacy_default(self, capsys):
        from open_data_products.cli import main

        with pytest.raises(SystemExit):
            main(["serve", "--help"])
        assert "--modern" in capsys.readouterr().out
        config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
        assert any(
            "mcp>=2" in entry
            for entry in config["project"]["optional-dependencies"]["mcp"]
        )


def test_sdk_mcp_never_imports_professional_plugin():
    """The SDK MCP implementation must not depend on any professional plugin."""
    import ast
    from open_data_products.mcp import _catalog

    tree = ast.parse(Path(_catalog.__file__).read_text())
    imports = [
        node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    ]
    assert not any(name.startswith("professional_databricks") for name in imports)


def test_community_skill_submission_uses_store_form_only(capsys):
    """The CLI retains discovery and management without a second submission path."""
    from open_data_products.cli import main
    from open_data_products.skill_submission import SkillSubmissionClient

    with pytest.raises(SystemExit):
        main(
            [
                "skills",
                "submit",
                "some-skill",
                "--email",
                "a@example.test",
                "--confirm-rights",
            ]
        )
    with pytest.raises(SystemExit):
        main(
            [
                "skills",
                "submit-version",
                "a" * 32,
                "some-skill",
                "--email",
                "a@example.test",
                "--change-note",
                "Update",
                "--confirm-rights",
            ]
        )
    assert not hasattr(SkillSubmissionClient, "submit")
    assert not hasattr(SkillSubmissionClient, "submit_version")
    with pytest.raises(SystemExit) as help_exit:
        main(["skills", "--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "search" in help_text and "install" in help_text


@pytest.mark.skipif(
    __import__("os").name != "posix",
    reason="Secure storage permissions not yet verified on this platform",
)
def test_storage_cli_status_does_not_initialize_and_init_is_explicit(tmp_path, capsys):
    from open_data_products.cli import main

    path = tmp_path / "private" / "storage.sqlite3"
    assert (
        main(
            [
                "storage",
                "status",
                "--path",
                str(path),
                "--journal-mode",
                "delete",
                "--json",
            ]
        )
        == 0
    )
    assert not path.exists()
    assert (
        main(
            [
                "storage",
                "init",
                "--path",
                str(path),
                "--journal-mode",
                "delete",
                "--json",
            ]
        )
        == 0
    )
    assert path.is_file()
    assert (
        main(
            [
                "storage",
                "status",
                "--path",
                str(path),
                "--journal-mode",
                "delete",
                "--json",
            ]
        )
        == 0
    )


def test_skill_discovery_is_available_to_read_only_mcp_clients():
    from open_data_products.mcp.tools import get_tool

    for name in ("search_skills", "inspect_skill"):
        tool = get_tool(name)
        assert tool is not None
        assert tool["class"] == "safe"
        assert "url" not in tool["inputSchema"]["properties"]
