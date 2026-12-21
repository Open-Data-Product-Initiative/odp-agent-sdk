"""Independent semantics MCP protocol and search tests."""

import io
import json
from open_data_products.integrations.config import ConnectionProfile
from unittest.mock import patch

from open_data_products_semantics import mcp, sparql


def profile():
    return ConnectionProfile(
        name="test",
        platform="semantics",
        base_url="https://example.test/api",
        sparql_url="https://example.test/sparql",
        token_source="none",
        token_env="",
        timeout_seconds=1,
    )


def call(name, args):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": args},
    }


def test_server_lists_tools_and_validates_arguments():
    p = profile()
    tools = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, p)[
        "result"
    ]["tools"]
    assert {t["name"] for t in tools} == {
        "ping",
        "searchExact",
        "searchExactBatch",
        "searchConcepts",
    }
    assert mcp.handle(call("searchExactBatch", {"terms": []}), p)["result"]["isError"]
    assert not mcp.handle(call("ping", {}), p)["result"].get("isError", False)
    assert (
        mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, p) is None
    )


def test_broad_search_uses_only_configured_connection():
    p = profile()
    with patch.object(
        mcp, "search_concepts", return_value={"candidates": []}
    ) as search:
        result = mcp.handle(call("searchConcepts", {"term": "wind"}), p)
    assert not result["result"].get("isError", False)
    assert search.call_args.args[:2] == ("wind", p.base_url)
    assert mcp.handle(
        call("searchConcepts", {"term": "wind", "endpoint": "https://other.test"}), p
    )["result"]["isError"]


def test_exact_batch_is_one_request_with_per_term_results():
    from open_data_products.integrations.config import ConnectionProfile

    p = ConnectionProfile(
        name="x",
        platform="semantics",
        base_url="https://example.test/sparql",
        token_env="",
        token_source="none",
    )
    rows = [
        {
            "label": {"value": "tuuli"},
            "uri": {"value": "https://example.test/wind"},
            "graph": {"value": "https://example.test/g"},
        }
    ]
    body = json.dumps({"results": {"bindings": rows}}).encode()
    response = io.BytesIO(body)

    class Opener:
        def open(self, request, timeout):
            assert "VALUES" in request.full_url
            return response

    with patch.object(
        sparql.urllib.request, "build_opener", return_value=Opener()
    ) as opener:
        result = sparql.search_exact_batch(["tuuli", "sade"], p, language="fi")
    assert opener.call_count == 1
    assert (
        result["results"][0]["result"]["candidates"][0]["uri"]
        == "https://example.test/wind"
    )
    assert result["results"][1]["result"]["candidates"] == []
    assert result["results"][1]["result"]["truncated"] is False


def test_mcp_search_failure_is_not_empty_success():
    with patch.object(mcp, "search_exact_batch", side_effect=ValueError("secret")):
        response = mcp.handle(call("searchExactBatch", {"terms": ["a"]}), profile())
    assert response["result"]["isError"]
    assert "secret" not in str(response)
