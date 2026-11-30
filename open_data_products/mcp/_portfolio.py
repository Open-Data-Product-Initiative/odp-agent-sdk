"""MCP access to portfolio workspace lifecycle operations."""

from pathlib import Path

from ._handover import _guard
from ._response import json_envelope


def _require_approval(args):
    if args.get("approved") is not True:
        raise ValueError("approved must be true before changing a portfolio workspace")


def _settings(args):
    from ..generation import create_generation_client, resolve_generation_settings

    settings = resolve_generation_settings(
        config_path=args.get("config_path"),
        provider=args.get("provider"),
        model=args.get("model"),
        ollama_url=args.get("ollama_url"),
        prompt_dir=args.get("prompt_dir"),
    )
    return settings, create_generation_client(settings)


def _safe_summary(result, workspace):
    keys = (
        "spec",
        "kind",
        "valid",
        "businessObjectiveCount",
        "useCaseCount",
        "signalCount",
        "productReferenceCount",
        "productSpecCount",
        "graphNodeCount",
        "graphEdgeCount",
        "versionCount",
        "hasExecutiveSummary",
        "priorityItemCount",
        "swotItemCount",
        "leadershipDecisionCount",
        "evidenceGapCount",
        "languages",
        "defaultLanguage",
        "artifactCounts",
    )
    summary = {key: result[key] for key in keys if key in result}
    summary["workspace_id"] = Path(workspace).name or "portfolio"
    summary["warning_count"] = len(result.get("warnings", []))
    validation = result.get("validationResults")
    if isinstance(validation, dict):
        checks = {}
        for name in ("catalog", "graph", "executiveSummary"):
            check = validation.get(name)
            if isinstance(check, dict) and isinstance(check.get("valid"), bool):
                checks[name] = check["valid"]
        products = validation.get("products")
        if isinstance(products, list):
            checks["products"] = {
                "total": len(products),
                "invalid": sum(
                    1
                    for product in products
                    if not isinstance(product, dict) or product.get("valid") is not True
                ),
            }
        summary["validation"] = checks
    if "created" in result:
        summary["write_counts"] = {
            key: len(result.get(key, [])) for key in ("created", "updated", "unchanged")
        }
    return summary


def _refresh(args):
    _require_approval(args)
    if "all_sources" in args and not isinstance(args["all_sources"], bool):
        raise ValueError("all_sources must be a boolean")
    from ..portfolio import refresh_portfolio
    from .tools import _portfolio_build_summary

    settings, client = _settings(args)
    result = refresh_portfolio(
        args["workspace"],
        objectives=args.get("objectives"),
        use_cases=args.get("use_cases"),
        signals=args.get("signals"),
        products=args.get("products"),
        title=args.get("title"),
        client=client,
        model=settings.model,
        all_sources=args.get("all_sources", False),
        context_format=args.get("context_format", "markdown"),
        source_budget=settings.portfolio_source_budget,
        source_privacy=settings.portfolio_privacy,
    )
    return json_envelope(_portfolio_build_summary(result, args["workspace"]))


def _sync(args):
    _require_approval(args)
    from ..portfolio import sync_portfolio

    return json_envelope(
        _safe_summary(sync_portfolio(args["workspace"]), args["workspace"])
    )


def _render(args):
    _require_approval(args)
    from ..portfolio import render_portfolio

    return json_envelope(
        _safe_summary(render_portfolio(args["workspace"]), args["workspace"])
    )


def _localize(args):
    _require_approval(args)
    from ..portfolio import localize_portfolio

    settings, client = _settings(args)
    result = localize_portfolio(
        args["workspace"],
        languages=args["languages"],
        default_language=args.get("default_language", "en"),
        client=client,
        model=settings.model,
    )
    return json_envelope(_safe_summary(result, args["workspace"]))


def _explain(args):
    from ..portfolio import explain_portfolio

    return json_envelope(
        _safe_summary(explain_portfolio(args["workspace"]), args["workspace"])
    )


def tool_definitions(object_schema):
    string = {"type": "string"}
    workspace = {
        "workspace": {
            "type": "string",
            "description": "Existing portfolio workspace path.",
        }
    }
    approval = {
        "approved": {
            "type": "boolean",
            "description": "Explicit approval to modify the workspace and, where applicable, call a model provider.",
        }
    }
    provider = {
        key: string
        for key in ("config_path", "provider", "model", "ollama_url", "prompt_dir")
    }
    lanes = {
        key: string
        for key in ("objectives", "use_cases", "signals", "products", "title")
    }
    refresh = {
        **workspace,
        **approval,
        **provider,
        **lanes,
        "all_sources": {"type": "boolean"},
        "context_format": {"type": "string", "enum": ["markdown", "gcf", "toon"]},
    }
    definitions = [
        (
            "refresh_portfolio",
            "Refresh changed or pending sources after approval; may call the configured model.",
            "state-changing",
            refresh,
            ["workspace", "approved"],
            _refresh,
        ),
        (
            "sync_portfolio",
            "Sync edited portfolio artifacts and render after approval.",
            "state-changing",
            {**workspace, **approval},
            ["workspace", "approved"],
            _sync,
        ),
        (
            "render_portfolio",
            "Render a portfolio workspace after approval.",
            "state-changing",
            {**workspace, **approval},
            ["workspace", "approved"],
            _render,
        ),
        (
            "localize_portfolio",
            "Localize portfolio output using the configured model after approval.",
            "state-changing",
            {
                **workspace,
                **approval,
                **provider,
                "languages": {"type": "array", "items": string},
                "default_language": string,
            },
            ["workspace", "languages", "approved"],
            _localize,
        ),
        (
            "explain_portfolio",
            "Summarize portfolio workspace counts and validation without document bodies.",
            "safe",
            workspace,
            ["workspace"],
            _explain,
        ),
    ]
    return [
        {
            "name": name,
            "description": desc,
            "class": cls,
            "inputSchema": object_schema(props, required),
            "handler": _guard(handler),
        }
        for name, desc, cls, props, required, handler in definitions
    ]
