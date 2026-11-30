"""Opt-in, read-only MCP check against an Ontos workspace."""

import json
import os

import pytest

from open_data_products.mcp.server import handle


def test_live_mcp_ontos_list():
    if os.environ.get("ODPS_ONTOS_LIVE_READ_TEST") != "1":
        pytest.skip("Set ODPS_ONTOS_LIVE_READ_TEST=1 for live Ontos reads")
    config, connection = os.environ.get("ODPS_ONTOS_CONFIG"), os.environ.get(
        "ODPS_ONTOS_CONNECTION"
    )
    if not config or not connection:
        pytest.fail("Set ODPS_ONTOS_CONFIG and ODPS_ONTOS_CONNECTION")
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "catalog_list",
                "arguments": {"config": config, "connection": connection},
            },
        }
    )["result"]
    assert not result.get("isError"), result
    assert isinstance(json.loads(result["content"][0]["text"]), dict)
