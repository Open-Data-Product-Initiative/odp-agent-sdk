"""Run semantics operations from the SDK command bridge."""

import json
import copy
import os
import sys
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import yaml
import jsonschema

from .core import (
    analyze_payload,
    analyze_two_stage,
    field_meanings,
    load_json,
    search_concepts,
    serialize_semantics,
    _semantic_snippet,
    _add_vocabulary_sources,
    _semantic_document,
    _described_document,
    _now,
    _professional_scorer,
    _professional_workflow,
)
from .cache import CredentialSnapshot, OfflineCacheMiss
from open_data_products.persistence import StorageError
from open_data_products.integrations.config import IntegrationError

API_VERSION = 1


def _write(path, text):
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)


def _read_product(path):
    from open_data_products.integrations.config import _UniqueLoader

    path = Path(path)
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Product document exceeds 2 MiB")
    try:
        product = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueLoader)
    except (yaml.YAMLError, UnicodeError) as exc:
        raise ValueError("Cannot parse ODPS product") from exc
    if (
        not isinstance(product, dict)
        or str(product.get("version")) != "4.3"
        or not isinstance(product.get("product"), dict)
    ):
        raise ValueError("--product requires an ODPS 4.3 development product")
    _validate_product(product)
    return product


def _validate_product(product):
    from .assessment import require_format_checker

    schema_path = Path(__file__).parent / "data" / "odps-4.3-development.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if next(
        jsonschema.Draft202012Validator(
            schema, format_checker=require_format_checker()
        ).iter_errors(product),
        None,
    ):
        raise ValueError(
            "Product does not match the pinned ODPS 4.3 development schema"
        )

    sources = product["product"].get("semantics", {}).get("sources", [])
    if len({s["id"] for s in sources}) != len(sources):
        raise ValueError("Duplicate semantic source id")


def _product_context(product):
    details = product["product"].get("details", {})
    if not isinstance(details, dict):
        return ""
    texts = []
    for locale, fields in details.items():
        if isinstance(fields, dict):
            for key in ("name", "description", "valueProposition"):
                value = fields.get(key)
                if isinstance(value, str) and value.strip():
                    texts.append("{} {}: {}".format(locale, key, value.strip()))
    return "\n".join(texts)[:4000]


class _QuotedTimestamp(str):
    """Keep ODPS date-time values as strings in YAML readers."""


class _SemanticsDumper(yaml.SafeDumper):
    """Render multiline text, including inline semantic documents, as YAML blocks."""


_SemanticsDumper.add_representer(
    str,
    lambda dumper, value: dumper.represent_scalar(
        "tag:yaml.org,2002:str", value, style="|" if "\n" in value else None
    ),
)


_SemanticsDumper.add_representer(
    _QuotedTimestamp,
    lambda dumper, value: dumper.represent_scalar(
        "tag:yaml.org,2002:str", value, style='"'
    ),
)


def _serialize_odps(path, value):
    if path.suffix.lower() == ".json":
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    data = copy.deepcopy(value)
    semantics = data.get("product", {}).get("semantics", {})
    if isinstance(semantics, dict) and isinstance(semantics.get("generatedAt"), str):
        semantics["generatedAt"] = _QuotedTimestamp(semantics["generatedAt"])
    return yaml.dump(data, Dumper=_SemanticsDumper, sort_keys=False, allow_unicode=True)


def _check_product_semantics(product):
    """Check that a default payload profile can be added safely."""
    semantics = product["product"].get("semantics", {})
    if not isinstance(semantics, dict) or "$ref" in semantics:
        raise ValueError(
            "Existing semantics reference cannot be modified automatically"
        )
    payloads = semantics.get("payloads", {})
    if not isinstance(payloads, dict) or "default" in payloads:
        raise ValueError(
            "Existing default payload semantics cannot be replaced automatically"
        )


def _assessed_artifact(report, report_path, decisions, payload_schema=None):
    """Load the assessed document and apply only explicit review decisions."""
    from .assessment import require_format_checker

    schema = json.loads(
        (Path(__file__).parent / "data" / "assessment-report.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(
        schema, format_checker=require_format_checker()
    ).validate(report)
    ref = urlsplit(report["artifact"]["reference"])
    if ref.scheme or ref.netloc or ref.query or ref.fragment:
        raise ValueError("Export requires a local JSON semantic artifact reference")
    artifact_path = (Path(report_path).resolve().parent / unquote(ref.path)).resolve()
    if artifact_path.suffix.lower() != ".json":
        raise ValueError("Export from an assessment requires a JSON semantic artifact")
    artifact = load_json(artifact_path)
    schema = json.loads(
        (Path(__file__).parent / "data" / "semantic-document.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(schema).validate(artifact)
    if decisions is None:
        return _described_document(artifact, report, payload_schema), artifact_path
    schema = json.loads(
        (Path(__file__).parent / "data" / "review-decisions.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(schema).validate(decisions)
    fields = {field["path"]: field for field in report["fields"]}
    if len(fields) != len(report["fields"]):
        raise ValueError("Duplicate assessment field path")
    original = {item["structural_path"]: item for item in artifact["mappings"]}
    if len(original) != len(artifact["mappings"]):
        raise ValueError("Duplicate semantic mapping path")
    mappings, seen = [], set()
    for decision in decisions["decisions"]:
        path, status = decision["structural_path"], decision["decision"]
        if path not in fields or path in seen:
            raise ValueError("Review decision has an unknown or duplicate path")
        seen.add(path)
        if status != "accept":
            continue
        matches = [
            c
            for c in fields[path].get("candidates", [])
            if c["conceptUri"] == decision["uri"]
        ]
        if len(matches) != 1:
            raise ValueError("Accepted URI must identify a reported candidate")
        previous = original.get(path)
        if previous is None and "*" in path.split("/"):
            raise ValueError(
                "Cannot recover an observed array pointer for this new decision"
            )
        candidate = matches[0]
        if previous and previous["concept_uri"] == decision["uri"]:
            mapping = dict(previous)
            mapping["decision"] = "accepted"
            mapping["selection"] = "explicit"
        else:
            discoveries = []
            for entry in candidate.get("discovery", []):
                if entry.get("queryOrigin") in (
                    "original",
                    "llmSuggested",
                ) and entry.get("searchMethod") in ("exactLabel", "broad"):
                    method = (
                        "direct_"
                        if entry["queryOrigin"] == "original"
                        else "llm_suggested_"
                    ) + ("exact" if entry["searchMethod"] == "exactLabel" else "broad")
                    if {"method": method} not in discoveries:
                        discoveries.append({"method": method})
            mapping = {
                "structural_path": path,
                "observed_pointer": (
                    previous["observed_pointer"]
                    if previous
                    else path.replace("~2", "*")
                ),
                "concept_uri": decision["uri"],
                "confidence": candidate.get("confidence"),
                "decision": "accepted",
                "selection": "explicit",
            }
            if discoveries:
                mapping["discovery"] = discoveries
        mappings.append(mapping)
    artifact["mappings"] = mappings
    artifact["unresolved_paths"] = sorted(
        set(fields) - {m["structural_path"] for m in mappings}
    )
    artifact["generated_at"] = _now()
    return _described_document(artifact, report, payload_schema), artifact_path


def _write_odps(
    report,
    decisions,
    args,
    output_path,
    input_paths,
    expected_product=None,
    assessment_reference=None,
    document=None,
    serialized_document=None,
    assessment=None,
    payload_schema=None,
):
    """Write an ODPS development output without changing its source."""
    snippet = Path(output_path).resolve()
    inline = args.placement == "inline"
    if inline and args.artifact:
        raise ValueError("--artifact is only used with --placement external")
    if not inline and not args.artifact:
        raise ValueError("--artifact is required with --placement external")
    artifact = Path(args.artifact).resolve() if args.artifact else None
    inputs = {Path(value).resolve() for value in input_paths if value}
    if snippet in inputs or (
        artifact is not None and (artifact in inputs or artifact == snippet)
    ):
        raise ValueError(
            "Output paths must be distinct from each other and the input files"
        )
    ref = None
    if artifact:
        ref = os.path.relpath(artifact, snippet.parent).replace(os.sep, "/")
        ref = "/".join(quote(part, safe="-._~") for part in ref.split("/"))
    if document is None:
        document = _semantic_document(report, decisions, payload_schema=payload_schema)
    if (
        args.semantics_action == "export"
        and args.format == "application/json"
        and args.json_layout == "fields"
    ):
        serialized_document = serialize_semantics(
            field_meanings(document, report), args.format
        )
    odps = _semantic_snippet(document, ref, inline, args.format, serialized_document)
    if assessment_reference:
        payloads = odps["product"]["semantics"]["payloads"]
        payloads["default"] = {
            "artifact": payloads["default"],
            "report": {"$ref": assessment_reference},
            "confidenceMethod": document["confidenceMethod"],
        }
    if args.product:
        product_path = Path(args.product).resolve()
        if product_path.parent != snippet.parent:
            raise ValueError(
                "Output product must be in the source product directory to preserve relative references"
            )
        product = _read_product(product_path)
        if expected_product is not None and product != expected_product:
            raise ValueError(
                "ODPS product changed during analysis; run the command again"
            )
        _check_product_semantics(product)
        semantics = product["product"].setdefault("semantics", {})
        semantics["generatedAt"] = odps["product"]["semantics"]["generatedAt"]
        payloads = semantics.setdefault("payloads", {})
        payloads["default"] = odps["product"]["semantics"]["payloads"]["default"]
        odps = product
    semantics = odps["product"]["semantics"]
    profile = semantics["payloads"]["default"]
    _add_vocabulary_sources(
        semantics, assessment or report, profile.get("artifact", profile)
    )
    if args.product:
        _validate_product(odps)
    if inline:
        _write(snippet, _serialize_odps(snippet, odps))
        return odps
    # Reserve both paths before writing to prevent accidental overwrite.
    with open(artifact, "x", encoding="utf-8") as artifact_file:
        try:
            with open(snippet, "x", encoding="utf-8") as snippet_file:
                try:
                    artifact_file.write(
                        serialized_document
                        if serialized_document is not None
                        else serialize_semantics(document, args.format)
                    )
                    snippet_file.write(_serialize_odps(snippet, odps))
                except Exception:
                    snippet.unlink(missing_ok=True)
                    raise
        except Exception:
            artifact.unlink(missing_ok=True)
            raise
    return odps


def _vocabulary_cache(args, mode="normal"):
    """Use the configured workspace's SQLite storage for vocabulary caching."""
    from open_data_products.plugins import open_workspace
    from .sqlite_cache import SQLiteVocabularyCache

    config = getattr(args, "config", None)
    workspace = open_workspace(
        getattr(args, "cache_workspace", "."),
        connections_file=Path(config).expanduser().resolve() if config else None,
    )
    return SQLiteVocabularyCache.from_workspace(
        workspace,
        getattr(args, "cache_ttl", None),
        getattr(args, "cache_empty_ttl", None),
        mode,
    )


def run(args):
    """Execute one semantics operation and return a process status."""
    try:
        if args.semantics_action == "config":
            if args.config_action == "setup":
                from .setup import configure

                return configure(args.connection, workspace_path=args.cache_workspace)
            from open_data_products.plugins import open_workspace
            from .connections import (
                migrate_legacy_profile,
                select_profile,
                plugin_settings,
                plugin_profiles,
            )

            workspace = open_workspace(args.cache_workspace)
            if args.config_action == "show":
                settings = plugin_settings(workspace)
                group = settings.get("connections")
                summary = {
                    "source": "plugin" if group is not None else "legacy_fallback",
                    "profiles": [],
                }
                if group is not None:
                    profiles, default = plugin_profiles(settings)
                    summary["default_connection"] = default
                    for name, profile in profiles.items():
                        summary["profiles"].append(
                            {
                                "name": name,
                                "rest_configured": True,
                                "sparql_configured": bool(profile.sparql_url),
                                "rest_auth": (
                                    "none"
                                    if profile.token_source == "none"
                                    else (
                                        "required"
                                        if profile.token_required
                                        else "optional"
                                    )
                                ),
                                "sparql_auth": (
                                    "none"
                                    if profile.sparql_token_source == "none"
                                    else "required"
                                ),
                            }
                        )
                print(
                    json.dumps(summary, indent=2)
                    if args.json
                    else yaml.safe_dump(summary, sort_keys=False).rstrip()
                )
                return 0
            if args.config_action == "test":
                from .sparql import search_exact
                from open_data_products.plugins import (
                    default_environment_file,
                    load_environment_file,
                )

                load_environment_file(default_environment_file(None))
                profile = select_profile(
                    workspace, args.config, args.connection, legacy_default="semantics"
                )
                statuses = {"rest": "ok", "sparql": "not_configured"}
                try:
                    search_concepts(
                        args.term, profile.base_url, profile=CredentialSnapshot(profile)
                    )
                except (ValueError, OSError, IntegrationError):
                    statuses["rest"] = "failed"
                if profile.sparql_url:
                    exact = replace(
                        profile,
                        base_url=profile.sparql_url,
                        token_source=profile.sparql_token_source,
                        token_env=profile.sparql_token_env,
                        keychain_service=profile.sparql_keychain_service,
                        keychain_account=profile.sparql_keychain_account,
                        token_required=True,
                    )
                    try:
                        search_exact(
                            args.term, CredentialSnapshot(exact), language=args.language
                        )
                        statuses["sparql"] = "ok"
                    except (ValueError, OSError, IntegrationError):
                        statuses["sparql"] = "failed"
                if args.json:
                    print(json.dumps(statuses))
                else:
                    print(
                        "REST: {}; SPARQL: {}".format(
                            statuses["rest"], statuses["sparql"]
                        )
                    )
                return 1 if "failed" in statuses.values() else 0
            selected = migrate_legacy_profile(workspace, args.config, args.connection)
            print(
                "Copied Semantics connection {} into plugin configuration; source unchanged".format(
                    selected
                )
            )
            return 0
        schema_path = getattr(args, "payload_schema", None)
        payload_schema = load_json(schema_path) if schema_path else None
        if schema_path and not isinstance(payload_schema, dict):
            raise ValueError("--payload-schema requires a JSON Schema object")
        if args.semantics_action == "context":
            from open_data_products._guided_handoff import (
                _default_env_file,
                _load_env_file,
            )
            from open_data_products.generation import (
                create_generation_client,
                resolve_generation_settings,
            )
            from .context import build_context

            output = Path(args.output).resolve()
            if output.exists():
                raise ValueError("Context output must be a new file")
            _load_env_file(_default_env_file(None))
            _professional_workflow(fresh=True)
            settings = resolve_generation_settings(config_path=args.llm_config)
            artifact = build_context(
                args.source_dir, create_generation_client(settings), settings.model
            )
            _write(output, json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
            if artifact["ignored_files"]:
                print(
                    "semantics: Skipped {} unsupported or symbolic-link entries; see ignored_files in the context artifact".format(
                        len(artifact["ignored_files"])
                    ),
                    file=sys.stderr,
                )
            if artifact["rendering"]["truncated"]:
                print(
                    "semantics: Context will be shortened during analysis; the artifact retains all statements",
                    file=sys.stderr,
                )
            validation = artifact["evidence_validation"]
            if validation["discarded_statements"] or validation["discarded_citations"]:
                print(
                    "semantics: Unsupported model claims or citations were omitted; see evidence_validation in the context artifact",
                    file=sys.stderr,
                )
            return 0
        if args.semantics_action == "cache":
            _vocabulary_cache(args).clear()
            print("Vocabulary cache cleared")
            return 0
        if args.semantics_action in ("search", "analyze"):
            if args.semantics_action == "analyze":
                if args.derived_context and (args.context or not args.llm):
                    raise ValueError(
                        "--derived-context requires --llm and cannot be combined with --context"
                    )
            professional_method = args.match_method in ("jaro-winkler", "jaccard")
            use_llm = args.semantics_action == "analyze" and args.llm
            if professional_method:
                _professional_scorer(args.match_method, fresh=True)
            if use_llm:
                _professional_workflow(fresh=not professional_method)
            from open_data_products._guided_handoff import (
                _default_env_file,
                _load_env_file,
            )

            _load_env_file(_default_env_file(None))
            from open_data_products.plugins import open_workspace
            from .connections import select_profile

            workspace = open_workspace(
                getattr(args, "cache_workspace", "."),
                connections_file=Path(args.config).expanduser().resolve(),
            )
            profile = select_profile(
                workspace, args.config, args.connection, legacy_default="semantics"
            )
            endpoint = profile.base_url
            mode = (
                "bypass"
                if getattr(args, "no_cache", False)
                else (
                    "refresh"
                    if getattr(args, "refresh", False)
                    else "offline" if getattr(args, "offline", False) else "normal"
                )
            )
            cache = _vocabulary_cache(args, mode)
            language = getattr(args, "language", "en")
            if args.semantics_action == "analyze" and mode == "offline" and args.llm:
                raise ValueError("--offline cannot be combined with --llm")

            def broad(term, base_url):
                search_profile = CredentialSnapshot(profile)
                return cache.search(
                    term,
                    search_profile,
                    language,
                    args.match_method,
                    "broad",
                    lambda: search_concepts(
                        term,
                        base_url,
                        profile=search_profile,
                        match_method=args.match_method,
                    ),
                )

            if args.semantics_action == "search":
                try:
                    result = broad(args.term, endpoint)
                except OfflineCacheMiss as exc:
                    result = {
                        "operation": "search",
                        "term": args.term,
                        "service": endpoint,
                        "candidates": [],
                        "partial": True,
                        "error": str(exc),
                        "cache": exc.cache_info,
                    }
            else:
                if bool(args.product) != bool(args.odps_output):
                    raise ValueError(
                        "--product and --odps-output must be provided together"
                    )
                source_product = _read_product(args.product) if args.product else None
                if source_product is not None:
                    product_file = Path(args.product).resolve()
                    output_file = Path(args.odps_output).resolve()
                    if (
                        product_file == output_file
                        or product_file.parent != output_file.parent
                    ):
                        raise ValueError(
                            "ODPS output must be a different file in the source product directory"
                        )
                    if output_file.exists():
                        raise ValueError("ODPS output already exists")
                    _check_product_semantics(source_product)
                if args.artifact and not args.product:
                    raise ValueError("--artifact requires --product and --odps-output")
                if args.output and Path(args.output).exists():
                    raise ValueError("Report output already exists")
                assessment_path = args.output
                if assessment_path:
                    assessment_file = Path(assessment_path).resolve()
                    other_paths = [
                        args.input,
                        args.product,
                        args.odps_output,
                        args.artifact,
                    ]
                    if assessment_file in {Path(p).resolve() for p in other_paths if p}:
                        raise ValueError(
                            "Report path must be distinct from input and output paths"
                        )
                if args.artifact and args.placement == "inline":
                    raise ValueError(
                        "--artifact is only used with --placement external"
                    )
                if args.artifact and Path(args.artifact).exists():
                    raise ValueError("Semantic artifact output already exists")
                extensions = {
                    "application/json": "json",
                    "application/yaml": "yaml",
                    "text/turtle": "ttl",
                    "application/rdf+xml": "rdf",
                    "application/ld+json": "jsonld",
                    "application/n-triples": "nt",
                    "application/trig": "trig",
                    "application/n-quads": "nq",
                }
                profile_file = (
                    Path(args.artifact).resolve()
                    if args.artifact
                    else assessment_file.with_name(
                        assessment_file.stem + ".semantics." + extensions[args.format]
                    )
                )
                protected = {
                    Path(p).resolve()
                    for p in (
                        args.input,
                        args.product,
                        args.odps_output,
                        args.output,
                        args.derived_context,
                    )
                    if p
                }
                if profile_file in protected:
                    raise ValueError(
                        "Semantic profile path must be distinct from inputs and other outputs"
                    )
                if profile_file.exists():
                    raise ValueError("Semantic profile output already exists")
                if args.product and args.placement == "external" and not args.artifact:
                    args.artifact = str(profile_file)
                context_omitted = 0
                context_unverified = False
                if args.derived_context:
                    from .context import _render_context

                    context_artifact = load_json(args.derived_context)
                    context, context_omitted = _render_context(context_artifact)
                    validation = context_artifact.get("evidence_validation", {})
                    if not isinstance(validation, dict):
                        raise ValueError("Invalid derived context evidence validation")
                    context_unverified = bool(
                        validation.get("discarded_statements")
                        or validation.get("discarded_citations")
                    )
                else:
                    context = args.context or (
                        _product_context(source_product)
                        if args.llm and source_product
                        else None
                    )
                if args.llm and not profile.sparql_url:
                    raise ValueError(
                        "--llm requires sparql_url in the semantics connection"
                    )
                model_used = []
                search_time_limit = getattr(args, "search_time_limit", None)
                if search_time_limit is None:
                    search_time_limit = getattr(
                        profile, "search_time_limit_seconds", 60
                    )
                model_used = []
                if profile.sparql_url:
                    from .sparql import search_exact, search_exact_batch

                    sparql_profile = replace(
                        profile,
                        base_url=profile.sparql_url,
                        token_source=profile.sparql_token_source,
                        token_env=profile.sparql_token_env,
                        keychain_service=profile.sparql_keychain_service,
                        keychain_account=profile.sparql_keychain_account,
                        token_required=True,
                    )
                    review = None
                    suggest = None
                    if args.llm:
                        llm_client = []

                        def configured_model():
                            if not llm_client:
                                from open_data_products.generation import (
                                    create_generation_client,
                                    resolve_generation_settings,
                                )

                                if not Path(args.llm_config).is_file():
                                    raise ValueError("LLM configuration not found")
                                settings = resolve_generation_settings(
                                    config_path=args.llm_config
                                )
                                client = create_generation_client(settings)
                                model_used[:] = [
                                    settings.model,
                                    getattr(settings, "provider", None),
                                ]
                                llm_client.append((client, settings.model))
                            return llm_client[0]

                        def review(fields, context):
                            from professional_semantics.llm import assess_fields

                            client, model = configured_model()
                            return assess_fields(fields, context, client, model)

                        def suggest(fields, context):
                            from professional_semantics.llm import suggest_search_terms

                            client, model = configured_model()
                            return suggest_search_terms(fields, context, client, model)

                    def exact(term):
                        search_profile = CredentialSnapshot(sparql_profile)
                        return cache.search(
                            term,
                            search_profile,
                            args.language,
                            args.match_method,
                            "exact",
                            lambda: search_exact(
                                term,
                                profile=search_profile,
                                language=args.language,
                                match_method=args.match_method,
                            ),
                        )

                    def exact_many(terms, deadline=None):
                        search_profile = CredentialSnapshot(sparql_profile)
                        return cache.search_many(
                            terms,
                            search_profile,
                            args.language,
                            args.match_method,
                            "exact",
                            lambda batch: search_exact_batch(
                                batch,
                                profile=search_profile,
                                language=args.language,
                                match_method=args.match_method,
                            ),
                            lambda term: search_exact(
                                term,
                                profile=search_profile,
                                language=args.language,
                                match_method=args.match_method,
                            ),
                            deadline=deadline,
                        )

                    result = analyze_two_stage(
                        load_json(args.input),
                        endpoint,
                        exact,
                        broad,
                        review,
                        context,
                        suggest=suggest,
                        record_trace=True,
                        search_time_limit=search_time_limit,
                        exact_batch=exact_many if args.llm else None,
                        match_method=args.match_method,
                        initial_exact_prefetch=exact_many,
                        parallel_workers=cache.rest_workers,
                    )
                    result["exact_service"] = sparql_profile.base_url
                    result["exact_language"] = args.language
                else:
                    result = analyze_payload(
                        load_json(args.input),
                        endpoint,
                        search=broad,
                        record_trace=True,
                        search_time_limit=search_time_limit,
                        match_method=args.match_method,
                        _parallel_workers=cache.rest_workers,
                    )
                if context_omitted:
                    result["partial"] = True
                    result.setdefault("limitations", []).append(
                        "Derived context shortened; see the context artifact"
                    )
                if context_unverified:
                    result["partial"] = True
                    result.setdefault("limitations", []).append(
                        "Unsupported derived context claims or citations were omitted"
                    )
                document = _semantic_document(result, payload_schema=payload_schema)
                from .assessment import build_assessment

                def relative(target, base):
                    relative_path = os.path.relpath(
                        Path(target).resolve(), base
                    ).replace(os.sep, "/")
                    return "/".join(
                        quote(part, safe="-._~") for part in relative_path.split("/")
                    )

                assessment = build_assessment(
                    result,
                    relative(profile_file, assessment_file.parent),
                    context_source=(
                        "other"
                        if args.derived_context
                        else ("userProvided" if args.context else "productMetadata")
                    ),
                    model=model_used[0] if model_used else None,
                    artifact=document,
                    provider=model_used[1] if model_used else None,
                )
                if (
                    args.derived_context
                    and "other" in assessment["process"]["context"]["sources"]
                ):
                    assessment["process"]["context"]["description"] = (
                        "Derived context artifact: "
                        + relative(Path(args.derived_context), assessment_file.parent)
                    )
                    if context_omitted:
                        assessment["process"]["context"]["truncated"] = True
                report_text = (
                    json.dumps(assessment, indent=2, ensure_ascii=False) + "\n"
                )
                profile_text = serialize_semantics(document, args.format)
                product_created = False
                profile_created = False
                with open(assessment_file, "x", encoding="utf-8") as report_handle:
                    try:
                        if not (args.product and args.placement == "external"):
                            with open(
                                profile_file, "x", encoding="utf-8"
                            ) as profile_handle:
                                profile_created = True
                                profile_handle.write(profile_text)
                        if args.product:
                            assessment_reference = relative(
                                assessment_file, Path(args.odps_output).resolve().parent
                            )
                            _write_odps(
                                result,
                                None,
                                args,
                                args.odps_output,
                                [args.input, args.product, args.output],
                                expected_product=source_product,
                                assessment_reference=assessment_reference,
                                document=document,
                                serialized_document=profile_text,
                                assessment=assessment,
                            )
                            product_created = True
                            if args.placement == "external":
                                profile_created = True
                        report_handle.write(report_text)
                    except Exception:
                        if profile_created:
                            profile_file.unlink(missing_ok=True)
                        if product_created:
                            Path(args.odps_output).unlink(missing_ok=True)
                        assessment_file.unlink(missing_ok=True)
                        raise
                if cache.warnings:
                    for warning in cache.warnings:
                        print("semantics: " + warning, file=sys.stderr)
                if args.json:
                    print(report_text, end="")
                return 1 if result.get("partial") else 0
            if cache.warnings:
                result["cache_warnings"] = cache.warnings
            output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
            if args.output:
                _write(args.output, output)
            if args.json or not args.output:
                print(output, end="")
            return 1 if result.get("partial") else 0
        report = load_json(args.report)
        decisions = load_json(args.decisions) if args.decisions else None
        document = None
        source_artifact = None
        if report.get("reportType") == "odps-semantic-assessment-report":
            document, source_artifact = _assessed_artifact(
                report, args.report, decisions, payload_schema
            )
        _write_odps(
            report,
            decisions,
            args,
            args.snippet,
            [args.report, args.decisions, args.product, source_artifact, schema_path],
            payload_schema=payload_schema,
            document=document,
        )
        return 0
    except jsonschema.ValidationError:
        print(
            "semantics: Generated artifact or ODPS development snippet is invalid",
            file=sys.stderr,
        )
        return 1
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IntegrationError,
        StorageError,
    ) as exc:
        print("semantics: " + str(exc), file=sys.stderr)
        return 1
