"""Functional tests for the stdio MCP JSON-RPC handler surface."""

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from open_data_products.mcp.server import handle

pytestmark = pytest.mark.functional

REPO_ROOT = Path(__file__).resolve().parents[1]
ODPS_PRODUCT = (
    REPO_ROOT / "examples" / "apps" / "pricing_402_builder" / "priced_product.yaml"
)
ODPS_V42_PRODUCT = REPO_ROOT / "tests" / "fixtures" / "odps_v42_profiles.yaml"
ODPG_GRAPH = REPO_ROOT / "open_data_products" / "odpg" / "data" / "graph" / "graph.yaml"
RECIPE_CONFIG = REPO_ROOT / "examples" / "recipes" / "config" / "recipes.config.yaml"
DATA_CONTRACT_CORPUS = (
    REPO_ROOT / "tests" / "fixtures" / "external_contract_sources" / "datacontract-cli"
)


def _call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": name,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert response is not None
    assert "error" not in response
    result = response["result"]
    assert result.get("isError") is not True
    assert result["content"][0]["type"] == "text"
    assert result["content"][0]["text"]
    return result


def test_mcp_initialize_and_list_tools() -> None:
    initialize = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert initialize is not None
    assert initialize["result"]["serverInfo"]["name"] == "open-data-products"

    listed = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert listed is not None
    tool_names = {tool["name"] for tool in listed["result"]["tools"]}
    assert tool_names >= {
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
        "discover_contract_portfolio",
    }


def test_mcp_discover_contract_portfolio_requires_approval(tmp_path: Path) -> None:
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    (contracts / "orders.yaml").write_text(
        "apiVersion: v3.2.0\nkind: DataContract\nid: orders\nmodels: {}\n",
        encoding="utf-8",
    )
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": "discovery",
            "method": "tools/call",
            "params": {
                "name": "discover_contract_portfolio",
                "arguments": {
                    "directory": str(contracts),
                    "output": str(tmp_path / "out"),
                },
            },
        }
    )

    assert response is not None
    assert response["result"]["isError"] is True


def test_mcp_discover_contract_portfolio_returns_full_intelligence_metadata(
    tmp_path: Path,
) -> None:
    result = _call_tool(
        "discover_contract_portfolio",
        {
            "directory": str(DATA_CONTRACT_CORPUS),
            "output": str(tmp_path / "out"),
            "approved": True,
        },
    )
    payload = json.loads(result["content"][0]["text"])

    assert payload["intelligence_summary"]["contracts_analyzed"] == 146
    assert payload["interface_analysis"]["interface_type_count"] == 28
    assert payload["interface_analysis"]["contracts_with_one_interface"] == 99
    assert payload["interface_analysis"]["contracts_with_multiple_interfaces"] == 3
    assert len(payload["inventory"]) == 146
    assert len(payload["intelligence_findings"]) == 644
    assert {item["opportunity_type"] for item in payload["candidates"]} == {
        "standalone_product_candidate",
        "boundary_proposal",
        "rationalisation_opportunity",
    }
    assert len(payload["unclassified_contracts"]) == 134
    assert '"document":' not in result["content"][0]["text"]
    assert str(DATA_CONTRACT_CORPUS) not in result["content"][0]["text"]


def test_mcp_manifest_is_json_serializable_and_preserves_tool_contracts() -> None:
    from open_data_products.mcp.manifest import generate_agent_manifest
    from open_data_products.mcp.tools import TOOLS

    manifest = generate_agent_manifest()
    json.dumps(manifest)

    manifest_tools = manifest["tools"]
    assert [tool["name"] for tool in manifest_tools] == [tool["name"] for tool in TOOLS]
    classes = {tool["name"]: tool["class"] for tool in manifest_tools}
    assert classes["init_starter_recipe"] == "state-changing"
    assert classes["build_portfolio"] == "state-changing"
    assert classes["discover_contract_portfolio"] == "state-changing"
    assert classes["wrap_dcat_resource"] == "state-changing"
    assert classes["wrap_dprod_resource"] == "state-changing"
    assert classes["export_dprod"] == "state-changing"
    assert classes["create_implementation_handover"] == "state-changing"
    assert classes["create_business_odps_draft"] == "state-changing"
    assert classes["create_jira_issue"] == "state-changing"
    assert classes["deliver_jira_handover"] == "state-changing"
    assert all(
        tool_class == "safe"
        for tool_name, tool_class in classes.items()
        if tool_name
        not in {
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
            "catalog_create_version",
            "catalog_apply_batch",
            "catalog_import_contract",
            "catalog_export_contract",
            "catalog_delete",
            "refresh_portfolio",
            "sync_portfolio",
            "render_portfolio",
            "localize_portfolio",
        }
    )
    assert classes["catalog_delete"] == "destructive"
    assert all("handler" not in tool for tool in manifest_tools)
    assert all(tool["inputSchema"]["type"] == "object" for tool in manifest_tools)
    assert {tool["name"] for tool in manifest_tools} >= {
        "validate_document",
        "generate_product_contract_report",
        "extract_data_contract_schema",
        "plan_recipe_run",
    }


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("validate_document", {"path": str(ODPS_PRODUCT)}),
        ("explain_document", {"path": str(ODPS_PRODUCT)}),
        ("resolve_references", {"path": str(ODPG_GRAPH), "limit": 2}),
        ("list_resources", {}),
        ("get_resource", {"id": "odpv.terms"}),
        ("get_config", {"domain": "generation"}),
        ("get_config", {"domain": "recipes", "path": str(RECIPE_CONFIG)}),
        ("validate_config", {"domain": "generation"}),
        ("validate_config", {"domain": "recipes", "path": str(RECIPE_CONFIG)}),
        ("list_recipes", {"config_path": str(RECIPE_CONFIG)}),
        ("list_starter_recipes", {}),
        ("check_starter_catalog", {}),
        ("explain_recipe", {"identifier": "build-data-product-portfolio"}),
        ("validate_recipe", {"config_path": str(RECIPE_CONFIG)}),
        ("plan_recipe_run", {"config_path": str(RECIPE_CONFIG)}),
        ("search_recipe_guidance", {"query": "localization", "limit": 1}),
        ("load_summary", {"path": str(ODPS_PRODUCT)}),
        ("catalog_artifacts", {}),
        ("search_terms", {"query": "data product", "limit": 1}),
        ("resolve_vocabulary_term", {"query": "reusable data asset"}),
        ("explain_vocabulary_term", {"term": "DataProduct"}),
        (
            "check_vocabulary_relationship",
            {"source": "DataProduct", "verb": "supports", "target": "UseCase"},
        ),
        ("vocabulary_term_context", {"term": "DataProduct"}),
        ("search_objects", {"query": "business objective", "limit": 1}),
        ("search_graph_objects", {"query": "data product", "limit": 1}),
        ("summarize_graph", {"path": str(ODPG_GRAPH)}),
        (
            "traverse_graph",
            {"path": str(ODPG_GRAPH), "start": "AGENT-AVIATION-001", "depth": 1},
        ),
        ("analyze_graph", {"path": str(ODPG_GRAPH)}),
        (
            "agent_context",
            {"path": str(ODPG_GRAPH), "node": "AGENT-AVIATION-001", "depth": 1},
        ),
    ],
)
def test_mcp_tool_calls_work_functionally(
    tool_name: str, arguments: Dict[str, Any]
) -> None:
    _call_tool(tool_name, arguments)


def test_mcp_supports_odps_v42_validation_references_and_resources() -> None:
    validation = json.loads(
        _call_tool("validate_document", {"path": str(ODPS_V42_PRODUCT)})["content"][0][
            "text"
        ]
    )
    assert validation["valid"] is True
    assert validation["version"] == "4.2"

    explanation = _call_tool("explain_document", {"path": str(ODPS_V42_PRODUCT)})[
        "content"
    ][0]["text"]
    assert "ODPS version: 4.2" in explanation

    references = json.loads(
        _call_tool("resolve_references", {"path": str(ODPS_V42_PRODUCT), "limit": 20})[
            "content"
        ][0]["text"]
    )
    assert {reference["ref_type"] for reference in references["refs"]} >= {
        "contract-profile",
        "contract-binding",
    }

    resource = json.loads(
        _call_tool("get_resource", {"id": "odps.v4.2.schema.yaml"})["content"][0][
            "text"
        ]
    )
    assert resource["id"] == "odps.v4.2.schema.yaml"


def test_mcp_build_portfolio_requires_approval() -> None:
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": "build-portfolio-unapproved",
            "method": "tools/call",
            "params": {
                "name": "build_portfolio",
                "arguments": {"workspace": "generated/portfolio", "approved": False},
            },
        }
    )

    assert response is not None
    assert response["result"]["isError"] is True
    payload = json.loads(response["result"]["content"][0]["text"])
    assert "approved" in payload["message"]


def test_mcp_build_portfolio_invokes_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from open_data_products import generation, portfolio

    observed: Dict[str, Any] = {}

    def fake_build_portfolio(workspace: str, **kwargs: Any) -> Dict[str, Any]:
        observed["workspace"] = workspace
        observed.update(kwargs)
        return {"kind": "PortfolioBuild", "workspace": workspace, "valid": True}

    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: "client"
    )
    monkeypatch.setattr(portfolio, "build_portfolio", fake_build_portfolio)

    workspace = tmp_path / "portfolio"
    result = _call_tool(
        "build_portfolio",
        {
            "workspace": str(workspace),
            "objectives": "sources/objectives",
            "use_cases": "sources/use-cases",
            "signals": "sources/signals",
            "products": "sources/products",
            "title": "MCP Portfolio",
            "model": "test-model",
            "context_format": "gcf",
            "approved": True,
        },
    )

    payload = json.loads(result["content"][0]["text"])
    assert payload["kind"] == "PortfolioBuild"
    assert payload["workspace_id"] == "portfolio"
    assert payload["valid"] is True
    assert payload["source_generation_complete"] is True
    assert payload["pending_sources"] == {}
    assert str(workspace) not in result["content"][0]["text"]
    assert observed["workspace"] == str(workspace)
    assert observed["client"] == "client"
    assert observed["model"] == "test-model"
    assert observed["context_format"] == "gcf"
    assert observed["title"] == "MCP Portfolio"


def test_mcp_build_portfolio_reports_pending_sources_from_failed_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from open_data_products import generation
    from tests.test_portfolio import fake_portfolio_client, write_source_lanes

    def unavailable_provider(prompt: str, model: str) -> str:
        if prompt.startswith("# Generate ODPC Business Objective"):
            raise RuntimeError("provider unavailable")
        if prompt.startswith("# Infer ODPG Edges"):
            return "edges:\n- from: UC-RETENTION\n  to: PR-CUSTOMER\n  type: uses\n  confidence: high\n"
        return fake_portfolio_client(prompt, model)

    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: unavailable_provider
    )
    sources = tmp_path / "sources"
    write_source_lanes(sources)
    workspace = tmp_path / "portfolio"
    result = _call_tool(
        "build_portfolio",
        {
            "workspace": str(workspace),
            "objectives": str(sources / "objectives"),
            "use_cases": str(sources / "use-cases"),
            "signals": str(sources / "signals"),
            "products": str(sources / "products"),
            "model": "test-model",
            "approved": True,
        },
    )
    payload = json.loads(result["content"][0]["text"])
    assert payload["source_generation_complete"] is False
    assert len(payload["pending_sources"]["objectives"]) == 1
    assert payload["pending_sources"]["objectives"][0].startswith("source-")
    assert "provider unavailable" in " ".join(payload["warnings"])
    assert str(sources) not in result["content"][0]["text"]


def test_mcp_load_summary_exposes_context_sidecar_references(tmp_path: Path) -> None:
    graph = tmp_path / "graph.yaml"
    graph.write_text("schema: odpg\nkind: Graph\n", encoding="utf-8")
    graph.with_suffix(".gcf").write_text("@0 Graph|x", encoding="utf-8")

    result = _call_tool("load_summary", {"path": str(graph)})
    payload = json.loads(result["content"][0]["text"])

    assert payload["context_artifacts"][0]["format"] == "gcf"
    assert payload["context_artifacts"][0]["path"] == str(graph.with_suffix(".gcf"))
    assert "content" not in result["content"][0]["text"]


def test_mcp_recipe_plan_uses_default_recipe_from_config() -> None:
    result = _call_tool("plan_recipe_run", {"config_path": str(RECIPE_CONFIG)})
    payload = json.loads(result["content"][0]["text"])

    assert payload["mode"] == "dry-run"
    assert payload["canRun"] is True
    assert payload["recipe"]["id"] == "RCP-CI-VALIDATE-001"
    assert payload["recipeSelection"] == {
        "source": "config-default",
        "path": "workflows/ci-validate-catalog.yaml",
        "defaultRecipe": "workflows/ci-validate-catalog.yaml",
    }


def test_mcp_init_starter_recipe_creates_workspace(tmp_path: Path) -> None:
    output = tmp_path / "portfolio-recipe"

    result = _call_tool(
        "init_starter_recipe",
        {
            "identifier": "build-data-product-portfolio",
            "output": str(output),
        },
    )
    payload = json.loads(result["content"][0]["text"])

    assert payload["mode"] == "init"
    assert payload["starter"]["id"] == "RCP-SDK-PORTFOLIO-BUILD"
    assert (output / "recipe.yaml").is_file()
    assert (output / "README.md").is_file()
    assert (output / "AGENTS.md").is_file()


def test_mcp_init_starter_recipe_can_generate_values_files(tmp_path: Path) -> None:
    output = tmp_path / "portfolio-template"

    result = _call_tool(
        "init_starter_recipe",
        {
            "identifier": "build-data-product-portfolio",
            "output": str(output),
            "parameterized": True,
        },
    )
    payload = json.loads(result["content"][0]["text"])

    assert payload["parameterized"] is True
    assert (output / "recipe.values.yaml").is_file()
    assert (output / "values.schema.yaml").is_file()


def test_mcp_explain_recipe_returns_starter_details() -> None:
    result = _call_tool(
        "explain_recipe",
        {"identifier": "build-data-product-portfolio"},
    )
    payload = json.loads(result["content"][0]["text"])

    assert payload["mode"] == "explain"
    assert payload["source"] == "starters"
    assert payload["valid"] is True
    assert payload["starter"]["id"] == "RCP-SDK-PORTFOLIO-BUILD"
    assert payload["steps"][0]["command"] == "portfolio.build"


def test_mcp_unknown_tool_returns_json_rpc_error() -> None:
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": "missing",
            "method": "tools/call",
            "params": {"name": "missing_tool", "arguments": {}},
        }
    )

    assert response is not None
    assert response["error"]["code"] == -32601


def test_mcp_contract_tools_work_functionally(tmp_path: Path) -> None:
    product = tmp_path / "product.yaml"
    contract = tmp_path / "orders.contract.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Orders
  productID: orders
  visibility: public
  status: production
  type: dataset
  datasets:
    orders:
      fields:
        order_id:
          type: string
  contract:
    type: DCS
    spec:
      name: Orders
      models:
        orders:
          fields:
            order_id:
              type: string
              required: true
""",
        encoding="utf-8",
    )
    contract.write_text(
        """
name: Orders
models:
  orders:
    fields:
      order_id:
        type: string
        required: true
""",
        encoding="utf-8",
    )

    for tool_name, arguments in [
        ("resolve_product_contracts", {"path": str(product)}),
        ("validate_product_contracts", {"path": str(product)}),
        (
            "check_product_contract_alignment",
            {"path": str(product), "contract": str(contract)},
        ),
        ("generate_product_contract_report", {"path": str(product)}),
        ("summarize_product_contract_risks", {"path": str(product)}),
        ("validate_data_contract", {"contract": str(contract)}),
        ("summarize_data_contract", {"contract": str(contract)}),
        ("extract_data_contract_schema", {"contract": str(contract)}),
    ]:
        _call_tool(tool_name, arguments)
