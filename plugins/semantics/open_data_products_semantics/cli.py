"""Run semantics operations from the SDK command bridge."""

import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote

import yaml
import jsonschema

from .core import (
    analyze_payload,
    analyze_two_stage,
    export_semantics,
    load_json,
    search_concepts,
    serialize_semantics,
)
from .cache import CredentialSnapshot, OfflineCacheMiss, VocabularyCache
from open_data_products.integrations.config import (
    IntegrationError,
    load_integration_config,
)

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
    schema_path = Path(__file__).parent / "data" / "odps-4.3-development.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if next(jsonschema.Draft202012Validator(schema).iter_errors(product), None):
        raise ValueError(
            "Product does not match the pinned ODPS 4.3 development schema"
        )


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


def _serialize_odps(path, value):
    if path.suffix.lower() == ".json":
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    return yaml.safe_dump(value, sort_keys=False, allow_unicode=True)


def _write_odps(
    report, decisions, args, output_path, input_paths, expected_product=None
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
    document, odps = export_semantics(
        report, decisions, ref, inline=inline, format=args.format
    )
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
        semantics = product["product"].setdefault("semantics", {})
        if not isinstance(semantics, dict) or "$ref" in semantics:
            raise ValueError(
                "Existing semantics reference cannot be modified automatically"
            )
        payloads = semantics.setdefault("payloads", {})
        if not isinstance(payloads, dict) or "default" in payloads:
            raise ValueError(
                "Existing default payload semantics cannot be replaced automatically"
            )
        payloads["default"] = odps["product"]["semantics"]["payloads"]["default"]
        _validate_product(product)
        odps = product
    if inline:
        _write(snippet, _serialize_odps(snippet, odps))
        return odps
    # Reserve both paths before writing to prevent accidental overwrite.
    with open(artifact, "x", encoding="utf-8") as artifact_file:
        try:
            with open(snippet, "x", encoding="utf-8") as snippet_file:
                try:
                    artifact_file.write(serialize_semantics(document, args.format))
                    snippet_file.write(_serialize_odps(snippet, odps))
                except Exception:
                    snippet.unlink(missing_ok=True)
                    raise
        except Exception:
            artifact.unlink(missing_ok=True)
            raise
    return odps


def run(args):
    """Execute one semantics operation and return a process status."""
    try:
        if args.semantics_action == "cache":
            VocabularyCache(directory=args.cache_dir).clear()
            print("Vocabulary cache cleared")
            return 0
        if args.semantics_action in ("search", "analyze"):
            from open_data_products._guided_handoff import (
                _default_env_file,
                _load_env_file,
            )

            _load_env_file(_default_env_file(None))
            connections = load_integration_config(args.config)
            profile = connections.select(args.connection)
            if profile.platform != "semantics":
                raise ValueError("Selected connection is not a semantics connection")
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
            cache = VocabularyCache(
                getattr(args, "cache_dir", None),
                getattr(args, "cache_ttl", 604800),
                getattr(args, "cache_empty_ttl", 3600),
                mode,
            )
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
                    semantics = source_product["product"].get("semantics", {})
                    if not isinstance(semantics, dict) or "$ref" in semantics:
                        raise ValueError(
                            "Existing semantics reference cannot be modified automatically"
                        )
                    payloads = semantics.get("payloads", {})
                    if not isinstance(payloads, dict) or "default" in payloads:
                        raise ValueError(
                            "Existing default payload semantics cannot be replaced automatically"
                        )
                if args.artifact and not args.product:
                    raise ValueError("--artifact requires --product and --odps-output")
                if args.output and Path(args.output).exists():
                    raise ValueError("Report output already exists")
                if args.product and args.placement == "external" and not args.artifact:
                    raise ValueError("--artifact is required with --placement external")
                if args.artifact and args.placement == "inline":
                    raise ValueError(
                        "--artifact is only used with --placement external"
                    )
                if args.artifact and Path(args.artifact).exists():
                    raise ValueError("Semantic artifact output already exists")
                context = args.context or (
                    _product_context(source_product)
                    if args.llm and source_product
                    else None
                )
                if args.llm and (not profile.sparql_url or not context):
                    raise ValueError(
                        "--llm requires sparql_url in the semantics connection and --context or product details"
                    )
                if profile.sparql_url:
                    from .sparql import search_exact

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
                    if args.llm:

                        def review(fields, context):
                            from open_data_products.generation import (
                                create_generation_client,
                                resolve_generation_settings,
                            )
                            from open_data_products._guided_handoff import (
                                _default_env_file,
                                _load_env_file,
                            )
                            from .llm import assess_fields

                            if not Path(args.llm_config).is_file():
                                raise ValueError("LLM configuration not found")
                            _load_env_file(_default_env_file(None))
                            settings = resolve_generation_settings(
                                config_path=args.llm_config
                            )
                            return assess_fields(
                                fields,
                                context,
                                create_generation_client(settings),
                                settings.model,
                            )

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

                    result = analyze_two_stage(
                        load_json(args.input),
                        endpoint,
                        exact,
                        broad,
                        review,
                        context,
                    )
                    result["exact_service"] = sparql_profile.base_url
                    result["exact_language"] = args.language
                else:
                    result = analyze_payload(
                        load_json(args.input), endpoint, search=broad
                    )
                _, draft = export_semantics(result, inline=True, format=args.format)
                result["odps_semantics"] = draft["product"]["semantics"]
                if args.product:
                    updated = _write_odps(
                        result,
                        None,
                        args,
                        args.odps_output,
                        [args.input, args.product, args.output],
                        expected_product=source_product,
                    )
                    result["odps_semantics"] = updated["product"]["semantics"]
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
        _write_odps(
            report,
            decisions,
            args,
            args.snippet,
            [args.report, args.decisions, args.product],
        )
        return 0
    except jsonschema.ValidationError:
        print(
            "semantics: Generated artifact or ODPS development snippet is invalid",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError, KeyError, TypeError, IntegrationError) as exc:
        print("semantics: " + str(exc), file=sys.stderr)
        return 1
