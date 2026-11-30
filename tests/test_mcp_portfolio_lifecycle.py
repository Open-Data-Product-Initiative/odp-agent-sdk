"""MCP portfolio lifecycle authorization and response tests."""

import json
from pathlib import Path

import pytest

from open_data_products.mcp.server import handle


def call(name, **arguments):
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )["result"]
    return response, json.loads(response["content"][0]["text"])


@pytest.mark.parametrize(
    "name",
    ["refresh_portfolio", "sync_portfolio", "render_portfolio", "localize_portfolio"],
)
def test_portfolio_writes_require_approval_before_workspace_or_provider(
    monkeypatch, tmp_path, name
):
    from open_data_products import generation, portfolio

    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kw: pytest.fail("model setup must not occur"),
    )
    monkeypatch.setattr(
        portfolio, name, lambda *a, **kw: pytest.fail("workspace must not change")
    )
    args = {"workspace": str(tmp_path / "missing"), "approved": False}
    if name == "localize_portfolio":
        args["languages"] = ["fi"]
    envelope, payload = call(name, **args)
    assert envelope["isError"] is True and "approved" in payload["message"]


def test_portfolio_refresh_retries_pending_sources_and_reports_recovery(
    tmp_path, monkeypatch
):
    from open_data_products import generation, portfolio
    from tests.test_portfolio import fake_portfolio_client, write_source_lanes

    sources = tmp_path / "sources"
    write_source_lanes(sources)
    workspace = tmp_path / "workspace"
    portfolio.build_portfolio(
        workspace,
        objectives=sources / "objectives",
        use_cases=sources / "use-cases",
        signals=sources / "signals",
        products=sources / "products",
        client=fake_portfolio_client,
        model="test-model",
    )
    objective = sources / "objectives" / "retention-objective.md"
    objective.write_text(objective.read_text() + "\nChanged business objective.\n")

    def failing(prompt, model):
        if prompt.startswith("# Generate ODPC Business Objective"):
            raise RuntimeError("provider unavailable")
        return fake_portfolio_client(prompt, model)

    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: failing
    )
    response, failed = call(
        "refresh_portfolio", workspace=str(workspace), model="test-model", approved=True
    )
    assert not response.get("isError") and failed["source_generation_complete"] is False
    assert len(failed["pending_sources"]["objectives"]) == 1
    assert str(tmp_path) not in json.dumps(failed)
    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: fake_portfolio_client
    )
    response, recovered = call(
        "refresh_portfolio", workspace=str(workspace), model="test-model", approved=True
    )
    assert (
        not response.get("isError") and recovered["source_generation_complete"] is True
    )
    assert recovered["pending_sources"] == {}
    for name in ("explain_portfolio", "sync_portfolio", "render_portfolio"):
        arguments = {"workspace": str(workspace)}
        if name != "explain_portfolio":
            arguments["approved"] = True
        response, summary = call(name, **arguments)
        assert not response.get("isError")
        assert summary["workspace_id"] == "workspace"
        assert str(tmp_path) not in json.dumps(summary)


def test_portfolio_sync_render_explain_and_localize_dispatch(monkeypatch, tmp_path):
    from open_data_products import generation, portfolio

    workspace = str(tmp_path / "workspace")
    calls = []
    monkeypatch.setattr(
        portfolio,
        "sync_portfolio",
        lambda path: calls.append("sync")
        or {
            "spec": "portfolio",
            "kind": "PortfolioSync",
            "valid": True,
            "created": [path + "/x"],
            "warnings": [],
        },
    )
    monkeypatch.setattr(
        portfolio,
        "render_portfolio",
        lambda path: calls.append("render")
        or {
            "spec": "portfolio",
            "kind": "PortfolioRender",
            "valid": True,
            "warnings": [],
        },
    )
    monkeypatch.setattr(
        portfolio,
        "explain_portfolio",
        lambda path: calls.append("explain")
        or {
            "spec": "portfolio",
            "kind": "PortfolioExplain",
            "valid": True,
            "productSpecCount": 2,
            "workspace": path,
            "warnings": [],
        },
    )
    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: "client"
    )
    monkeypatch.setattr(
        portfolio,
        "localize_portfolio",
        lambda path, **kw: calls.append(("localize", kw["languages"], kw["client"]))
        or {
            "spec": "portfolio",
            "kind": "PortfolioLocalize",
            "valid": True,
            "languages": kw["languages"],
            "warnings": [],
        },
    )
    for name in (
        "sync_portfolio",
        "render_portfolio",
        "explain_portfolio",
        "localize_portfolio",
    ):
        args = {"workspace": workspace}
        if name != "explain_portfolio":
            args["approved"] = True
        if name == "localize_portfolio":
            args["languages"] = ["fi"]
        result, payload = call(name, **args)
        assert not result.get("isError") and payload["valid"] is True
        assert str(tmp_path) not in json.dumps(payload)
    assert calls == ["sync", "render", "explain", ("localize", ["fi"], "client")]


def test_portfolio_refresh_rejects_nonboolean_all_sources_before_provider(
    monkeypatch, tmp_path
):
    from open_data_products import generation

    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kw: pytest.fail("provider setup must not occur"),
    )
    result, payload = call(
        "refresh_portfolio", workspace=str(tmp_path), approved=True, all_sources="false"
    )
    assert result["isError"] is True and "boolean" in payload["message"]


def test_portfolio_explain_reports_validation_without_leaking_product_paths(
    monkeypatch, tmp_path
):
    from open_data_products import portfolio

    monkeypatch.setattr(
        portfolio,
        "explain_portfolio",
        lambda path: {
            "spec": "portfolio",
            "kind": "PortfolioExplain",
            "valid": False,
            "validationResults": {
                "catalog": {"valid": True},
                "graph": {"valid": False},
                "products": [{"valid": False, "path": str(tmp_path / "private.yaml")}],
            },
            "warnings": [],
        },
    )
    result, payload = call("explain_portfolio", workspace=str(tmp_path / "workspace"))
    assert not result.get("isError") and payload["valid"] is False
    assert payload["validation"] == {
        "catalog": True,
        "graph": False,
        "products": {"total": 1, "invalid": 1},
    }
    assert str(tmp_path) not in json.dumps(payload)
