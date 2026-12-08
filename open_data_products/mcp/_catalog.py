"""Reviewed MCP access to supported product catalogs."""

from argparse import Namespace
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID
import json
import os
import re
import hashlib

import yaml

from ..integrations._guided_cli import _select
from ..integrations.adapter import open_integration
from ..integrations.config import IntegrationError
from ._handover import _guard
from ._response import json_envelope


def _load_professional_ontos():
    try:
        from professional_databricks.ontos import ProfessionalOntosAdapter
    except ModuleNotFoundError as exc:
        if exc.name != "professional_databricks":
            raise
        raise IntegrationError(
            "Databricks write workflows require professional-databricks"
        ) from None
    return ProfessionalOntosAdapter


@contextmanager
def _connection(args, *, allow_aws=False, professional=False):
    from .._guided_handoff import _default_env_file, _load_env_file

    previous_keys = set(os.environ)
    loaded_values = {}
    try:
        _load_env_file(_default_env_file(args.get("env_file")))
        loaded_values = {
            key: os.environ[key] for key in set(os.environ) - previous_keys
        }
        _, profile = _select(args.get("config"), args.get("connection"))
        platforms = (
            ("openmetadata", "databricks", "aws")
            if allow_aws
            else ("openmetadata", "databricks")
        )
        if profile.platform not in platforms:
            raise IntegrationError(
                "The connection must use OpenMetadata or Databricks Ontos"
            )
        if professional and profile.platform == "databricks":
            adapter_factory = _load_professional_ontos()
        else:
            adapter_factory = open_integration
        with adapter_factory(profile) as adapter:
            yield profile, adapter
    except Exception as exc:
        message = str(exc)
        for key, value in loaded_values.items():
            if (
                re.search(r"(?:TOKEN|SECRET|PASSWORD|API_KEY)", key, re.I)
                and len(value) >= 8
            ):
                message = message.replace(value, "<redacted>")
        if message != str(exc):
            raise IntegrationError(message) from None
        raise
    finally:
        for key, value in loaded_values.items():
            if os.environ.get(key) == value:
                os.environ.pop(key, None)


def _product_id(args):
    try:
        return str(UUID(args["product_id"]))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid product UUID is required") from None


def _read_source(args):
    path = Path(args["input"]).expanduser()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Input must be a regular file no larger than 5 MiB")
    with path.open("rb") as source:
        data = source.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("Input must be a regular file no larger than 5 MiB")
    return path, data.decode("utf-8")


def _approved(args):
    if args.get("approved") is not True:
        raise ValueError("approved must be true before writing")


def _check_platform_options(profile, args):
    if "with_contract" in args and not isinstance(args["with_contract"], bool):
        raise ValueError("with_contract must be a boolean")
    if profile.platform == "databricks" and any(
        args.get(key) for key in ("domain", "owners", "tags")
    ):
        raise ValueError("domain, owners and tags are only supported for OpenMetadata")
    if profile.platform == "openmetadata" and (
        args.get("with_contract") or args.get("contract_profile")
    ):
        raise ValueError(
            "with_contract and contract_profile are only supported for Ontos; OpenMetadata reviews linked contracts automatically"
        )


def _catalog_refs(document):
    catalog = document.get("catalog", {})
    references = catalog.get("productReferences", [])
    if not isinstance(references, list):
        raise IntegrationError("The catalog returned invalid product references")
    return [
        {
            key: ref.get(key)
            for key in ("id", "productID", "productVersion", "name", "status")
            if key in ref
        }
        for ref in references
        if isinstance(ref, dict)
    ]


def _catalog_provenance(document):
    metadata = document.get("catalog", {}).get("metadata", {})
    source = metadata.get("x-source", {}) if isinstance(metadata, dict) else {}
    return source if isinstance(source, dict) else {}


def _product_summary(data):
    if not isinstance(data, dict):
        raise IntegrationError("The platform returned invalid product metadata")
    return {
        key: data.get(key)
        for key in (
            "id",
            "name",
            "displayName",
            "fullyQualifiedName",
            "version",
            "status",
        )
        if key in data
    }


def _namespace(args, action):
    return Namespace(
        ontos_action=action,
        id=args.get("product_id"),
        input=args.get("input"),
        native_input=None,
        with_contract=args.get("with_contract", False),
        contract_profile=args.get("contract_profile", "default"),
    )


def _list(args):
    with _connection(args) as (profile, adapter):
        document = adapter.list_products_odpc()
        refs = _catalog_refs(document)
        return json_envelope(
            {
                "platform": profile.platform,
                "products": refs,
                "count": len(refs),
                "provenance": _catalog_provenance(document),
            }
        )


def _search(args):
    with _connection(args) as (profile, adapter):
        document = adapter.search_products_odpc(
            args["query"], offset=args.get("offset", 0), limit=args.get("limit", 20)
        )
        refs = _catalog_refs(document)
        return json_envelope(
            {
                "platform": profile.platform,
                "products": refs,
                "count": len(refs),
                "provenance": _catalog_provenance(document),
            }
        )


def _get(args):
    product_id = _product_id(args)
    with _connection(args) as (profile, adapter):
        result = adapter.get_product(product_id)
        data = result if profile.platform == "databricks" else result.data
        return json_envelope(
            {"platform": profile.platform, "product": _product_summary(data)}
        )


def _compare(args):
    _, source = _read_source(args)
    with _connection(args, allow_aws=True) as (profile, adapter):
        _check_platform_options(profile, args)
        if profile.platform == "aws":
            if not args.get("language") or args.get("domain"):
                raise ValueError(
                    "AWS comparison requires language and uses the configured domain"
                )
            result = adapter.compare_product(
                source,
                product_id=args["product_id"],
                language=args["language"],
                revision=args.get("revision"),
            )
            validation = result["source_validation"]
            result["source_validation"] = {
                "valid": validation["valid"],
                "spec": validation["spec"],
                "version": validation["version"],
                "error_count": len(validation["errors"]),
            }
            for field in result["fields"]:
                field.pop("aws_value", None)
        elif profile.platform == "databricks":
            if args.get("language") not in (None, "en") or args.get("revision"):
                raise ValueError(
                    "Ontos comparison supports English and no revision option"
                )
            product_id = _product_id(args)
            result = adapter.compare_product(source, product_id=product_id)
        else:
            if args.get("revision"):
                raise ValueError(
                    "Revision selection is not supported for this connection"
                )
            product_id = _product_id(args)
            domain = args.get("domain")
            if not domain:
                raise ValueError("domain is required for OpenMetadata comparison")
            result = adapter.compare_product(
                source,
                product_id=product_id,
                domain=domain,
                language=args.get("language", "en"),
            )
            result = result.to_dict()
        for field in result.get("fields", []):
            if isinstance(field, dict):
                field.pop("source_value", None)
                field.pop("platform_value", None)
        envelope = json_envelope(result)
        validation = result.get("source_validation")
        if isinstance(validation, dict) and validation.get("valid") is False:
            envelope["isError"] = True
        return envelope


def _export(args):
    _approved(args)
    if args.get("format", "odps") not in ("odps", "odpc", "odps-draft"):
        raise ValueError("format must be odps, odps-draft or odpc")
    if args.get("odps_version", "4.1") not in ("4.1", "4.2"):
        raise ValueError("odps_version must be 4.1 or 4.2")
    from ..integrations.cli import _save_output_set
    from ..integrations._serialization import _fingerprint

    target = Path(args["output"]).expanduser()
    with _connection(args, allow_aws=True) as (profile, adapter):
        if profile.platform == "aws":
            if (
                args.get("format") != "odps-draft"
                or not args.get("language")
                or not args.get("product_id")
            ):
                raise ValueError(
                    "AWS draft export requires product_id, language and format odps-draft"
                )
            if args.get("odps_version", "4.2") != "4.2":
                raise ValueError("AWS draft export supports ODPS 4.2")
            if target.suffix.lower() not in (".yaml", ".yml", ".json"):
                raise ValueError(
                    "ODPS output must use a .yaml, .yml or .json extension"
                )
            result = adapter.draft_product(
                product_id=args["product_id"],
                language=args["language"],
                revision=args.get("revision"),
            )
            document = result.pop("draft")
            content = (
                json.dumps(document, indent=2, ensure_ascii=False) + "\n"
                if target.suffix.lower() == ".json"
                else yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
            )
            _save_output_set(
                [
                    (target, content),
                    (
                        Path(str(target) + ".evidence.json"),
                        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                    ),
                ]
            )
            return json_envelope(
                {
                    "status": "draft",
                    "platform": "aws",
                    "output_id": target.name,
                    "evidence_id": target.name + ".evidence.json",
                    "valid": result["validation"]["valid"],
                    "warning": "Incomplete draft; review and complete it before use.",
                }
            )
        if args.get("language") is not None or args.get("revision") is not None:
            raise ValueError(
                "Language and revision options for export are supported only for AWS"
            )
        if args.get("format", "odps") == "odpc":
            if target.suffix.lower() not in (".yaml", ".yml", ".json"):
                raise ValueError(
                    "ODPC output must use a .yaml, .yml or .json extension"
                )
            document = adapter.list_products_odpc()
            content = (
                json.dumps(document, indent=2, ensure_ascii=False) + "\n"
                if target.suffix.lower() == ".json"
                else yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
            )
            files = [(target, content)]
        else:
            product_id = _product_id(args)
            if profile.platform == "databricks":
                native = adapter.get_product(product_id)
                from ..integrations._ontos_mapping import restore_odps

                if args.get("format") == "odps-draft":
                    from ..integrations._ontos_cli import _native_odps_draft

                    document = _native_odps_draft(
                        native, args.get("odps_version", "4.1")
                    )
                else:
                    document = restore_odps(native)
                content = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
                baseline = {
                    "product_id": product_id,
                    "destination": profile.base_url,
                    "sha256": _fingerprint(native),
                }
                files = [
                    (target, content),
                    (
                        Path(str(target) + ".baseline.json"),
                        json.dumps(baseline, indent=2) + "\n",
                    ),
                ]
            else:
                if args.get("format") == "odps-draft":
                    raise ValueError(
                        "ODPS draft conversion is supported for Ontos connections"
                    )
                result = adapter.export_odps(product_id)
                if result.validation is not None and not result.validation.valid:
                    raise IntegrationError(
                        "Exported ODPS did not pass validation; output was not written"
                    )
                files = [(target, result.data)]
        _save_output_set(files)
        payload = {
            "status": "exported",
            "platform": profile.platform,
            "output_id": target.name,
            "format": args.get("format", "odps"),
        }
        if args.get("format") == "odps-draft":
            payload["warning"] = (
                "The ODPS draft is incomplete; review and complete it before creating a version."
            )
        return json_envelope(payload)


def _review(args):
    action = args["action"]
    if action not in ("create", "update", "delete"):
        raise ValueError("Unknown catalog operation")
    if action in ("update", "delete"):
        _product_id(args)
    with _connection(args, professional=True) as (profile, adapter):
        _check_platform_options(profile, args)
        if profile.platform == "databricks":
            from professional_databricks._ontos_cli import _review as ontos_review

            if action != "delete":
                _read_source(args)
            review = ontos_review(adapter, _namespace(args, action))
            proposed = review.get("proposed") or {}
            current = review.get("current") or {}
            result = {
                "action": action,
                "platform": "databricks",
                "product_id": args.get("product_id"),
                "current": _product_summary(current) if current else None,
                "proposed": _product_summary(proposed) if proposed else None,
                "source_sha256": review.get("source_sha256"),
                "review_sha256": review["review_sha256"],
                "write_enabled": not profile.read_only,
                "warnings": review.get("warnings", []),
            }
            if review.get("contract"):
                contract = review["contract"]
                result["contract"] = {
                    "profile": contract["profile"],
                    "source_sha256": contract["source_sha256"],
                    "id": contract["document"]["id"],
                }
        elif action == "delete":
            result = adapter.review_delete(_product_id(args)).to_dict()
        elif action == "create":
            path, source = _read_source(args)
            if not args.get("domain"):
                raise ValueError("domain is required for OpenMetadata creation")
            review = adapter.review_create(
                source,
                domain=args["domain"],
                source_path=str(path),
                owners=args.get("owners"),
                tags=args.get("tags"),
            )
            result = review.to_dict()
            if review.executable:
                candidates = adapter.find_create_candidates(
                    source, domain=args["domain"], source_path=str(path)
                )
                result["duplicate_check"] = candidates
                result["can_create"] = bool(
                    candidates.get("complete")
                ) and not candidates.get("candidates")
            else:
                result["can_create"] = False
        else:
            _, source = _read_source(args)
            result = adapter.review_update(
                _product_id(args), source_yaml=source
            ).to_dict()
        return json_envelope(result)


def _apply(args, delete=False):
    _approved(args)
    action = "delete" if delete else args["action"]
    if action not in (("delete",) if delete else ("create", "update")):
        raise ValueError("Invalid operation for this tool")
    if delete and args.get("confirm_permanent") is not True:
        raise ValueError("confirm_permanent must be true for permanent deletion")
    if not args.get("reviewed_sha256"):
        raise ValueError("reviewed_sha256 from a prior review is required")
    if action != "create":
        _product_id(args)
    with _connection(args, professional=True) as (profile, adapter):
        if profile.read_only:
            raise IntegrationError("The connection is configured read-only")
        _check_platform_options(profile, args)
        if profile.platform == "databricks":
            from professional_databricks._ontos_cli import (
                _review as ontos_review,
                _execute_create,
                _verify_write,
            )

            if action != "delete":
                _read_source(args)
            request = _namespace(args, action)
            review = ontos_review(adapter, request)
            if review["review_sha256"] != args["reviewed_sha256"]:
                raise IntegrationError("Review digest does not match; review again")
            if (
                ontos_review(adapter, request)["review_sha256"]
                != review["review_sha256"]
            ):
                raise IntegrationError("Source or target changed; review again")
            contract_id = None
            if action == "create":
                result, contract_id = _execute_create(adapter, review)
            elif action == "update":
                result = adapter.update_product(_product_id(args), review["proposed"])
            else:
                adapter.delete_product(_product_id(args))
                return json_envelope(
                    {
                        "status": "delete_requested",
                        "product_id": _product_id(args),
                        "verification": "delete request succeeded",
                    }
                )
            if not contract_id:
                _verify_write(adapter, review["proposed"], result)
            payload = {"status": "verified", "product_id": result.get("id")}
            if contract_id:
                payload["contract_id"] = contract_id
            return json_envelope(payload)
        if delete:
            result = adapter.delete_product(
                _product_id(args),
                reviewed_sha256=args["reviewed_sha256"],
                confirm_permanent=True,
            )
        elif action == "create":
            path, source = _read_source(args)
            if not args.get("domain"):
                raise ValueError("domain is required for OpenMetadata creation")
            candidates = adapter.find_create_candidates(
                source, domain=args["domain"], source_path=str(path)
            )
            if not candidates.get("complete") or candidates.get("candidates"):
                raise IntegrationError(
                    "Possible duplicates or incomplete duplicate check; inspect the destination before creation"
                )
            result = adapter.create_product(
                source,
                domain=args["domain"],
                source_path=str(path),
                owners=args.get("owners"),
                tags=args.get("tags"),
                reviewed_sha256=args["reviewed_sha256"],
            )
        else:
            _, source = _read_source(args)
            result = adapter.update_product(
                _product_id(args),
                source_yaml=source,
                reviewed_sha256=args["reviewed_sha256"],
            )
        payload = result.to_dict()
        envelope = json_envelope(payload)
        if (
            (action == "create" and payload.get("status") != "created")
            or (
                action == "update"
                and any(
                    value != "matched"
                    for value in payload.get("comparison", {}).values()
                )
            )
            or (delete and payload.get("verification") != "not_found_by_id")
        ):
            envelope["isError"] = True
        return envelope


def _version_args(args):
    if bool(args.get("version")) == bool(args.get("bump")):
        raise ValueError("Provide exactly one of version or bump")
    if args.get("bump") not in (None, "major", "minor", "patch"):
        raise ValueError("bump must be major, minor or patch")
    _read_source(args)
    return Namespace(
        id=_product_id(args),
        input=args["input"],
        version=args.get("version"),
        bump=args.get("bump"),
        resume_id=args.get("resume_id"),
        execute=True,
        reviewed_sha256=args.get("reviewed_sha256"),
        mode="agent",
        json=True,
    )


def _version_review(args):

    request = _version_args(args)
    with _connection(args, professional=True) as (profile, adapter):
        if profile.platform != "databricks":
            raise ValueError("Version creation is supported for Ontos connections")
        from professional_databricks._ontos_cli import _version_review as review_version

        review = review_version(adapter, request)
        return json_envelope(
            {
                "source_product_id": review["source_product_id"],
                "new_version": review["new_version"],
                "review_sha256": review["review_sha256"],
                "source_sha256": review["source_sha256"],
                "write_enabled": not profile.read_only,
                "warnings": review["warnings"],
            }
        )


def _version_create(args):
    _approved(args)
    if not args.get("reviewed_sha256"):
        raise ValueError("reviewed_sha256 from a prior review is required")

    request = _version_args(args)
    with _connection(args, professional=True) as (profile, adapter):
        if profile.platform != "databricks":
            raise ValueError("Version creation is supported for Ontos connections")
        from professional_databricks._ontos_cli import _create_odps_version

        emitted = []
        code = _create_odps_version(
            adapter, request, emit=lambda value, structured: emitted.append(value)
        )
        if code != 0 or not emitted:
            raise IntegrationError(
                "Version creation did not complete; inspect Ontos before retrying"
            )
        result = emitted[-1]["result"]
        return json_envelope(
            {
                "status": "verified",
                "product_id": result.get("id"),
                "source_product_id": request.id,
            }
        )


def _batch_request(args):
    request = _namespace(args, "create")
    request.mode = "agent"
    request.json = True
    request.execute = True
    request.reviewed_sha256 = args.get("reviewed_sha256")
    return request


def _batch_review(adapter, profile, args):
    from ..integrations._serialization import _fingerprint
    from ..odpc.catalog import iter_catalog_input_files

    _check_platform_options(profile, args)
    root = Path(args["input"]).expanduser()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Input must be a regular source directory")
    if profile.platform == "databricks":
        from professional_databricks._ontos_cli import _directory_review

        return _directory_review(adapter, _batch_request(args))
    if not args.get("domain"):
        raise ValueError("domain is required for OpenMetadata creation")
    files = iter_catalog_input_files(root, recursive=True)
    if not files:
        raise ValueError("No YAML or JSON product files found")
    items = []
    for path in files:
        item = {"file": str(path), "status": "skipped"}
        try:
            _, source = _read_source({"input": str(path)})
            review = adapter.review_create(
                source,
                domain=args["domain"],
                source_path=str(path),
                owners=args.get("owners"),
                tags=args.get("tags"),
            )
            item["product_id"] = review.product_id
            item["source_sha256"] = hashlib.sha256(source.encode("utf-8")).hexdigest()
            item["item_review_sha256"] = review.review_sha256
            if not review.executable:
                item["reason"] = (
                    "Invalid, incompatible or read-only; inspect the product review"
                )
            else:
                candidates = adapter.find_create_candidates(
                    source, domain=args["domain"], source_path=str(path)
                )
                if not candidates.get("complete") or candidates.get("candidates"):
                    item["reason"] = "Possible duplicates or incomplete duplicate check"
                else:
                    item["status"] = "eligible"
        except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
            item["reason"] = (
                str(exc)
                if isinstance(exc, IntegrationError)
                else "Unable to read or review source"
            )
        items.append(item)
    counts = {}
    for item in items:
        if item.get("product_id"):
            counts[item["product_id"]] = counts.get(item["product_id"], 0) + 1
    for item in items:
        if counts.get(item.get("product_id"), 0) > 1:
            item["status"] = "skipped"
            item["reason"] = "Multiple source files have the same product identifier"
    review = {
        "action": "create",
        "connection": profile.name,
        "destination": profile.base_url,
        "domain": args["domain"],
        "owners": args.get("owners"),
        "tags": args.get("tags"),
        "products": items,
    }
    review["review_sha256"] = _fingerprint(review)
    return review


def _batch_summary(review, root):
    def clean(value):
        message = str(value).replace(str(root), "<source>")
        for key, secret in os.environ.items():
            if (
                re.search(r"(?:TOKEN|SECRET|PASSWORD|API_KEY)", key, re.I)
                and len(secret) >= 8
            ):
                message = message.replace(secret, "<redacted>")
        return message

    entries = []
    for item in review["products"]:
        filename = str(item["file"])
        entry = {
            "source_id": "source-"
            + hashlib.sha256(filename.encode("utf-8")).hexdigest(),
            "source_name": Path(filename).name,
            "status": item["status"],
        }
        if item.get("reason"):
            entry["reason"] = clean(item["reason"])
        if item.get("product_id"):
            entry["product_id"] = item["product_id"]
        if isinstance(item.get("result"), dict):
            entry["result"] = {
                key: item["result"].get(key)
                for key in ("status", "product_id", "id")
                if key in item["result"]
            }
            warnings = item["result"].get("warnings")
            if isinstance(warnings, (list, tuple)):
                entry["result"]["warnings"] = [clean(warning) for warning in warnings]
        if item.get("contract_id"):
            entry["contract_id"] = item["contract_id"]
        entries.append(entry)
    return {
        "action": "create",
        "review_sha256": review["review_sha256"],
        "products": entries,
    }


def _review_batch(args):
    with _connection(args, professional=True) as (profile, adapter):
        review = _batch_review(adapter, profile, args)
        result = _batch_summary(review, Path(args["input"]).expanduser().resolve())
        result["platform"] = profile.platform
        result["write_enabled"] = not profile.read_only
        return json_envelope(result)


def _apply_batch(args):
    _approved(args)
    if not args.get("reviewed_sha256"):
        raise ValueError("reviewed_sha256 from a prior review is required")
    with _connection(args, professional=True) as (profile, adapter):
        if profile.read_only:
            raise IntegrationError("The connection is configured read-only")
        _check_platform_options(profile, args)
        if profile.platform == "databricks":
            from professional_databricks._ontos_cli import _create_directory

            output = []
            code = _create_directory(
                adapter,
                _batch_request(args),
                emit=lambda value, structured: output.append(value),
            )
            review = output[-1]
        else:
            review = _batch_review(adapter, profile, args)
            if review["review_sha256"] != args["reviewed_sha256"]:
                raise IntegrationError("Review digest does not match; review again")
            halted = False
            for item in review["products"]:
                if item["status"] != "eligible":
                    continue
                if halted:
                    item.update(
                        status="skipped",
                        reason="Batch stopped after a previous failure",
                    )
                    continue
                try:
                    path, source = _read_source({"input": item["file"]})
                    if (
                        hashlib.sha256(source.encode("utf-8")).hexdigest()
                        != item["source_sha256"]
                    ):
                        raise IntegrationError("Source changed after review")
                    candidates = adapter.find_create_candidates(
                        source, domain=args["domain"], source_path=str(path)
                    )
                    if not candidates.get("complete") or candidates.get("candidates"):
                        raise IntegrationError(
                            "Possible duplicates or incomplete duplicate check before creation"
                        )
                    result = adapter.create_product(
                        source,
                        domain=args["domain"],
                        source_path=str(path),
                        owners=args.get("owners"),
                        tags=args.get("tags"),
                        reviewed_sha256=item["item_review_sha256"],
                    )
                    item["result"] = result.to_dict()
                    item["status"] = (
                        "created" if result.status == "created" else "failed"
                    )
                    if result.status != "created":
                        item["reason"] = (
                            "Product may exist; inspect the returned outcome before retrying"
                        )
                        halted = True
                except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
                    item["status"] = "failed"
                    item["reason"] = (
                        str(exc)
                        if isinstance(exc, IntegrationError)
                        else "Unable to read or execute source; inspect the platform before retrying"
                    )
                    halted = True
            code = (
                0
                if review["products"]
                and all(item["status"] == "created" for item in review["products"])
                else 1
            )
        payload = _batch_summary(review, Path(args["input"]).expanduser().resolve())
        payload["platform"] = profile.platform
        envelope = json_envelope(payload)
        if code:
            envelope["isError"] = True
        return envelope


def _get_contracts(args):
    product_id = _product_id(args)
    with _connection(args) as (profile, adapter):
        if profile.platform == "databricks":
            ids = adapter.get_product_contracts(product_id)
            if not isinstance(ids, list) or any(
                not isinstance(item, str) for item in ids
            ):
                raise IntegrationError(
                    "The platform returned invalid contract identifiers"
                )
            return json_envelope(
                {
                    "platform": profile.platform,
                    "product_id": product_id,
                    "contract_ids": ids,
                }
            )
        contract = adapter.get_contract_for_product(product_id)
        if not isinstance(contract, dict):
            raise IntegrationError("The platform returned invalid contract metadata")
        summary = {
            key: contract[key]
            for key in ("id", "name", "version", "status")
            if key in contract
        }
        return json_envelope(
            {
                "platform": profile.platform,
                "product_id": product_id,
                "contract": summary,
            }
        )


def _review_contract(args):
    product_id = _product_id(args)
    _, source = _read_source(args)
    with _connection(args) as (profile, adapter):
        if profile.platform != "openmetadata":
            raise ValueError(
                "Standalone contract import is supported for OpenMetadata; use with_contract during Ontos product creation"
            )
        return json_envelope(
            adapter.review_contract_import(
                source, product_id=product_id, object_name=args.get("object_name")
            ).to_dict()
        )


def _import_contract(args):
    _approved(args)
    if not args.get("reviewed_sha256"):
        raise ValueError("reviewed_sha256 from a prior review is required")
    product_id = _product_id(args)
    _, source = _read_source(args)
    with _connection(args) as (profile, adapter):
        if profile.platform != "openmetadata":
            raise ValueError(
                "Standalone contract import is supported for OpenMetadata; use with_contract during Ontos product creation"
            )
        if profile.read_only:
            raise IntegrationError("The connection is configured read-only")
        result = adapter.import_contract(
            source,
            product_id=product_id,
            object_name=args.get("object_name"),
            reviewed_sha256=args["reviewed_sha256"],
        )
        payload = result.to_dict()
        envelope = json_envelope(payload)
        if payload.get("status") != "created":
            envelope["isError"] = True
        return envelope


def _export_contract(args):
    _approved(args)
    product_id = _product_id(args)
    from ..integrations.cli import _save_output_set

    target = Path(args["output"]).expanduser()
    with _connection(args) as (profile, adapter):
        if profile.platform != "openmetadata":
            raise ValueError(
                "Preserved contract export is supported for OpenMetadata connections"
            )
        result = adapter.get_preserved_contract_source(product_id)
        _save_output_set([(target, result["yaml"])])
        return json_envelope(
            {
                "status": "exported",
                "product_id": product_id,
                "output_id": target.name,
                "sha256": result.get("sha256"),
                "version": result.get("version"),
            }
        )


def tool_definitions(object_schema):
    string = {"type": "string"}
    common = {
        "config": {"type": "string", "description": "Optional connections YAML path."},
        "connection": {
            "type": "string",
            "description": "Optional connection profile name.",
        },
        "env_file": {
            "type": "string",
            "description": "Optional environment file; defaults to .env when present.",
        },
    }
    product = {
        "product_id": {"type": "string", "description": "Platform product UUID."}
    }
    source = {
        "input": {
            "type": "string",
            "description": "Local ODPS file, or a directory for batch operations; review the sources before approval.",
        }
    }
    domain = {
        "domain": {"type": "string", "description": "OpenMetadata destination domain."},
        "owners": {
            "type": "array",
            "items": string,
            "description": "OpenMetadata owner references.",
        },
        "tags": {
            "type": "array",
            "items": string,
            "description": "OpenMetadata tag FQNs.",
        },
        "with_contract": {
            "type": "boolean",
            "description": "Import and link the referenced ODCS contract when creating in Ontos.",
        },
        "contract_profile": {
            "type": "string",
            "description": "ODPS 4.2 contract profile for Ontos; defaults to default.",
        },
    }
    review = {
        "reviewed_sha256": {
            "type": "string",
            "description": "Digest from the corresponding review tool.",
        },
        "approved": {
            "type": "boolean",
            "description": "Explicit approval for this write.",
        },
    }
    action = {
        "action": {
            "type": "string",
            "enum": ["create", "update", "delete"],
            "description": "Operation to review.",
        }
    }
    apply_action = {
        "action": {
            "type": "string",
            "enum": ["create", "update"],
            "description": "Reviewed operation to execute.",
        }
    }
    version = {
        "version": {
            "type": "string",
            "description": "Explicit Ontos product version; choose this or bump.",
        },
        "bump": {
            "type": "string",
            "enum": ["major", "minor", "patch"],
            "description": "Semver increment; choose this or version.",
        },
        "resume_id": {
            "type": "string",
            "description": "Optional incomplete draft version to resume.",
        },
    }
    definitions = [
        (
            "catalog_list",
            "List visible catalog product references without document bodies.",
            "safe",
            common,
            [],
            _list,
        ),
        (
            "catalog_search",
            "Search catalog product references without document bodies.",
            "safe",
            {
                **common,
                "query": string,
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            ["query"],
            _search,
        ),
        (
            "catalog_get",
            "Retrieve a product metadata summary by UUID.",
            "safe",
            {**common, **product},
            ["product_id"],
            _get,
        ),
        (
            "catalog_compare",
            "Compare an ODPS file with an existing product.",
            "safe",
            {
                **common,
                **product,
                **source,
                "domain": string,
                "language": string,
                "revision": string,
            },
            ["product_id", "input"],
            _compare,
        ),
        (
            "catalog_review",
            "Review a product create, update or permanent deletion without writing.",
            "safe",
            {**common, **product, **source, **domain, **action},
            ["action"],
            _review,
        ),
        (
            "catalog_export",
            "Save an ODPS product or ODPC catalog to new local files after approval.",
            "state-changing",
            {
                **common,
                **product,
                "output": string,
                "format": {"type": "string", "enum": ["odps", "odpc", "odps-draft"]},
                "odps_version": {"type": "string", "enum": ["4.1", "4.2"]},
                "language": string,
                "revision": string,
                "approved": review["approved"],
            },
            ["output", "approved"],
            _export,
        ),
        (
            "catalog_apply",
            "Create or update a product after explicit approval and digest review.",
            "state-changing",
            {**common, **product, **source, **domain, **apply_action, **review},
            ["action", "input", "reviewed_sha256", "approved"],
            lambda args: _apply(args),
        ),
        (
            "catalog_delete",
            "Permanently delete a reviewed product after explicit confirmation.",
            "destructive",
            {**common, **product, **review, "confirm_permanent": {"type": "boolean"}},
            ["product_id", "reviewed_sha256", "approved", "confirm_permanent"],
            lambda args: _apply(args, delete=True),
        ),
        (
            "catalog_review_version",
            "Review creating an Ontos product version from an ODPS draft.",
            "safe",
            {**common, **product, **source, **version},
            ["product_id", "input"],
            _version_review,
        ),
        (
            "catalog_create_version",
            "Create or resume a reviewed Ontos version after explicit approval.",
            "state-changing",
            {**common, **product, **source, **version, **review},
            ["product_id", "input", "reviewed_sha256", "approved"],
            _version_create,
        ),
        (
            "catalog_review_batch",
            "Review product files in a directory and check for duplicates without writing.",
            "safe",
            {**common, **source, **domain},
            ["input"],
            _review_batch,
        ),
        (
            "catalog_apply_batch",
            "Create reviewed products from a directory; stop on uncertain outcomes.",
            "state-changing",
            {**common, **source, **domain, **review},
            ["input", "reviewed_sha256", "approved"],
            _apply_batch,
        ),
        (
            "catalog_get_contracts",
            "Retrieve linked contract identifiers or metadata without source bodies.",
            "safe",
            {**common, **product},
            ["product_id"],
            _get_contracts,
        ),
        (
            "catalog_review_contract",
            "Review a standalone ODCS contract import into OpenMetadata.",
            "safe",
            {
                **common,
                **product,
                **source,
                "object_name": {
                    "type": "string",
                    "description": "Optional ODCS schema object selection.",
                },
            },
            ["product_id", "input"],
            _review_contract,
        ),
        (
            "catalog_import_contract",
            "Import a reviewed ODCS contract to an OpenMetadata product after approval.",
            "state-changing",
            {
                **common,
                **product,
                **source,
                **review,
                "object_name": {
                    "type": "string",
                    "description": "Optional ODCS schema object selection.",
                },
            },
            ["product_id", "input", "reviewed_sha256", "approved"],
            _import_contract,
        ),
        (
            "catalog_export_contract",
            "Save an OpenMetadata product's preserved ODCS source to a new local file.",
            "state-changing",
            {
                **common,
                **product,
                "output": {
                    "type": "string",
                    "description": "New local contract file path.",
                },
                "approved": review["approved"],
            },
            ["product_id", "output", "approved"],
            _export_contract,
        ),
    ]
    return [
        {
            "name": name,
            "description": description,
            "class": classification,
            "inputSchema": object_schema(properties, required),
            "handler": _guard(handler),
        }
        for name, description, classification, properties, required, handler in definitions
    ]
