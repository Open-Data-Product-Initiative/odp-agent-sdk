"""MCP protocol and input security regression tests."""

import io
import json

from open_data_products.mcp.server import handle, serve


def request(method, params=None):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def test_ping_and_notification_do_not_dispatch_tool():
    assert handle(request("ping"))["result"] == {}
    assert handle({"jsonrpc": "2.0", "method": "tools/list"}) is None
    assert (
        handle(
            {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {"name": "list_resources"},
            }
        )
        is None
    )


def test_malformed_requests_do_not_stop_stdio_server():
    source = io.StringIO('[]\n{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
    output = io.StringIO()
    assert serve(source, output) == 0
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert messages[0]["error"]["code"] == -32600
    assert messages[1]["result"] == {}


def test_tool_schema_rejects_unexpected_and_wrong_type_arguments():
    for args in ({"unexpected": "value"}, {"limit": "wrong"}):
        name = "list_resources" if "unexpected" in args else "catalog_list"
        response = handle(request("tools/call", {"name": name, "arguments": args}))
        assert response["result"]["isError"] is True


def test_json_rpc_invalid_version_and_id_types():
    for bad in (
        {"id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": {}, "method": "ping"},
    ):
        assert handle(bad)["error"]["code"] == -32600


def test_stdio_rejects_oversized_request_and_continues(monkeypatch):
    from open_data_products.mcp import server

    monkeypatch.setattr(server, "MAX_REQUEST_CHARS", 80)
    source = io.StringIO("x" * 100 + '\n{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
    output = io.StringIO()
    serve(source, output)
    messages = [json.loads(line) for line in output.getvalue().splitlines()]
    assert messages[0]["error"]["code"] == -32600
    assert messages[1]["result"] == {}


def test_handler_exception_redacts_credentials_and_local_paths(monkeypatch, tmp_path):
    from open_data_products.mcp import server

    secret = "artificial-example-secret"
    monkeypatch.setenv("TEST_PROVIDER_TOKEN", secret)
    path = str(tmp_path / "private.yaml")
    monkeypatch.setattr(
        server,
        "get_tool",
        lambda name: {
            "class": "safe",
            "inputSchema": {"type": "object"},
            "handler": lambda args: (_ for _ in ()).throw(
                ValueError(path + " " + secret)
            ),
        },
    )
    response = handle(
        request("tools/call", {"name": "test", "arguments": {"input": path}})
    )
    serialized = json.dumps(response)
    assert path not in serialized and secret not in serialized
    assert response["result"]["isError"]


def test_read_only_real_stdio_client():
    import asyncio
    import sys
    import pytest
    from importlib import metadata

    pytest.importorskip("mcp")
    if int(metadata.version("mcp").split(".")[0]) >= 2:
        pytest.skip("Legacy client test uses the MCP SDK 1 API")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.shared.exceptions import McpError

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "open_data_products.cli", "serve", "--read-only"],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert initialized.serverInfo.name == "open-data-products"
                await session.send_ping()
                listing = await session.list_tools()
                names = {tool.name for tool in listing.tools}
                assert "list_resources" in names and "catalog_delete" not in names
                result = await session.call_tool("list_resources", {})
                assert not result.isError and result.content
                with pytest.raises(McpError, match="unavailable tool"):
                    await session.call_tool("catalog_delete", {})

    asyncio.run(run())


def test_modern_stdio_client_when_optional_sdk_is_installed():
    import asyncio
    import sys
    from importlib import metadata
    import pytest

    try:
        version = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        pytest.skip("Optional modern MCP SDK is not installed")
    if int(version.split(".")[0]) < 2:
        pytest.skip("Modern transport requires MCP SDK 2")
    from mcp import Client, StdioServerParameters

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "open_data_products.cli", "serve", "--modern", "--read-only"],
        )
        async with Client(params, mode="auto") as client:
            assert client.protocol_version == "2026-07-28"
            listing = await client.list_tools()
            names = {tool.name for tool in listing.tools}
            assert "list_resources" in names and "catalog_delete" not in names
            assert not (await client.call_tool("list_resources", {})).is_error
            assert (await client.call_tool("catalog_delete", {})).is_error
            assert (
                await client.call_tool("list_resources", {"unexpected": 1})
            ).is_error

    asyncio.run(run())


def test_modern_transport_explains_unsupported_sdk(monkeypatch):
    import pytest
    from importlib import metadata
    from open_data_products.mcp import _modern

    monkeypatch.setattr(metadata, "version", lambda name: "1.29.0")
    with pytest.raises(RuntimeError, match="MCP SDK 2"):
        _modern.serve_modern()


def test_modern_stdio_write_when_optional_sdk_is_installed(tmp_path):
    import asyncio
    import sys
    from importlib import metadata
    import pytest

    try:
        version = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        pytest.skip("Optional modern MCP SDK is not installed")
    if int(version.split(".")[0]) < 2:
        pytest.skip("Modern transport requires MCP SDK 2")
    from mcp import Client, StdioServerParameters

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "open_data_products.cli", "serve", "--modern"],
        )
        async with Client(params, mode="auto") as client:
            listing = await client.list_tools()
            init = next(
                tool for tool in listing.tools if tool.name == "init_starter_recipe"
            )
            assert init.annotations.read_only_hint is False
            result = await client.call_tool(
                "init_starter_recipe",
                {
                    "identifier": "build-data-product-portfolio",
                    "output": str(tmp_path / "workspace"),
                },
            )
            assert not result.is_error
            assert (tmp_path / "workspace" / "recipe.yaml").is_file()

    asyncio.run(run())
