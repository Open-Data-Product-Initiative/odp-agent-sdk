"""Optional MCP SDK-backed stdio transport for current protocol revisions."""

import asyncio
import json

from .. import __version__
from .server import INSTRUCTIONS, MAX_REQUEST_CHARS, MAX_RESPONSE_CHARS, handle


def serve_modern(*, read_only=False):
    """Run the optional modern and legacy MCP transports over stdio."""
    from importlib import metadata

    try:
        version = metadata.version("mcp")
        if int(version.split(".")[0]) < 2:
            raise ValueError("MCP SDK 2 is required")
    except (metadata.PackageNotFoundError, ValueError):
        raise RuntimeError(
            "Modern MCP requires MCP SDK 2 and Python 3.11+: "
            "pip install 'open-data-products[mcp]'"
        ) from None
    try:
        from mcp import types
        from mcp.server.lowlevel import Server
        from mcp.server.stdio import stdio_server
    except ImportError:
        raise RuntimeError(
            "Modern MCP requires Python 3.11+ and the optional package: "
            "pip install 'open-data-products[mcp]'"
        ) from None

    async def run():
        lock = asyncio.Lock()

        async def list_tools(_context, _params):
            response = handle(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, read_only=read_only
            )
            return types.ListToolsResult.model_validate(response["result"])

        async def call_tool(_context, params):
            arguments = params.arguments if params.arguments is not None else {}
            if len(json.dumps(arguments)) > MAX_REQUEST_CHARS:
                result = {
                    "content": [
                        {"type": "text", "text": "Tool arguments exceed size limit"}
                    ],
                    "isError": True,
                }
            else:
                request = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": params.name, "arguments": arguments},
                }
                async with lock:
                    response = handle(request, read_only=read_only)
                result = response.get("result")
                if result is None:
                    result = {
                        "content": [
                            {"type": "text", "text": "Unknown or unavailable tool"}
                        ],
                        "isError": True,
                    }
                if len(json.dumps(result)) > MAX_RESPONSE_CHARS:
                    result = {
                        "content": [
                            {
                                "type": "text",
                                "text": "Response exceeds size limit; a write may have succeeded. Inspect the destination before retrying.",
                            }
                        ],
                        "isError": True,
                    }
            return types.CallToolResult.model_validate(result)

        server = Server(
            "open-data-products",
            version=__version__,
            instructions=INSTRUCTIONS,
            on_list_tools=list_tools,
            on_call_tool=call_tool,
        )
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    asyncio.run(run())
    return 0
