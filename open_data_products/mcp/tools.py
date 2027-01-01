"""MCP tool registry — pure data + handlers.

Each entry follows the MCP tool definition shape mandated at
agenticpatterns.veso.ai/tool-protocols::

    {
      "name": "<identifier>",
      "description": "<one-line purpose>",
      "inputSchema": {"type": "object", "properties": {...}, "required": [...]},
      "handler": callable(dict) -> {"content": [{"type": "text", "text": "..."}]},
      "class": "safe" | "state-changing" | "destructive",   # ARWS taxonomy
    }

Handlers return the MCP content envelope so they can be piped through
``server.py`` without further wrapping. They never raise on user-input errors;
they encode failures into the text payload so the agent can recover.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..agent import (
    explain_document,
    load_document,
    resolve_references,
    validate_document,
)
from ..contracts import (
    check_product_contract_alignment,
    discover_contract_portfolio,
    extract_contract_schema,
    generate_product_contract_report,
    resolve_product_contracts,
    summarize_contract,
    validate_contract,
    wrap_contract,
)
from ..generation import get_config as get_generation_config
from ..generation import validate_config as validate_generation_config
from ..odpc import (
    build_catalog_artifacts,
    load_object_records,
    search_objects as _search_objects,
)
from ..odpg import (
    agent_context as _agent_context,
    analyze_graph as _analyze_graph,
    load_graph as _load_graph,
    search_graph_objects as _search_graph_objects,
    summarize_graph as _summarize_graph,
    traverse_graph as _traverse_graph,
    validate_graph as _validate_graph,
)
from ..okf import summarize_okf_bundle, validate_okf_bundle
from ..odpr import (
    check_starter_catalog as _check_starter_catalog,
    explain_recipe as _explain_recipe,
    get_recipe_config,
    init_starter_recipe as _init_starter_recipe,
    list_recipes as _list_recipes,
    list_starter_recipes as _list_starter_recipes,
    plan_recipe_run as _plan_recipe_run,
    search_recipe_guidance as _search_recipe_guidance,
    validate_recipe as _validate_recipe,
    validate_recipe_config,
)
from ..odpv import (
    agent_vocabulary_context as _agent_vocabulary_context,
    check_vocabulary_relationship as _check_vocabulary_relationship,
    explain_vocabulary_term as _explain_vocabulary_term,
    load_vocabulary,
    resolve_vocabulary_term as _resolve_vocabulary_term,
    search_vocabulary,
)
from ..profiles import (
    ProfileRef,
    explain_mapping as _explain_mapping,
    list_vocabulary_releases as _list_vocabulary_releases,
    profile_ref as _profile_ref,
    resolve_mapping as _resolve_mapping,
    transform_profile as _transform_profile,
    validate_profile as _validate_profile,
)
from ..resources import get_resource, list_resources
from ..skill_library import SkillLibrary
from ..summary import load_summary
from ._response import envelope as _envelope
from ._response import json_envelope as _json_envelope
from ._response import redact_local_paths as _redact_local_paths
from ._handover import tool_definitions as _handover_tool_definitions
from ._catalog import tool_definitions as _catalog_tool_definitions
from ._portfolio import tool_definitions as _portfolio_tool_definitions
from ._aws import tool_definitions as _aws_tool_definitions
from .interop import (
    discover_dcat_catalog_handler as _discover_dcat_catalog_handler,
    discover_dprod_catalog_handler as _discover_dprod_catalog_handler,
    export_dprod_handler as _export_dprod_handler,
    validate_dprod_handler as _validate_dprod_handler,
    wrap_dcat_resource_handler as _wrap_dcat_resource_handler,
    wrap_dprod_resource_handler as _wrap_dprod_resource_handler,
)

Handler = Callable[[Dict[str, Any]], Dict[str, Any]]


def _int_arg(args: Dict[str, Any], name: str, default: int) -> int:
    value = args.get(name, default)
    return default if value is None else int(value)


def _object_schema(
    properties: Dict[str, Any],
    required: Optional[List[str]] = None,
) -> Dict[str, Any]:
    schema: Dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


# --- handlers ---------------------------------------------------------------
# No try/except here — the MCP server's handle() owns the error boundary.


def _h_search_skills(args: Dict[str, Any]) -> Dict[str, Any]:
    filters = {
        key: args[key]
        for key in ("query", "kind", "domain", "assistant", "plugin")
        if key in args
    }
    skills = SkillLibrary().search(**filters)
    start = args.get("offset", 0)
    end = start + args.get("limit", 25)
    fields = ("id", "name", "kind", "purpose", "delivery", "source_type")
    return _json_envelope(
        {
            "total": len(skills),
            "next_offset": end if end < len(skills) else None,
            "skills": [
                {key: item[key] for key in fields if key in item}
                for item in skills[start:end]
            ],
        }
    )


def _h_inspect_skill(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(SkillLibrary().inspect(args["id"]))


def _h_validate(args: Dict[str, Any]) -> Dict[str, Any]:
    result = validate_document(args["path"])
    payload = result.to_dict()
    if payload.get("path"):
        payload["path"] = Path(payload["path"]).name
    return _json_envelope(payload)


def _h_explain(args: Dict[str, Any]) -> Dict[str, Any]:
    document = load_document(args["path"])
    return _envelope(explain_document(document, path=Path(args["path"]).name))


def _h_resolve_refs(args: Dict[str, Any]) -> Dict[str, Any]:
    refs = resolve_references(args["path"])
    limit = _int_arg(args, "limit", 100)
    payload = [ref.to_dict() for ref in refs[:limit]]
    return _json_envelope(
        {"count": len(refs), "returned": len(payload), "refs": payload}
    )


def _h_list_resources(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope([r.to_dict() for r in list_resources()])


def _h_get_resource(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(get_resource(args["id"]).to_dict())


def _h_get_config(args: Dict[str, Any]) -> Dict[str, Any]:
    domain = args.get("domain", "generation")
    config_path = args.get("path")
    if domain == "recipes":
        return _json_envelope(get_recipe_config(config_path))
    return _json_envelope(get_generation_config(domain, config_path))


def _h_validate_config(args: Dict[str, Any]) -> Dict[str, Any]:
    domain = args.get("domain", "generation")
    if domain == "recipes":
        path = args.get("path")
        if path is None:
            return _json_envelope(
                {
                    "domain": "recipes",
                    "valid": False,
                    "errors": ["path is required for recipe config validation"],
                    "warnings": [],
                }
            )
        return _json_envelope(validate_recipe_config(path))
    return _json_envelope(validate_generation_config(domain, args.get("path")))


def _h_load_summary(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(load_summary(args["path"]))


def _h_validate_okf_bundle(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(validate_okf_bundle(args["path"]).to_dict())


def _h_list_okf_concepts(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(summarize_okf_bundle(args["path"]))


def _h_catalog_artifacts(args: Dict[str, Any]) -> Dict[str, Any]:
    artifacts = build_catalog_artifacts()
    include_content = bool(args.get("include_content", False))
    payload: Dict[str, Any] = {
        "spec": "odpc",
        "kind": "CatalogArtifacts",
        "artifact_count": len(artifacts),
        "artifacts": [
            {
                "path": path,
                "byte_size": len(content.encode("utf-8")),
                **({"content": content} if include_content else {}),
            }
            for path, content in artifacts.items()
        ],
    }
    return _json_envelope(payload)


def _h_search_terms(args: Dict[str, Any]) -> Dict[str, Any]:
    vocab = load_vocabulary()
    results = search_vocabulary(
        args["query"],
        limit=_int_arg(args, "limit", 10),
        data=vocab,
    )
    return _json_envelope(results)


def _h_resolve_vocabulary_term(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_resolve_vocabulary_term(args["query"]))


def _h_explain_vocabulary_term(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_explain_vocabulary_term(args["term"]))


def _h_check_vocabulary_relationship(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _check_vocabulary_relationship(
            args["source"],
            args["verb"],
            args["target"],
        )
    )


def _h_vocabulary_term_context(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_agent_vocabulary_context(args["term"]))


def _profile_reference(args: Dict[str, Any]) -> ProfileRef:
    return _profile_ref(args["profile_id"], args["profile_version"])


def _h_list_vocabulary_releases(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_list_vocabulary_releases())


def _h_validate_profile(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_validate_profile(_profile_reference(args)).to_dict())


def _h_resolve_profile_mapping(args: Dict[str, Any]) -> Dict[str, Any]:
    mappings = _resolve_mapping(
        _profile_reference(args),
        odpv_term=args.get("odpv_term"),
        external_reference=args.get("external_reference"),
        allow_draft=bool(args.get("allow_draft", False)),
    )
    return _json_envelope([mapping.to_dict() for mapping in mappings])


def _h_explain_profile_mapping(args: Dict[str, Any]) -> Dict[str, Any]:
    mapping = _explain_mapping(
        _profile_reference(args),
        args["mapping_id"],
        allow_draft=bool(args.get("allow_draft", False)),
    )
    return _json_envelope(mapping.to_dict())


def _h_transform_profile(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _transform_profile(
            _profile_reference(args),
            args["direction"],
            args["source_document"],
            allow_draft=bool(args.get("allow_draft", False)),
        )
    )


def _h_search_objects(args: Dict[str, Any]) -> Dict[str, Any]:
    records = load_object_records()
    results = _search_objects(
        args["query"],
        records=records,
        limit=_int_arg(args, "limit", 10),
    )
    return _json_envelope(results)


def _h_search_graph_objects(args: Dict[str, Any]) -> Dict[str, Any]:
    results = _search_graph_objects(
        args["query"],
        limit=_int_arg(args, "limit", 10),
    )
    return _json_envelope(results)


def _h_summarize_graph(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(_summarize_graph(_load_graph(args["path"])))


def _h_traverse_graph(args: Dict[str, Any]) -> Dict[str, Any]:
    graph = _load_graph(args["path"])
    result = _validate_graph(graph)
    if not result.valid:
        return _json_envelope(result.to_dict())
    paths = _traverse_graph(
        graph,
        args["start"],
        _int_arg(args, "depth", 2),
        relationship=args.get("relationship"),
        reverse=bool(args.get("reverse", False)),
    )
    return _json_envelope({"start": args["start"], "paths": paths})


def _h_analyze_graph(args: Dict[str, Any]) -> Dict[str, Any]:
    graph = _load_graph(args["path"])
    result = _validate_graph(graph)
    if not result.valid:
        return _json_envelope(result.to_dict())
    return _json_envelope(
        {"warnings": result.warnings, "analysis": _analyze_graph(graph)}
    )


def _h_agent_context(args: Dict[str, Any]) -> Dict[str, Any]:
    graph = _load_graph(args["path"])
    result = _validate_graph(graph)
    if not result.valid:
        return _json_envelope(result.to_dict())
    payload = _agent_context(graph, args["node"], _int_arg(args, "depth", 2))
    payload["warnings"] = result.warnings
    return _json_envelope(payload)


def _h_resolve_product_contracts(args: Dict[str, Any]) -> Dict[str, Any]:
    refs = resolve_product_contracts(args["path"])
    return _json_envelope(
        {"count": len(refs), "contracts": [r.to_dict() for r in refs]}
    )


def _h_validate_product_contracts(args: Dict[str, Any]) -> Dict[str, Any]:
    report = generate_product_contract_report(args["path"], args.get("contract"))
    return _json_envelope(
        {
            "passed": report.passed,
            "product_valid": report.product_valid,
            "contract_count": report.contract_count,
            "contract_valid": report.contract_valid,
            "contract_tests_run": report.contract_tests_run,
            "validations": [result.to_dict() for result in report.validations],
            "findings": [finding.to_dict() for finding in report.findings],
            "summary": report.summary,
        }
    )


def _h_check_product_contract_alignment(args: Dict[str, Any]) -> Dict[str, Any]:
    result = check_product_contract_alignment(args["path"], args["contract"])
    return _json_envelope(result.to_dict())


def _h_generate_product_contract_report(args: Dict[str, Any]) -> Dict[str, Any]:
    report = generate_product_contract_report(args["path"], args.get("contract"))
    return _json_envelope(report.to_dict())


def _h_summarize_product_contract_risks(args: Dict[str, Any]) -> Dict[str, Any]:
    report = generate_product_contract_report(args["path"], args.get("contract"))
    product_findings = [finding.to_dict() for finding in report.findings]
    alignment_findings = [
        {
            "code": finding.code,
            "message": finding.message,
            "severity": finding.severity,
            "path": finding.odps_path or finding.contract_path,
            "source": "open-data-products",
        }
        for alignment in report.alignments
        for finding in alignment.findings
    ]
    findings = product_findings + alignment_findings
    counts = {"critical": 0, "error": 0, "warning": 0, "info": 0}
    for finding in findings:
        severity = str(finding.get("severity", "info"))
        if severity in counts:
            counts[severity] += 1
    return _json_envelope(
        {
            "passed": report.passed,
            "risk_counts": counts,
            "findings": findings,
            "summary": report.summary,
        }
    )


def _h_validate_data_contract(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(validate_contract(args["contract"]).to_dict())


def _h_summarize_data_contract(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(summarize_contract(args["contract"]).to_dict())


def _h_extract_data_contract_schema(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(extract_contract_schema(args["contract"]).to_dict())


def _h_wrap_odcs_contract(args: Dict[str, Any]) -> Dict[str, Any]:
    """Write one ODPS draft from an ODCS contract with explicit MCP inputs."""
    result = wrap_contract(
        args["contract"],
        args["output"],
        inline_contract=bool(args.get("inline_contract", False)),
        use_ai=bool(args.get("enrich", False)),
        extend=bool(args.get("full_draft", False)),
        contract_url=args.get("contract_url"),
        product_name=args.get("product_name"),
        product_id=args.get("product_id"),
        product_type=args.get("product_type"),
        language=args.get("language"),
        config=args.get("config"),
        dry_run=bool(args.get("dry_run", False)),
        overwrite=bool(args.get("overwrite", False)),
    )
    return _json_envelope(
        {
            "valid": result.validation.valid,
            "output": Path(args["output"]).name,
            "dry_run": bool(args.get("dry_run", False)),
            "document": _redact_local_paths(result.document),
            "mapped_fields": _redact_local_paths(
                [item.to_dict() for item in result.mapped_fields]
            ),
            "provisional_defaults": result.provisional_defaults,
            "missing_business_information": result.missing_business_information,
            "ai_proposals": [item.to_dict() for item in result.ai_proposals],
            "warnings": result.warnings,
            "errors": result.errors,
            "validation": result.validation.to_dict(),
        }
    )


def _h_discover_contract_portfolio(args: Dict[str, Any]) -> Dict[str, Any]:
    """Write discovery artifacts only after explicit approval."""
    if args.get("approved") is not True:
        raise ValueError("approved must be true before discovery may write artifacts")
    if bool(args.get("directory")) == bool(args.get("source")):
        raise ValueError("Provide exactly one of directory or source")
    result = discover_contract_portfolio(
        directory=args.get("directory"),
        source_id=args.get("source"),
        output=args["output"],
    )
    return _json_envelope(_redact_local_paths(result.to_dict()))


def _h_discover_dcat_catalog(args: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze one supplied DCAT catalog without writing artifacts."""
    return _discover_dcat_catalog_handler(args)


def _h_wrap_dcat_resource(args: Dict[str, Any]) -> Dict[str, Any]:
    """Write one ODPS draft from an explicit DCAT resource selection."""
    return _wrap_dcat_resource_handler(args)


def _h_discover_dprod_catalog(args: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze supplied DPROD RDF without writing artifacts."""
    return _discover_dprod_catalog_handler(args)


def _h_validate_dprod(args: Dict[str, Any]) -> Dict[str, Any]:
    """Validate supplied DPROD RDF without writing artifacts."""
    return _validate_dprod_handler(args)


def _h_wrap_dprod_resource(args: Dict[str, Any]) -> Dict[str, Any]:
    """Write one ODPS draft from an explicit DPROD resource selection."""
    return _wrap_dprod_resource_handler(args)


def _h_export_dprod(args: Dict[str, Any]) -> Dict[str, Any]:
    """Write DPROD serializations from an ODPS source mapping."""
    return _export_dprod_handler(args)


def _h_list_recipes(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _list_recipes(
            config_path=args.get("config_path"),
            project_root=args.get("project_root"),
            group=args.get("group"),
        )
    )


def _h_list_starter_recipes(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _list_starter_recipes(
            catalog_path=args.get("catalog_path"),
        )
    )


def _h_check_starter_catalog(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _check_starter_catalog(
            catalog_path=args.get("catalog_path"),
        )
    )


def _h_init_starter_recipe(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _init_starter_recipe(
            args["identifier"],
            output=args.get("output"),
            force=bool(args.get("force", False)),
            parameterized=bool(args.get("parameterized", False)),
            catalog_path=args.get("catalog_path"),
        )
    )


def _h_explain_recipe(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _explain_recipe(
            args["identifier"],
            catalog_path=args.get("catalog_path"),
        )
    )


def _h_validate_recipe(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _validate_recipe(
            args.get("path"),
            config_path=args.get("config_path"),
            project_root=args.get("project_root"),
        )
    )


def _h_plan_recipe_run(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _plan_recipe_run(
            args.get("path"),
            mode="dry-run",
            config_path=args.get("config_path"),
            project_root=args.get("project_root"),
            provider_ref=args.get("provider_ref"),
            model=args.get("model"),
        )
    )


def _h_search_recipe_guidance(args: Dict[str, Any]) -> Dict[str, Any]:
    return _json_envelope(
        _search_recipe_guidance(
            args["query"],
            limit=_int_arg(args, "limit", 5),
        )
    )


def _h_build_portfolio(args: Dict[str, Any]) -> Dict[str, Any]:
    """Build a portfolio after explicit approval of writes and LLM use."""
    if args.get("approved") is not True:
        raise ValueError(
            "approved must be true before build_portfolio may write a workspace "
            "or invoke an LLM"
        )

    from ..generation import create_generation_client, resolve_generation_settings
    from ..portfolio import build_portfolio

    settings = resolve_generation_settings(
        config_path=args.get("config_path"),
        provider=args.get("provider"),
        model=args.get("model"),
        ollama_url=args.get("ollama_url"),
        prompt_dir=args.get("prompt_dir"),
    )
    result = build_portfolio(
        args["workspace"],
        objectives=args.get("objectives"),
        use_cases=args.get("use_cases"),
        signals=args.get("signals"),
        products=args.get("products"),
        title=args.get("title"),
        client=create_generation_client(settings),
        model=settings.model,
        context_format=args.get("context_format", "markdown"),
        source_budget=settings.portfolio_source_budget,
        source_privacy=settings.portfolio_privacy,
    )
    return _json_envelope(_portfolio_build_summary(result, args["workspace"]))


def _portfolio_build_summary(result: Dict[str, Any], workspace: str) -> Dict[str, Any]:
    """Return an agent-safe portfolio build summary without filesystem paths."""
    pending = result.get("pendingSources", {})
    pending_sources = {
        lane: [
            "source-" + hashlib.sha256(source_id.encode("utf-8")).hexdigest()
            for source_id in source_ids
        ]
        for lane, source_ids in pending.items()
        if source_ids
    }
    return {
        "spec": "portfolio",
        "kind": result.get("kind", "PortfolioBuild"),
        "workspace_id": Path(workspace).name or "portfolio",
        "valid": bool(result.get("valid", False)),
        "source_generation_complete": not bool(pending_sources),
        "pending_sources": pending_sources,
        "artifact_counts": result.get("artifactCounts", {}),
        "llm_call_count": result.get("llmCallCount", 0),
        "llm_phases": result.get("llmPhases", []),
        "write_counts": {
            name: len(result.get(name, []))
            for name in ("created", "updated", "unchanged", "removed")
        },
        "warnings": result.get("warnings", []),
    }


# --- registry ---------------------------------------------------------------

_PATH_PROP = {
    "type": "string",
    "description": "Filesystem path to an ODPS, ODPC, ODPG, or ODPV document (YAML or JSON).",
}
_QUERY_PROP = {"type": "string", "description": "Free-text search query."}
_NODE_PROP = {"type": "string", "description": "ODPG node id."}
_DEPTH_PROP = {
    "type": "integer",
    "description": "Maximum graph traversal depth.",
    "minimum": 1,
    "maximum": 20,
    "default": 2,
}
_LIMIT_PROP = {
    "type": "integer",
    "description": "Maximum number of results to return.",
    "minimum": 1,
    "maximum": 200,
    "default": 10,
}
_CONTRACT_PROP = {
    "type": "string",
    "description": "Filesystem path or URL to a Data Contract file.",
}
_OUTPUT_PROP = {"type": "string", "description": "Output ODPS YAML path."}
_TERM_PROP = {"type": "string", "description": "ODPV term id."}
_OKF_BUNDLE_PROP = {
    "type": "string",
    "description": "Filesystem path to an OKF bundle directory.",
}
_RECIPE_PATH_PROP = {
    "type": "string",
    "description": (
        "Optional filesystem path to an ODPR Recipe. If omitted, "
        "recipes.defaultRecipe from config_path is used."
    ),
}
_RECIPE_CONFIG_PROP = {
    "type": "string",
    "description": "Optional filesystem path to recipes.config.yaml.",
}
_PROJECT_ROOT_PROP = {
    "type": "string",
    "description": "Optional project root for resolving recipe paths.",
}
_PROVIDER_REF_PROP = {
    "type": "string",
    "description": "Optional provider reference override for recipe dry-runs.",
}
_MODEL_PROP = {
    "type": "string",
    "description": "Optional model override for recipe dry-runs.",
}
_PORTFOLIO_WORKSPACE_PROP = {
    "type": "string",
    "description": "Workspace directory to create or update.",
}
_PORTFOLIO_SOURCE_PROP = {
    "type": "string",
    "description": "Optional source file or directory for one portfolio lane.",
}
_PORTFOLIO_APPROVAL_PROP = {
    "type": "boolean",
    "description": "Must be true to permit workspace writes and configured LLM calls.",
}
_DISCOVERY_DIRECTORY_PROP = {
    "type": "string",
    "description": "Local ODCS contract directory to scan.",
}
_DISCOVERY_SOURCE_PROP = {
    "type": "string",
    "description": "Configured future contract source ID.",
}

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_skills",
        "description": "Search skills by task or plugin. Configure ODPS_MARKETPLACE_URL on the host to include plugin bundles and SDK skills. Omit the query and follow next_offset to index all results.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "query": {"type": "string"},
                "kind": {"type": "string", "enum": ["skill", "workflow"]},
                "domain": {"type": "string"},
                "assistant": {"type": "string", "enum": ["codex", "claude-code"]},
                "plugin": {
                    "type": "string",
                    "description": "Marketplace slug or SDK plugin ID.",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                "offset": {"type": "integer", "minimum": 0},
            }
        ),
        "handler": _h_search_skills,
    },
    {
        "name": "inspect_skill",
        "description": "Inspect a skill ID returned by search_skills, its source, delivery and declared requirements.",
        "class": "safe",
        "inputSchema": _object_schema({"id": {"type": "string"}}, ["id"]),
        "handler": _h_inspect_skill,
    },
    {
        "name": "validate_document",
        "description": "Detect the ODP spec, validate the document, and return errors/warnings.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_validate,
    },
    {
        "name": "explain_document",
        "description": "Return a compact, line-oriented human+agent summary of any ODP document.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_explain,
    },
    {
        "name": "resolve_references",
        "description": "List $ref/ref pointers in a document for cross-spec traversal.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"path": _PATH_PROP, "limit": _LIMIT_PROP}, ["path"]
        ),
        "handler": _h_resolve_refs,
    },
    {
        "name": "list_resources",
        "description": "Enumerate bundled SDK resources (schemas, vocabularies, JSONL indexes).",
        "class": "safe",
        "inputSchema": _object_schema({}),
        "handler": _h_list_resources,
    },
    {
        "name": "get_resource",
        "description": "Fetch metadata for one bundled SDK resource by id.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "id": {
                    "type": "string",
                    "description": "Resource id from list_resources (e.g. odpv.terms).",
                }
            },
            ["id"],
        ),
        "handler": _h_get_resource,
    },
    {
        "name": "get_config",
        "description": "Inspect safe SDK config template and resolved provider/model settings.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "domain": {
                    "type": "string",
                    "description": "Config domain to inspect. Supports generation or recipes.",
                    "default": "generation",
                },
                "path": {
                    "type": "string",
                    "description": "Optional user-owned config file path.",
                },
            }
        ),
        "handler": _h_get_config,
    },
    {
        "name": "validate_config",
        "description": "Validate safe SDK config files without contacting providers.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "domain": {
                    "type": "string",
                    "description": "Config domain to validate. Supports generation or recipes.",
                    "default": "generation",
                },
                "path": {
                    "type": "string",
                    "description": "Optional user-owned config file path.",
                },
            }
        ),
        "handler": _h_validate_config,
    },
    {
        "name": "load_summary",
        "description": "Return lightweight metadata (size, hash, spec) for a document; never the body.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_load_summary,
    },
    {
        "name": "validate_okf_bundle",
        "description": "Validate an OKF bundle and return conformance errors and link warnings.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _OKF_BUNDLE_PROP}, ["path"]),
        "handler": _h_validate_okf_bundle,
    },
    {
        "name": "list_okf_concepts",
        "description": "List OKF concept metadata without returning full Markdown bodies.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _OKF_BUNDLE_PROP}, ["path"]),
        "handler": _h_list_okf_concepts,
    },
    {
        "name": "catalog_artifacts",
        "description": "Return derived ODPC catalog schema artifact metadata and optional content.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "include_content": {
                    "type": "boolean",
                    "description": "Include generated artifact content in the response.",
                    "default": False,
                }
            }
        ),
        "handler": _h_catalog_artifacts,
    },
    {
        "name": "search_terms",
        "description": "Search the bundled ODPV vocabulary terms by keyword.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"query": _QUERY_PROP, "limit": _LIMIT_PROP}, ["query"]
        ),
        "handler": _h_search_terms,
    },
    {
        "name": "resolve_vocabulary_term",
        "description": "Resolve text, aliases, or ids to a canonical ODPV term packet.",
        "class": "safe",
        "inputSchema": _object_schema({"query": _QUERY_PROP}, ["query"]),
        "handler": _h_resolve_vocabulary_term,
    },
    {
        "name": "explain_vocabulary_term",
        "description": "Return one canonical ODPV term packet by id.",
        "class": "safe",
        "inputSchema": _object_schema({"term": _TERM_PROP}, ["term"]),
        "handler": _h_explain_vocabulary_term,
    },
    {
        "name": "check_vocabulary_relationship",
        "description": "Check ODPV relationship domain/range compatibility.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "source": {
                    "type": "string",
                    "description": "Source ODPV object type.",
                },
                "verb": {
                    "type": "string",
                    "description": "Relationship id, alias, or search text.",
                },
                "target": {
                    "type": "string",
                    "description": "Target ODPV object type.",
                },
            },
            ["source", "verb", "target"],
        ),
        "handler": _h_check_vocabulary_relationship,
    },
    {
        "name": "vocabulary_term_context",
        "description": "Return an agent-ready ODPV term context packet.",
        "class": "safe",
        "inputSchema": _object_schema({"term": _TERM_PROP}, ["term"]),
        "handler": _h_vocabulary_term_context,
    },
    {
        "name": "list_odpv_vocabulary_releases",
        "description": "List bundled stable and draft ODPV vocabulary releases.",
        "class": "safe",
        "inputSchema": _object_schema({}),
        "handler": _h_list_vocabulary_releases,
    },
    {
        "name": "validate_odpv_profile",
        "description": "Validate one exact bundled ODPV interoperability profile.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "profile_id": {"type": "string", "description": "Profile id."},
                "profile_version": {
                    "type": "string",
                    "description": "Exact profile version.",
                },
            },
            ["profile_id", "profile_version"],
        ),
        "handler": _h_validate_profile,
    },
    {
        "name": "resolve_odpv_profile_mapping",
        "description": "Resolve mappings in one exact ODPV profile after draft opt-in.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "profile_id": {"type": "string", "description": "Profile id."},
                "profile_version": {
                    "type": "string",
                    "description": "Exact profile version.",
                },
                "odpv_term": {
                    "type": "string",
                    "description": "Optional exact ODPV term id.",
                },
                "external_reference": {
                    "type": "string",
                    "description": "Optional exact external reference.",
                },
                "allow_draft": {
                    "type": "boolean",
                    "default": False,
                    "description": "Explicitly allow draft profile operations.",
                },
            },
            ["profile_id", "profile_version"],
        ),
        "handler": _h_resolve_profile_mapping,
    },
    {
        "name": "explain_odpv_profile_mapping",
        "description": "Explain one exact ODPV profile mapping with lifecycle provenance.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "profile_id": {"type": "string", "description": "Profile id."},
                "profile_version": {
                    "type": "string",
                    "description": "Exact profile version.",
                },
                "mapping_id": {"type": "string", "description": "Mapping id."},
                "allow_draft": {
                    "type": "boolean",
                    "default": False,
                    "description": "Explicitly allow draft profile operations.",
                },
            },
            ["profile_id", "profile_version", "mapping_id"],
        ),
        "handler": _h_explain_profile_mapping,
    },
    {
        "name": "transform_odpv_profile",
        "description": "Transform a bounded document through an exact ODPV profile after draft opt-in.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "profile_id": {"type": "string", "description": "Profile id."},
                "profile_version": {
                    "type": "string",
                    "description": "Exact profile version.",
                },
                "direction": {
                    "type": "string",
                    "enum": ["odpvToExternal", "externalToOdpv"],
                    "description": "Requested adapter direction.",
                },
                "source_document": {
                    "type": "object",
                    "description": "Bounded ODPV interchange or external document.",
                },
                "allow_draft": {
                    "type": "boolean",
                    "default": False,
                    "description": "Explicitly allow draft profile operations.",
                },
            },
            ["profile_id", "profile_version", "direction", "source_document"],
        ),
        "handler": _h_transform_profile,
    },
    {
        "name": "search_objects",
        "description": "Search the bundled ODPC catalog object guidance records by keyword.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"query": _QUERY_PROP, "limit": _LIMIT_PROP}, ["query"]
        ),
        "handler": _h_search_objects,
    },
    {
        "name": "search_graph_objects",
        "description": "Search bundled ODPG graph guidance records by keyword.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"query": _QUERY_PROP, "limit": _LIMIT_PROP}, ["query"]
        ),
        "handler": _h_search_graph_objects,
    },
    {
        "name": "summarize_graph",
        "description": "Summarize ODPG graph metadata, nodes, edges, types, and confidence values.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_summarize_graph,
    },
    {
        "name": "traverse_graph",
        "description": "Discover ODPG relationship paths from a focus node.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "path": _PATH_PROP,
                "start": _NODE_PROP,
                "depth": _DEPTH_PROP,
                "relationship": {
                    "type": "string",
                    "description": "Optional relationship type filter.",
                },
                "reverse": {
                    "type": "boolean",
                    "description": "Traverse incoming relationships.",
                    "default": False,
                },
            },
            ["path", "start"],
        ),
        "handler": _h_traverse_graph,
    },
    {
        "name": "analyze_graph",
        "description": "Run ODPG strategic and governance analysis checks.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_analyze_graph,
    },
    {
        "name": "agent_context",
        "description": "Extract trusted ODPG context around a focus node.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "path": _PATH_PROP,
                "node": _NODE_PROP,
                "depth": _DEPTH_PROP,
            },
            ["path", "node"],
        ),
        "handler": _h_agent_context,
    },
    {
        "name": "resolve_product_contracts",
        "description": "Resolve native and extension Data Contract references from an ODPS product.",
        "class": "safe",
        "inputSchema": _object_schema({"path": _PATH_PROP}, ["path"]),
        "handler": _h_resolve_product_contracts,
    },
    {
        "name": "validate_product_contracts",
        "description": "Validate an ODPS product and its referenced or explicit Data Contract.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"path": _PATH_PROP, "contract": _CONTRACT_PROP}, ["path"]
        ),
        "handler": _h_validate_product_contracts,
    },
    {
        "name": "check_product_contract_alignment",
        "description": "Check static ODPS-to-Data Contract alignment without live source tests.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"path": _PATH_PROP, "contract": _CONTRACT_PROP}, ["path", "contract"]
        ),
        "handler": _h_check_product_contract_alignment,
    },
    {
        "name": "generate_product_contract_report",
        "description": "Generate a static product-level Data Contract report.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"path": _PATH_PROP, "contract": _CONTRACT_PROP}, ["path"]
        ),
        "handler": _h_generate_product_contract_report,
    },
    {
        "name": "summarize_product_contract_risks",
        "description": "Summarize product-contract findings by severity for agent triage.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"path": _PATH_PROP, "contract": _CONTRACT_PROP}, ["path"]
        ),
        "handler": _h_summarize_product_contract_risks,
    },
    {
        "name": "validate_data_contract",
        "description": "Validate one Data Contract through the optional datacontract-cli adapter.",
        "class": "safe",
        "inputSchema": _object_schema({"contract": _CONTRACT_PROP}, ["contract"]),
        "handler": _h_validate_data_contract,
    },
    {
        "name": "wrap_odcs_contract",
        "description": "Write a validated ODPS draft from an ODCS contract.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "contract": _CONTRACT_PROP,
                "output": _OUTPUT_PROP,
                "inline_contract": {"type": "boolean", "default": False},
                "enrich": {"type": "boolean", "default": False},
                "full_draft": {"type": "boolean", "default": False},
                "contract_url": {"type": "string"},
                "product_name": {"type": "string"},
                "product_id": {"type": "string"},
                "product_type": {"type": "string"},
                "language": {"type": "string"},
                "config": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
                "overwrite": {"type": "boolean", "default": False},
            },
            ["contract", "output"],
        ),
        "handler": _h_wrap_odcs_contract,
    },
    {
        "name": "discover_contract_portfolio",
        "description": "Write review-only portfolio discovery artifacts and return evidence-backed intelligence metadata from ODCS contracts.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "directory": _DISCOVERY_DIRECTORY_PROP,
                "source": _DISCOVERY_SOURCE_PROP,
                "output": _OUTPUT_PROP,
                "approved": _PORTFOLIO_APPROVAL_PROP,
            },
            ["output", "approved"],
        ),
        "handler": _h_discover_contract_portfolio,
    },
    {
        "name": "discover_dcat_catalog",
        "description": "Analyze a supplied DCAT RDF catalog without crawling linked resources.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "source": {
                    "type": "string",
                    "description": "DCAT RDF file, directory, or public HTTP(S) URL.",
                }
            },
            ["source"],
        ),
        "handler": _h_discover_dcat_catalog,
    },
    {
        "name": "wrap_dcat_resource",
        "description": "Write a validated ODPS draft from one selected DCAT resource.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "source": {"type": "string"},
                "resource": {"type": "string"},
                "output": _OUTPUT_PROP,
                "overwrite": {"type": "boolean", "default": False},
                "enrich": {"type": "boolean", "default": False},
                "full_draft": {"type": "boolean", "default": False},
                "config": {"type": "string"},
            },
            ["source", "resource", "output"],
        ),
        "handler": _h_wrap_dcat_resource,
    },
    {
        "name": "discover_dprod_catalog",
        "description": "Analyze explicit DPROD 1.0 Beta 2 products from supplied RDF.",
        "class": "safe",
        "inputSchema": _object_schema({"source": {"type": "string"}}, ["source"]),
        "handler": _h_discover_dprod_catalog,
    },
    {
        "name": "validate_dprod",
        "description": "Validate RDF against local pinned DPROD 1.0 Beta 2 SHACL shapes.",
        "class": "safe",
        "inputSchema": _object_schema({"source": {"type": "string"}}, ["source"]),
        "handler": _h_validate_dprod,
    },
    {
        "name": "wrap_dprod_resource",
        "description": "Write a validated ODPS draft from one explicit DPROD product.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "source": {"type": "string"},
                "resource": {"type": "string"},
                "output": _OUTPUT_PROP,
                "overwrite": {"type": "boolean", "default": False},
            },
            ["source", "resource", "output"],
        ),
        "handler": _h_wrap_dprod_resource,
    },
    {
        "name": "export_dprod",
        "description": "Write deterministic DPROD Turtle and JSON-LD from an ODPS 4.2 definition.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "source": _PATH_PROP,
                "output": _OUTPUT_PROP,
                "overwrite": {"type": "boolean", "default": False},
            },
            ["source", "output"],
        ),
        "handler": _h_export_dprod,
    },
    {
        "name": "summarize_data_contract",
        "description": "Summarize a local Data Contract without returning the full body.",
        "class": "safe",
        "inputSchema": _object_schema({"contract": _CONTRACT_PROP}, ["contract"]),
        "handler": _h_summarize_data_contract,
    },
    {
        "name": "extract_data_contract_schema",
        "description": "Extract normalized schema models and fields from a local Data Contract.",
        "class": "safe",
        "inputSchema": _object_schema({"contract": _CONTRACT_PROP}, ["contract"]),
        "handler": _h_extract_data_contract_schema,
    },
    {
        "name": "list_recipes",
        "description": "List configured ODPR recipes without executing workflow steps.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "config_path": _RECIPE_CONFIG_PROP,
                "project_root": _PROJECT_ROOT_PROP,
                "group": {
                    "type": "string",
                    "description": "Optional RecipeCatalog group id to assign listed recipes.",
                },
            }
        ),
        "handler": _h_list_recipes,
    },
    {
        "name": "list_starter_recipes",
        "description": "List packaged ODPR starter recipes from the bundled RecipeCatalog.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "catalog_path": {
                    "type": "string",
                    "description": "Optional starter RecipeCatalog YAML path.",
                },
            }
        ),
        "handler": _h_list_starter_recipes,
    },
    {
        "name": "check_starter_catalog",
        "description": "Validate the starter RecipeCatalog and referenced recipe files.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "catalog_path": {
                    "type": "string",
                    "description": "Optional starter RecipeCatalog YAML path.",
                },
            }
        ),
        "handler": _h_check_starter_catalog,
    },
    {
        "name": "init_starter_recipe",
        "description": "Create a local ODPR recipe workspace from a starter catalog entry.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "identifier": {
                    "type": "string",
                    "description": "Starter recipe id, English name, or folder name.",
                },
                "output": {
                    "type": "string",
                    "description": "Output workspace directory.",
                },
                "force": {
                    "type": "boolean",
                    "description": "Allow copying into an existing workspace directory.",
                    "default": False,
                },
                "parameterized": {
                    "type": "boolean",
                    "description": "Generate recipe.values.yaml and values.schema.yaml.",
                    "default": False,
                },
                "catalog_path": {
                    "type": "string",
                    "description": "Optional starter RecipeCatalog YAML path.",
                },
            },
            ["identifier"],
        ),
        "handler": _h_init_starter_recipe,
    },
    {
        "name": "build_portfolio",
        "description": "Build a portfolio after approval; report validation and pending generation separately.",
        "class": "state-changing",
        "inputSchema": _object_schema(
            {
                "workspace": _PORTFOLIO_WORKSPACE_PROP,
                "objectives": _PORTFOLIO_SOURCE_PROP,
                "use_cases": _PORTFOLIO_SOURCE_PROP,
                "signals": _PORTFOLIO_SOURCE_PROP,
                "products": _PORTFOLIO_SOURCE_PROP,
                "title": {
                    "type": "string",
                    "description": "Optional human-controlled workspace title.",
                },
                "config_path": {
                    "type": "string",
                    "description": "Optional generation configuration YAML path.",
                },
                "provider": {
                    "type": "string",
                    "description": "Optional configured LLM provider override.",
                },
                "model": {
                    "type": "string",
                    "description": "Optional configured LLM model override.",
                },
                "ollama_url": {
                    "type": "string",
                    "description": "Optional Ollama endpoint override.",
                },
                "prompt_dir": {
                    "type": "string",
                    "description": "Optional generation prompt-directory override.",
                },
                "context_format": {
                    "type": "string",
                    "enum": ["markdown", "gcf", "toon"],
                    "default": "markdown",
                    "description": "Prompt context representation for source lanes.",
                },
                "approved": _PORTFOLIO_APPROVAL_PROP,
            },
            ["workspace", "approved"],
        ),
        "handler": _h_build_portfolio,
    },
    {
        "name": "explain_recipe",
        "description": "Explain a starter or local ODPR recipe without executing steps.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "identifier": {
                    "type": "string",
                    "description": "Starter recipe id/name/folder or local recipe YAML path.",
                },
                "catalog_path": {
                    "type": "string",
                    "description": "Optional starter RecipeCatalog YAML path.",
                },
            },
            ["identifier"],
        ),
        "handler": _h_explain_recipe,
    },
    {
        "name": "validate_recipe",
        "description": "Validate one ODPR Recipe, using recipes.defaultRecipe when path is omitted.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "path": _RECIPE_PATH_PROP,
                "config_path": _RECIPE_CONFIG_PROP,
                "project_root": _PROJECT_ROOT_PROP,
            }
        ),
        "handler": _h_validate_recipe,
    },
    {
        "name": "plan_recipe_run",
        "description": "Dry-run an ODPR Recipe and return resolved steps, providers, and write checks.",
        "class": "safe",
        "inputSchema": _object_schema(
            {
                "path": _RECIPE_PATH_PROP,
                "config_path": _RECIPE_CONFIG_PROP,
                "project_root": _PROJECT_ROOT_PROP,
                "provider_ref": _PROVIDER_REF_PROP,
                "model": _MODEL_PROP,
            }
        ),
        "handler": _h_plan_recipe_run,
    },
    {
        "name": "search_recipe_guidance",
        "description": "Search bundled ODPR recipe guidance records by keyword.",
        "class": "safe",
        "inputSchema": _object_schema(
            {"query": _QUERY_PROP, "limit": _LIMIT_PROP}, ["query"]
        ),
        "handler": _h_search_recipe_guidance,
    },
]

TOOLS.extend(_handover_tool_definitions(_object_schema))
TOOLS.extend(_catalog_tool_definitions(_object_schema))
TOOLS.extend(_portfolio_tool_definitions(_object_schema))
TOOLS.extend(_aws_tool_definitions(_object_schema))


def get_tool(name: str) -> Optional[Dict[str, Any]]:
    for tool in TOOLS:
        if tool["name"] == name:
            return tool
    return None
