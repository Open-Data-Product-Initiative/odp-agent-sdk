"""OpenMetadata-specific CLI operations."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from typing import Dict
from uuid import UUID

from open_data_products.cli_core import print_error_payload
from open_data_products.odpc.catalog import iter_catalog_input_files
from open_data_products.integrations.config import IntegrationError, _UniqueLoader
from open_data_products.integrations.cli import _save_output_set
from open_data_products.integrations import _guided_cli
from open_data_products.integrations._guided_cli import _emit
from open_data_products.integrations._source import (
    UnknownCreateOutcome,
    _read_update_source,
)
from .openmetadata import (
    OpenMetadataAdapter,
    PlatformError,
    normalize_openmetadata_updated_dates,
)


def _interactive(args):
    return _guided_cli._interactive(args)


def _select(*args):
    return _guided_cli._select(*args)


def handle_integrations(args: argparse.Namespace) -> int:
    """Execute an integration command and return its exit status."""
    try:
        if not Path(args.config).expanduser().is_file():
            raise IntegrationError(
                "Connection configuration is required. Run 'open-data-products config setup' or supply an existing --config."
            )

        if args.integration_command == "list":
            import yaml
            from open_data_products.integrations.jira import load_jira_connection

            try:
                root = yaml.load(
                    Path(args.config).expanduser().read_text(encoding="utf-8"),
                    Loader=_UniqueLoader,
                )
            except (OSError, UnicodeError, yaml.YAMLError):
                raise IntegrationError("Cannot read connection configuration") from None
            if (
                not isinstance(root, dict)
                or root.get("version") != 1
                or not isinstance(root.get("connections"), dict)
            ):
                raise IntegrationError("Invalid connection configuration")
            profiles = []
            for name, entry in root["connections"].items():
                platform = entry.get("platform") if isinstance(entry, dict) else None
                if platform == "openmetadata":
                    profile = _select(args.config, name)[1]
                elif platform == "jira_cloud":
                    profile = load_jira_connection(args.config, name)
                else:
                    raise IntegrationError("Connection adapter is unavailable")
                profiles.append(
                    {"name": name, "platform": platform, "read_only": profile.read_only}
                )
            print(
                json.dumps(profiles, indent=2)
                if args.json
                else "\n".join(p["name"] + "\t" + p["platform"] for p in profiles)
            )
            return 0
        payload: Dict[str, object]
        with OpenMetadataAdapter(_select(args.config, args.connection)[1]) as adapter:
            if args.integration_command == "check":
                payload = dict(adapter.check_connection())
            elif args.integration_command == "discover":
                payload = adapter.discover_context(
                    product_id=args.id, query=args.query, limit=args.limit
                )
            elif args.integration_command == "domains":
                page = adapter.list_domains(limit=args.limit, after=args.after)
                payload = {
                    "domains": page.products,
                    "after": page.after,
                    "provenance": asdict(page.provenance),
                }
            elif args.integration_command == "domain-create":
                kwargs = {
                    "name": args.name,
                    "description": args.description,
                    "domain_type": args.type,
                    "display_name": args.display_name,
                    "parent": args.parent,
                }
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    domain_result = adapter.create_domain(
                        **kwargs, reviewed_sha256=args.reviewed_sha256
                    )
                    print(json.dumps(domain_result.to_dict(), indent=2))
                    return 0 if domain_result.status == "created" else 1
                domain_review = adapter.review_domain_create(**kwargs)
                print(json.dumps(domain_review.to_dict(), indent=2))
                return 0
            elif args.integration_action == "list":
                payload = adapter.list_products_odpc(
                    page_size=args.limit, after=args.after
                )
            elif args.integration_action == "search":
                payload = adapter.search_products_odpc(
                    args.query, offset=args.offset, limit=args.limit
                )
            elif args.integration_action == "compare":
                try:
                    product_id = str(UUID(args.id))
                except (ValueError, TypeError, AttributeError):
                    raise IntegrationError(
                        "A valid product UUID is required; names are not accepted"
                    ) from None
                source = Path(args.source).read_text(encoding="utf-8")
                comparison = adapter.compare_product(
                    source,
                    product_id=product_id,
                    domain=args.domain,
                    language=args.language,
                )
                payload = comparison.to_dict()
                if args.output:
                    _save_output_set(
                        [(Path(args.output), json.dumps(payload, indent=2) + "\n")]
                    )
                print(json.dumps(payload, indent=2))
                return 0 if comparison.source_validation.valid else 1
            elif args.integration_action == "create":
                source = Path(args.source).read_text(encoding="utf-8")
                if args.no_owner and args.owners:
                    raise IntegrationError("--no-owner cannot be combined with --owner")
                selected_owners = [] if args.no_owner else args.owners
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    creation_result = adapter.create_product(
                        source,
                        domain=args.domain,
                        language=args.language,
                        reviewed_sha256=args.reviewed_sha256,
                        source_path=args.source,
                        owners=selected_owners,
                        tags=args.tags,
                    )
                    print(json.dumps(creation_result.to_dict(), indent=2))
                    return 0 if creation_result.status == "created" else 1
                review = adapter.review_create(
                    source,
                    domain=args.domain,
                    language=args.language,
                    source_path=args.source,
                    owners=selected_owners,
                    tags=args.tags,
                )
                print(json.dumps(review.to_dict(), indent=2))
                return 0 if review.compatible else 1
            elif args.integration_action == "publish-fields":
                from .update import _read_update_source

                source = _read_update_source(args.source)
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    result = adapter.publish_odps_fields(
                        source,
                        product_id=args.id,
                        fields=args.fields,
                        reviewed_sha256=args.reviewed_sha256,
                    )
                    print(json.dumps(result, indent=2, ensure_ascii=False))
                    return 0 if result["status"] == "verified" else 1
                review = adapter.review_odps_fields(
                    source, product_id=args.id, fields=args.fields
                )
                print(json.dumps(review.to_dict(), indent=2, ensure_ascii=False))
                return 0
            elif args.integration_action == "recover-create":
                source = Path(args.source).read_text(encoding="utf-8")
                recovery_result = adapter.find_create_candidates(
                    source,
                    domain=args.domain,
                    language=args.language,
                    max_pages=args.max_pages,
                    source_path=args.source,
                )
                print(json.dumps(recovery_result, indent=2))
                return 0 if recovery_result["complete"] else 1
            elif args.integration_action == "contract-import":
                source = Path(args.source).read_text(encoding="utf-8")
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    import_result = adapter.import_contract(
                        source,
                        product_id=args.id,
                        object_name=args.object_name,
                        reviewed_sha256=args.reviewed_sha256,
                    )
                    print(json.dumps(import_result.to_dict(), indent=2))
                    return 0 if import_result.status == "created" else 1
                contract_review = adapter.review_contract_import(
                    source, product_id=args.id, object_name=args.object_name
                )
                print(json.dumps(contract_review.to_dict(), indent=2))
                report = contract_review.validation.get("odcsImportReport")
                return (
                    0
                    if contract_review.validation.get("valid") is True
                    and isinstance(report, dict)
                    and report.get("canImport") is True
                    else 1
                )
            elif args.integration_action == "contract-get":
                payload = adapter.get_contract_for_product(args.id)
            elif args.integration_action == "contract-source":
                source_result = adapter.get_preserved_contract_source(args.id)
                _save_output_set([(Path(args.output), source_result["yaml"])])
                payload = {
                    key: value for key, value in source_result.items() if key != "yaml"
                }
                payload["saved"] = True
            elif args.integration_action == "delete":
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    deletion_result = adapter.delete_product(
                        args.id,
                        reviewed_sha256=args.reviewed_sha256,
                        confirm_permanent=args.confirm_permanent,
                    )
                    print(json.dumps(deletion_result.to_dict(), indent=2))
                    return 0 if deletion_result.verification == "not_found_by_id" else 1
                delete_review = adapter.review_delete(args.id)
                print(json.dumps(delete_review.to_dict(), indent=2))
                return 0
            elif args.integration_action == "update":
                source_yaml = None
                if args.input:
                    from .update import _read_update_source

                    source_yaml = _read_update_source(args.input)
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError(
                            "Execution requires --reviewed-sha256 from a prior review"
                        )
                    update_result = adapter.update_product(
                        args.id,
                        title=args.title,
                        description=args.description,
                        domain=args.domain,
                        owners=args.owners,
                        tags=args.tags,
                        source_yaml=source_yaml,
                        reviewed_sha256=args.reviewed_sha256,
                    )
                    print(json.dumps(update_result.to_dict(), indent=2))
                    return (
                        0
                        if all(
                            value == "matched"
                            for value in update_result.comparison.values()
                        )
                        else 1
                    )
                update_review = adapter.review_update(
                    args.id,
                    title=args.title,
                    description=args.description,
                    domain=args.domain,
                    owners=args.owners,
                    tags=args.tags,
                    source_yaml=source_yaml,
                )
                print(json.dumps(update_review.to_dict(), indent=2))
                return 0
            else:
                try:
                    product_id = str(UUID(args.id))
                except (ValueError, TypeError, AttributeError):
                    raise IntegrationError(
                        "A valid product UUID is required; names are not accepted"
                    ) from None
                if args.include_extensions and args.format != "native":
                    raise IntegrationError(
                        "--include-extensions requires native format"
                    )
                if args.include_domains and args.format != "native":
                    raise IntegrationError("--include-domains requires native format")
                if args.provenance and not args.output:
                    raise IntegrationError("--provenance requires --output")
                if args.normalize_updated_timestamps and (
                    args.format != "odps" or not args.output or not args.provenance
                ):
                    raise IntegrationError(
                        "Timestamp normalization requires ODPS format, --output and --provenance"
                    )
                result = (
                    adapter.export_odps(product_id)
                    if args.format == "odps"
                    else adapter.get_product(
                        product_id,
                        include_extensions=args.include_extensions,
                        include_domains=args.include_domains,
                    )
                )
                normalized = (
                    normalize_openmetadata_updated_dates(result.data)
                    if args.normalize_updated_timestamps
                    and isinstance(result.data, str)
                    else None
                )
                validation_result = (
                    normalized.validation if normalized else result.validation
                )
                validation = (
                    validation_result.to_dict()
                    if validation_result is not None
                    else None
                )
                valid = validation is None or validation["valid"]
                strict = args.strict == "true"
                warnings = list(result.warnings)
                if not valid and not strict:
                    warnings.append("Validation failed; strict mode is disabled")
                payload = {
                    "provenance": asdict(result.provenance),
                    "validation": validation,
                    "warnings": warnings,
                    "saved": False,
                    "strict": strict,
                }
                if normalized:
                    payload["timestamp_normalizations"] = [
                        asdict(change) for change in normalized.changes
                    ]
                    warnings.append(
                        "Derived UTC dates lose time precision; the original export and timestamps are retained"
                    )
                if args.output and (valid or not strict):
                    findings_path = (
                        args.output + ".validation.json" if not valid else None
                    )
                    original_path = (
                        args.output + ".original.yaml" if normalized else None
                    )
                    paths = [
                        Path(p)
                        for p in (
                            args.output,
                            args.provenance,
                            findings_path,
                            original_path,
                        )
                        if p
                    ]
                    if len({str(p.resolve()) for p in paths}) != len(paths) or any(
                        p.exists() for p in paths
                    ):
                        raise IntegrationError(
                            "Output paths must be distinct and must not already exist"
                        )
                    body = (
                        normalized.normalized_yaml
                        if normalized
                        else (
                            result.data
                            if isinstance(result.data, str)
                            else json.dumps(result.data, indent=2) + "\n"
                        )
                    )
                    files = []
                    if original_path and normalized:
                        files.append((Path(original_path), normalized.original_yaml))
                    if findings_path:
                        files.append(
                            (
                                Path(findings_path),
                                json.dumps(validation, indent=2) + "\n",
                            )
                        )
                    files.append((Path(args.output), body))
                    if args.provenance:
                        provenance = asdict(result.provenance)
                        if normalized:
                            provenance["timestamp_normalizations"] = [
                                asdict(change) for change in normalized.changes
                            ]
                        files.append(
                            (
                                Path(args.provenance),
                                json.dumps(provenance, indent=2) + "\n",
                            )
                        )
                    _save_output_set(files)
                    payload["saved"] = True
                elif args.output and not valid:
                    payload["message"] = (
                        "Validation failed; strict mode blocked saving the document"
                    )
                if not args.output and args.format == "native":
                    payload["data"] = result.data
                elif not args.output and args.format == "odps":
                    payload["message"] = "Use --output to save the ODPS document"
                print(json.dumps(payload, indent=2))
                return 0 if valid or not strict else 1
        print(json.dumps(payload, indent=2))
        return 0
    except (IntegrationError, OSError, UnicodeError) as exc:
        # File and network exceptions can include sensitive paths or response content.
        message = (
            str(exc)
            if isinstance(exc, IntegrationError)
            else "Unable to read or write a local file"
        )
        print_error_payload(message, as_json=getattr(args, "json", False))
        return 1


def guided_create(adapter, args):  # type: ignore[no-untyped-def]
    interactive = _interactive(args)
    source = Path(args.source)
    if source.is_file():
        files = [source] if source.suffix.lower() in (".yaml", ".yml", ".json") else []
    elif source.is_dir():
        files = iter_catalog_input_files(source, recursive=True)
    else:
        raise IntegrationError("Source file or folder does not exist")
    if not files:
        raise IntegrationError("No YAML or JSON product files found")
    entries = []
    for path in files:
        entry = {"file": str(path), "domain": args.domain, "status": "skipped"}
        try:
            text = path.read_text(encoding="utf-8")
            review = adapter.review_create(
                text,
                domain=args.domain,
                source_path=str(path),
                owners=args.owners,
                tags=args.tags,
            )
            entry["review"] = review.to_dict()
            if not review.executable:
                entry["reason"] = (
                    "Invalid, incompatible or read-only; inspect review findings"
                )
            else:
                candidates = adapter.find_create_candidates(
                    text, domain=args.domain, source_path=str(path)
                )
                entry["candidates"] = candidates
                if not candidates.get("complete") or candidates.get("candidates"):
                    entry["reason"] = (
                        "Possible duplicates or incomplete duplicate check"
                    )
                else:
                    entry["status"] = "eligible"
                    entry["_source"] = text
                    entry["_digest"] = review.review_sha256
        except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
            if isinstance(exc, (PlatformError, OSError, UnicodeError)):
                entry["status"] = "failed"
            entry["reason"] = (
                str(exc)
                if isinstance(exc, IntegrationError)
                else "Unable to read or review source"
            )
        entries.append(entry)
    identifiers = {}
    for entry in entries:
        review = entry.get("review")
        if isinstance(review, dict) and review.get("product_id"):
            ident = review["product_id"]
            identifiers[ident] = identifiers.get(ident, 0) + 1
    for entry in entries:
        review = entry.get("review")
        if (
            isinstance(review, dict)
            and identifiers.get(review.get("product_id"), 0) > 1
        ):
            entry["status"] = "skipped"
            entry["reason"] = "Multiple source files have the same product identifier"
    if not interactive:
        report = {
            "connection": adapter.profile.name,
            "domain": args.domain,
            "status": "review_only",
            "message": "Creation requires an interactive terminal. For automation use openmetadata api products create with --reviewed-sha256 and --execute.",
            "products": [
                {k: v for k, v in entry.items() if not k.startswith("_")}
                for entry in entries
            ],
        }
        _emit(report, args.json)
        return 1
    print(
        f"Platform: {adapter.profile.platform}; connection: {adapter.profile.name}; destination domain: {args.domain}"
    )
    print(
        "Duplicate checks are permission-limited and cannot prevent concurrent creates."
    )
    for entry in entries:
        shown = {k: v for k, v in entry.items() if not k.startswith("_")}
        if isinstance(shown.get("review"), dict):
            shown["review"] = {
                k: v for k, v in shown["review"].items() if k != "review_sha256"
            }
        print(json.dumps(shown, indent=2, ensure_ascii=False))
    eligible = [entry for entry in entries if entry["status"] == "eligible"]
    if not eligible:
        print("No eligible products to create.")
        return 1
    try:
        confirmation = (
            input(f"Create {len(eligible)} eligible product(s)? [y/N] ").strip().lower()
        )
    except EOFError:
        confirmation = ""
    if confirmation not in ("y", "yes"):
        for entry in eligible:
            entry["status"] = "skipped"
            entry["reason"] = "Not confirmed"
    else:
        for entry in eligible:
            try:
                path = Path(entry["file"])
                current = path.read_text(encoding="utf-8")
                if current != entry["_source"]:
                    entry["status"] = "skipped"
                    entry["reason"] = "Source changed after review"
                    continue
                candidates = adapter.find_create_candidates(
                    current, domain=args.domain, source_path=str(path)
                )
                if not candidates.get("complete") or candidates.get("candidates"):
                    entry["status"] = "skipped"
                    entry["reason"] = (
                        "Possible duplicates or incomplete duplicate check before creation"
                    )
                    continue
                result = adapter.create_product(
                    current,
                    domain=args.domain,
                    source_path=str(path),
                    owners=args.owners,
                    tags=args.tags,
                    reviewed_sha256=entry["_digest"],
                )
                entry["result"] = result.to_dict()
                entry["status"] = "created" if result.status == "created" else "failed"
                if result.status != "created":
                    entry["reason"] = (
                        "Product may exist; inspect the returned outcome before retrying"
                    )
            except UnknownCreateOutcome as exc:
                entry["status"] = "uncertain"
                entry["reason"] = str(exc)
            except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
                entry["status"] = "failed"
                entry["reason"] = (
                    str(exc)
                    if isinstance(exc, IntegrationError)
                    else "Unable to read or execute source"
                )
    print("Results:")
    for entry in entries:
        if isinstance(entry.get("review"), dict):
            entry["review"] = {
                k: v for k, v in entry["review"].items() if k != "review_sha256"
            }
        print(
            json.dumps(
                {k: v for k, v in entry.items() if not k.startswith("_")},
                ensure_ascii=False,
            )
        )
    return 0 if all(e["status"] == "created" for e in entries) else 1


def guided_mutate(adapter, args):  # type: ignore[no-untyped-def]
    try:
        product_id = str(UUID(args.id))
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError(
            "A valid product UUID is required; names are not accepted"
        ) from None
    is_delete = args.guided_action == "delete"
    input_source = None
    if not is_delete and args.input:
        input_source = _read_update_source(args.input)
    kwargs = (
        {}
        if is_delete
        else {
            "title": args.title,
            "description": args.description,
            "domain": args.domain,
            "owners": args.owners,
            "tags": args.tags,
        }
    )
    if input_source is not None:
        kwargs["source_yaml"] = input_source
    if args.execute:
        if not args.reviewed_sha256:
            raise IntegrationError(
                "Execution requires --reviewed-sha256 from a prior review"
            )
        if is_delete and not args.confirm_permanent:
            raise IntegrationError("Deletion requires --confirm-permanent")
        digest = args.reviewed_sha256
    else:
        review = (
            adapter.review_delete(product_id)
            if is_delete
            else adapter.review_update(product_id, **kwargs)
        )
        result = review.to_dict()
        if _interactive(args):
            result.pop("review_sha256", None)
        _emit(result, args.json)
        if not _interactive(args):
            return 0
        if not review.write_enabled:
            raise IntegrationError("The connection is configured read-only")
        question = (
            "Permanently and recursively delete this product? [y/N] "
            if is_delete
            else "Apply these product changes? [y/N] "
        )
        try:
            confirm = input(question).strip().lower()
        except EOFError:
            confirm = ""
        if confirm not in ("y", "yes"):
            print("Cancelled; no changes made.")
            return 1
        digest = review.review_sha256
        if input_source is not None and _read_update_source(args.input) != input_source:
            raise IntegrationError("ODPS input changed after review; review again")
    if is_delete:
        result = adapter.delete_product(
            product_id, reviewed_sha256=digest, confirm_permanent=True
        )
        _emit(result.to_dict(), args.json)
        return 0 if result.verification == "not_found_by_id" else 1
    result = adapter.update_product(product_id, reviewed_sha256=digest, **kwargs)
    _emit(result.to_dict(), args.json)
    return 0 if all(value == "matched" for value in result.comparison.values()) else 1
