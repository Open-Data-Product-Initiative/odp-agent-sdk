"""Independent read-only stdio MCP server for vocabulary searches."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

from jsonschema import Draft7Validator
from open_data_products.integrations.config import (
    IntegrationError,
    load_integration_config,
)
from .core import search_concepts
from .cache import CredentialSnapshot
from .sqlite_cache import SQLiteVocabularyCache
from open_data_products.persistence import StorageError
from open_data_products.plugins import open_workspace
from .sparql import search_exact, search_exact_batch

_PROTOCOL = "2024-11-05"
_MAX_LINE = 1024 * 1024
_TERM = {"type": "string", "minLength": 1, "maxLength": 200}
_LANGUAGE = {"type": "string", "pattern": r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$"}
_TOOLS = [
    {
        "name": "ping",
        "description": "Check that the semantics MCP server is running.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "searchExact",
        "description": "Find exact SKOS preferred labels in the configured SPARQL service.",
        "inputSchema": {
            "type": "object",
            "properties": {"term": _TERM, "language": _LANGUAGE},
            "required": ["term"],
            "additionalProperties": False,
        },
    },
    {
        "name": "searchExactBatch",
        "description": "Find exact SKOS preferred labels for up to 20 terms in one SPARQL request.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "terms": {
                    "type": "array",
                    "items": _TERM,
                    "minItems": 1,
                    "maxItems": 20,
                },
                "language": _LANGUAGE,
            },
            "required": ["terms"],
            "additionalProperties": False,
        },
    },
    {
        "name": "searchConcepts",
        "description": "Search the configured vocabulary service for candidate concepts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "term": _TERM,
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["term"],
            "additionalProperties": False,
        },
    },
]


def _exact_profile(profile):
    if not profile.sparql_url:
        raise ValueError("The semantics connection has no SPARQL endpoint")
    return replace(
        profile,
        base_url=profile.sparql_url,
        token_source=profile.sparql_token_source,
        token_env=profile.sparql_token_env,
        keychain_service=profile.sparql_keychain_service,
        keychain_account=profile.sparql_keychain_account,
    )


def _invoke(name, args, profile, cache=None):
    if name == "ping":
        return {"status": "ok"}
    if name == "searchConcepts":
        request_profile = CredentialSnapshot(profile)
        fetch = lambda: search_concepts(
            args["term"],
            profile.base_url,
            limit=args.get("limit", 50),
            profile=request_profile,
        )
        return (
            fetch()
            if cache is None
            else cache.search(
                args["term"],
                request_profile,
                "en",
                "normalized-levenshtein",
                "broad",
                fetch,
                limit=args.get("limit", 50),
            )
        )
    exact_profile = CredentialSnapshot(_exact_profile(profile))
    language = args.get("language", "en")
    if name == "searchExact":
        fetch = lambda: search_exact(args["term"], exact_profile, language=language)
        return (
            fetch()
            if cache is None
            else cache.search(
                args["term"],
                exact_profile,
                language,
                "normalized-levenshtein",
                "exact",
                fetch,
            )
        )
    if cache is None:
        return search_exact_batch(args["terms"], exact_profile, language=language)

    class CacheMiss(Exception):
        pass

    def miss():
        raise CacheMiss()

    with cache.exact_guard(exact_profile):
        found, missing = {}, []
        for term in dict.fromkeys(args["terms"]):
            try:
                found[term] = cache.search(
                    term,
                    exact_profile,
                    language,
                    "normalized-levenshtein",
                    "exact",
                    miss,
                )
            except CacheMiss:
                missing.append(term)
        if missing:
            items = search_exact_batch(missing, exact_profile, language=language).get(
                "results"
            )
            if (
                not isinstance(items, list)
                or len(items) != len(missing)
                or any(
                    not isinstance(item, dict)
                    or item.get("term") != term
                    or not isinstance(item.get("result"), dict)
                    or not isinstance(item["result"].get("candidates"), list)
                    for term, item in zip(missing, items)
                )
            ):
                raise ValueError("Invalid exact batch response")
            for term, item in zip(missing, items):
                value = item["result"]
                found[term] = cache.search(
                    term,
                    exact_profile,
                    language,
                    "normalized-levenshtein",
                    "exact",
                    lambda value=value: value,
                )
        return {
            "results": [{"term": term, "result": found[term]} for term in args["terms"]]
        }


def handle(request, profile, cache=None):
    if (
        not isinstance(request, dict)
        or request.get("jsonrpc") != "2.0"
        or not isinstance(request.get("method"), str)
    ):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request"},
        }
    if "id" not in request:
        return None
    rid, method = request["id"], request["method"]

    def ok(result):
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def err(code, message):
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "error": {"code": code, "message": message},
        }

    params = request.get("params", {})
    if not isinstance(params, dict):
        return err(-32602, "Invalid params")
    if method == "initialize":
        return ok(
            {
                "protocolVersion": _PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "open-data-products-semantics",
                    "version": "0.1.0",
                },
            }
        )
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": _TOOLS})
    if method != "tools/call":
        return err(-32601, "Method not found")
    tool = next((t for t in _TOOLS if t["name"] == params.get("name")), None)
    if tool is None:
        return err(-32601, "Unknown tool")
    args = params.get("arguments", {})
    if next(Draft7Validator(tool["inputSchema"]).iter_errors(args), None):
        return ok(
            {
                "content": [{"type": "text", "text": "Invalid tool arguments"}],
                "isError": True,
            }
        )
    try:
        value = _invoke(tool["name"], args, profile, cache)
    except (ValueError, IntegrationError):
        return ok(
            {
                "content": [
                    {
                        "type": "text",
                        "text": "Vocabulary search failed; check the configured connection.",
                    }
                ],
                "isError": True,
            }
        )
    return ok(
        {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
    )


def serve(profile, stdin=sys.stdin, stdout=sys.stdout, cache=None):
    """Serve bounded JSON-RPC requests over stdio with a workspace cache."""
    if cache is None:
        cache = SQLiteVocabularyCache.from_workspace(open_workspace("."))
    while True:
        line = stdin.readline(_MAX_LINE + 1)
        if not line:
            break
        if len(line) > _MAX_LINE:
            while line and not line.endswith("\n"):
                line = stdin.readline(_MAX_LINE + 1)
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Request too large"},
            }
        else:
            try:
                response = handle(json.loads(line), profile, cache)
            except (ValueError, RecursionError):
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Run the Semantics MCP server over stdio"
    )
    parser.add_argument("--config", default="connections.yaml")
    parser.add_argument("--connection")
    parser.add_argument("--cache-workspace", default=".")
    args = parser.parse_args()
    try:
        profile = load_integration_config(args.config).select(args.connection)
        if profile.platform != "semantics":
            raise ValueError("Selected connection is not a semantics connection")
        cache = SQLiteVocabularyCache.from_workspace(
            open_workspace(
                args.cache_workspace,
                connections_file=Path(args.config).expanduser().resolve(),
            )
        )
        return serve(profile, cache=cache)
    except (ValueError, IntegrationError, StorageError) as exc:
        print("semantics MCP: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
