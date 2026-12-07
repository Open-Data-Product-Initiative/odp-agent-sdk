"""Command-line access to the Ontos product lifecycle."""

import argparse
import hashlib
import json
import re
import sys
import time
from copy import copy, deepcopy
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import yaml

from open_data_products.cli_core import print_error_payload
from open_data_products.odpc.catalog import iter_catalog_input_files
from open_data_products.integrations._guided_cli import _emit, _select
from ._ontos_mapping import (
    SOURCE_DOCUMENT_PROPERTIES,
    SOURCE_PROPERTIES,
    _check_json_keys,
    map_odps_to_ontos,
    restore_odps,
)
from open_data_products.integrations.adapter import open_integration
from open_data_products.integrations.config import IntegrationError, _UniqueLoader
from open_data_products.integrations._source import _load_unambiguous_yaml, _resolve_product_contract


def add_ontos_parser(subparsers):
    """Register the Databricks Ontos product commands."""
    root = subparsers.add_parser(
        "databricks",
        help="Work with Databricks services",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example: open-data-products databricks ontos products list\n\nNext: open-data-products databricks ontos products --help",
    )
    services = root.add_subparsers(dest="databricks_service", required=True)
    from ._databricks_cli import add_workspace_parsers

    add_workspace_parsers(services)
    ontos = services.add_parser("ontos", help="Work with Ontos")
    objects = ontos.add_subparsers(dest="ontos_object", required=True)
    products = objects.add_parser(
        "products",
        help="Manage Ontos products",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='Examples:\n  open-data-products databricks ontos products search "customer"\n  open-data-products databricks ontos products create ./products\n\nNext: open-data-products databricks ontos products COMMAND --help',
    )
    actions = products.add_subparsers(dest="ontos_action", required=True)
    for action in (
        "list",
        "search",
        "compare",
        "export",
        "get",
        "create",
        "update",
        "delete",
        "new-version",
    ):
        help_text = {
            "list": "List products as an ODPC catalog or native records",
            "search": "Search products and return an ODPC catalog",
            "compare": "Compare an ODPS source with an Ontos product",
            "export": "Export visible products as an ODPC catalog",
            "get": "Retrieve a product or prepare an ODPS draft",
            "create": "Review and create products in Ontos",
            "update": "Review and update a product by UUID",
            "delete": "Review and permanently delete a product by UUID",
            "new-version": "Compatibility alias for version create",
        }.get(action)
        descriptions = {
            "list": "List visible products as an ODPC catalog by default.\nNative JSON is available with --format native --json.",
            "search": "Search the Ontos shared index and return an ODPC catalog. Candidate limits,\nindex lag, permissions and unavailable hits can affect results.",
            "compare": "Compare a proposed ODPS 4.1 or 4.2 file with a product without writing.\nMissing or invalid source snapshots are unverified.",
            "export": "Save visible Ontos product references as a new ODPC catalog.\nOntos may collapse product versions.",
            "get": "Retrieve native metadata, a preserved ODPS source, or an incomplete ODPS draft.\nSaving output also saves a retrieval baseline.",
            "create": "Create from an ODPS 4.1 or 4.2 file or folder. Human mode reviews;\nagent mode executes without prompts and emits JSON.",
            "update": "Review an ODPS or native product edit. Preserved products require the\nretrieval baseline; native input permits name and description changes.",
            "delete": "Review permanent product deletion. Agent mode requires --confirm-permanent;\nreviewed scripted execution also requires --execute and a digest.",
            "new-version": "Compatibility alias for products version create.",
        }
        examples = {
            "list": "Example: open-data-products databricks ontos products list --format native --json",
            "search": 'Example: open-data-products databricks ontos products search "customer" --limit 20',
            "compare": "Example: open-data-products databricks ontos products compare --id PRODUCT_UUID --source product.yaml",
            "export": "Example: open-data-products databricks ontos products export --output catalog.yaml",
            "get": "Example: open-data-products databricks ontos products get --id PRODUCT_UUID --format odps --output product.yaml",
            "create": "Example: open-data-products databricks ontos products create ./products",
            "update": "Example: open-data-products databricks ontos products update --id PRODUCT_UUID --input product.yaml",
            "delete": "Example: open-data-products databricks ontos products delete --id PRODUCT_UUID",
        }
        parser = actions.add_parser(
            action,
            help=help_text,
            description=descriptions[action],
            epilog=examples.get(action),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        if action == "new-version":
            _add_version_arguments(parser)
            continue
        parser.add_argument("--config", help="Override connection configuration")
        parser.add_argument("--connection", help="Override connection profile")
        parser.add_argument("--json", action="store_true", help="Emit structured JSON")
        _add_mode_argument(parser)
        if action == "list":
            parser.add_argument(
                "--format",
                choices=("odpc", "native"),
                default="odpc",
                help="Listing format (default: odpc)",
            )
        if action == "search":
            parser.add_argument("query", help="Product search query")
            parser.add_argument(
                "--offset",
                type=int,
                default=0,
                help="Search result offset (default: 0)",
            )
            parser.add_argument(
                "--limit",
                type=int,
                default=20,
                help="Maximum search results (default: 20)",
            )
        if action == "export":
            parser.add_argument(
                "--output",
                required=True,
                help="New ODPC .yaml, .yml or .json file (never overwritten)",
            )
        if action in ("get", "update", "delete", "compare"):
            parser.add_argument("--id", required=True, help="Ontos product UUID")
        if action == "compare":
            parser.add_argument(
                "--source", required=True, help="Local ODPS file to compare"
            )
        if action == "get":
            parser.add_argument(
                "--format",
                choices=("native", "odps", "odps-draft"),
                default="native",
                help="native record, preserved ODPS, or incomplete ODPS draft (default: native)",
            )
            parser.add_argument("--output", help="Save product to a new file")
            parser.add_argument(
                "--odps-version",
                choices=("4.1", "4.2"),
                default="4.1",
                help="ODPS version for an Ontos-native draft",
            )
        if action == "create":
            parser.add_argument(
                "input", help="ODPS 4.1 or 4.2 YAML/JSON file or folder"
            )
            parser.add_argument(
                "--with-contract",
                action="store_true",
                help="Import and link the referenced draft ODCS 3.1.0 contract",
            )
            parser.add_argument(
                "--contract-profile",
                default="default",
                help="ODPS 4.2 contract profile (default: default)",
            )
        if action == "update":
            inputs = parser.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--input", help="ODPS 4.1 or 4.2 YAML or JSON")
            inputs.add_argument(
                "--native-input", help="Edited native Ontos JSON from get --output"
            )
        if action in ("create", "update", "delete"):
            parser.add_argument(
                "--execute",
                action="store_true",
                help="Execute a previously reviewed operation",
            )
            parser.add_argument(
                "--reviewed-sha256", help="Digest from a previous review"
            )
        if action == "delete":
            parser.add_argument(
                "--confirm-permanent",
                action="store_true",
                help="Confirm permanent deletion for scripted execution",
            )
    version = actions.add_parser("version", help="Manage product versions")
    version_actions = version.add_subparsers(dest="ontos_version_action", required=True)
    create_version = version_actions.add_parser(
        "create",
        help="Create a new product version",
        description="Create a new Ontos version from a completed ODPS draft and its retrieval baseline.\nMajor, minor and patch bumps require an existing MAJOR.MINOR.PATCH version.",
        epilog="Example: open-data-products databricks ontos products version create --id PRODUCT_UUID --input product.yaml --bump minor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_version_arguments(create_version)


def _add_version_arguments(parser):
    parser.add_argument("--config", help="Override connection configuration")
    parser.add_argument("--connection", help="Override connection profile")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON")
    _add_mode_argument(parser)
    parser.add_argument("--id", required=True, help="Source Ontos product UUID")
    parser.add_argument(
        "--input", required=True, help="Completed ODPS draft and its retrieval baseline"
    )
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--version", help="Explicit new Ontos product version")
    choice.add_argument(
        "--bump",
        choices=("major", "minor", "patch"),
        help="Increment the source semantic version",
    )
    parser.add_argument("--resume-id", help="Resume an incomplete draft version")
    parser.add_argument(
        "--execute", action="store_true", help="Execute a previously reviewed operation"
    )
    parser.add_argument("--reviewed-sha256", help="Digest from a previous review")


def _add_mode_argument(parser):
    parser.add_argument(
        "--mode",
        choices=("human", "agent"),
        default="human",
        help="human: review interactively (default); agent: run without prompts and emit JSON",
    )


def _source(path):
    source = Path(path)
    if (
        source.is_symlink()
        or not source.is_file()
        or source.stat().st_size > 5 * 1024 * 1024
    ):
        raise IntegrationError("Input must be a regular file no larger than 5 MiB")
    try:
        data = source.read_bytes()
        doc = yaml.load(data, Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError):
        raise IntegrationError("Cannot read ODPS input") from None
    if not isinstance(doc, dict):
        raise IntegrationError("ODPS input must be a mapping")
    return data, map_odps_to_ontos(doc)


def _source_id(product):
    props = product.get("customProperties") or product.get("custom_properties") or []
    return next(
        (
            p.get("value")
            for p in props
            if isinstance(p, dict) and p.get("property") == "odpSourceProductId"
        ),
        None,
    )


def _fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _check_baseline(source, current, destination):
    baseline_path = Path(str(source) + ".baseline.json")
    try:
        if baseline_path.is_symlink() or baseline_path.stat().st_size > 16384:
            raise ValueError("Invalid baseline")
        baseline = json.loads(baseline_path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        raise IntegrationError(
            "Retrieval baseline is missing or invalid; retrieve the product again"
        ) from None
    if (
        not isinstance(baseline, dict)
        or baseline.get("product_id") != current.get("id")
        or baseline.get("destination") != destination
        or baseline.get("sha256") != _fingerprint(current)
    ):
        raise IntegrationError(
            "Ontos product changed since retrieval; retrieve it again before editing"
        )


def _native_odps_draft(product, version):
    """Build an incomplete ODPS document from explicit native information."""
    props = product.get("customProperties") or product.get("custom_properties") or []
    if any(
        isinstance(p, dict) and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
        for p in props
    ):
        raise IntegrationError(
            "Product already has an ODPS source; retrieve it with --format odps"
        )
    ident, name = product.get("id"), product.get("name")
    if not isinstance(ident, str) or not isinstance(name, str) or not name.strip():
        raise IntegrationError("Ontos product must have an ID and name")
    details = {"productID": ident, "name": name}
    if product.get("status") == "draft":
        details["status"] = "draft"
    description = product.get("description")
    if isinstance(description, dict) and isinstance(description.get("purpose"), str):
        details["description"] = description["purpose"]
    if isinstance(product.get("version"), str) and product["version"]:
        details["productVersion"] = product["version"]
    return {
        "schema": "https://opendataproducts.org/v" + version + "/schema/odps.json",
        "version": version,
        "product": {"details": {"en": details}},
    }


def _target_version(current_version, explicit, bump):
    if explicit is not None:
        if not explicit.strip() or len(explicit) > 128:
            raise IntegrationError("A nonempty product version is required")
        return explicit
    match = re.fullmatch(
        r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)",
        current_version if isinstance(current_version, str) else "",
    )
    if not match:
        raise IntegrationError(
            "The source version must be MAJOR.MINOR.PATCH to use --bump; supply --version instead"
        )
    major, minor, patch = (int(part) for part in match.groups())
    if bump == "major":
        major, minor, patch = major + 1, 0, 0
    elif bump == "minor":
        minor, patch = minor + 1, 0
    elif bump == "patch":
        patch += 1
    else:
        raise IntegrationError("A version or bump is required")
    return "{}.{}.{}".format(major, minor, patch)


def _version_review(adapter, args):
    current = adapter.get_product(args.id)
    _native_odps_draft(current, "4.1")
    _check_baseline(Path(args.input), current, adapter.profile.base_url)
    raw, mapped = _source(args.input)
    if mapped.payload["id"] != current.get("id"):
        raise IntegrationError("ODPS product ID must match the native Ontos source ID")
    target_version = _target_version(current.get("version"), args.version, args.bump)
    source_doc = restore_odps(mapped.payload)
    product_version = source_doc["product"]["details"]["en"].get("productVersion")
    if product_version is not None and product_version not in (
        current.get("version"),
        target_version,
    ):
        raise IntegrationError(
            "ODPS productVersion must match the source or requested Ontos version"
        )
    source_doc["product"]["details"]["en"]["productVersion"] = target_version
    mapped = map_odps_to_ontos(source_doc)
    props = current.get("customProperties") or current.get("custom_properties") or []
    reserved = (
        set(SOURCE_PROPERTIES.values())
        | set(SOURCE_DOCUMENT_PROPERTIES.values())
        | {"odpSourceProductId"}
    )
    if any(isinstance(p, dict) and p.get("property") in reserved for p in props):
        raise IntegrationError(
            "Native product has reserved ODPS metadata; resolve it before conversion"
        )
    versions = adapter.list_product_versions(args.id)
    if any(
        isinstance(v, dict)
        and v.get("version") == target_version
        and v.get("id") != args.resume_id
        for v in versions
    ):
        raise IntegrationError(
            "A visible Ontos product version already uses that version"
        )
    incomplete = None
    if args.resume_id:
        incomplete = adapter.get_product(args.resume_id)
        parent = incomplete.get("parentProductId") or incomplete.get(
            "parent_product_id"
        )
        if (
            args.resume_id == args.id
            or parent != args.id
            or incomplete.get("version") != target_version
            or incomplete.get("status") != "draft"
        ):
            raise IntegrationError(
                "Resume target must be the requested draft version of the source product"
            )
        incomplete_props = (
            incomplete.get("customProperties")
            or incomplete.get("custom_properties")
            or []
        )
        if any(
            isinstance(p, dict) and p.get("property") in reserved
            for p in incomplete_props
        ):
            raise IntegrationError("Resume target already has reserved ODPS metadata")
    review = {
        "action": "version",
        "connection": adapter.profile.name,
        "destination": adapter.profile.base_url,
        "source_product_id": args.id,
        "new_version": target_version,
        "bump": args.bump,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "current": current,
        "versions": versions,
        "resume_target": incomplete,
        "proposed_odps": mapped.payload,
        "warnings": [
            "Visibility, lifecycle and product type in ODPS are source metadata, not Ontos controls.",
            "The ODPS productVersion is set to the selected version in the reviewed output.",
            "Native creation and conflict checks are not atomic; inspect any uncertain result before retrying.",
        ],
    }
    review["review_sha256"] = _fingerprint(review)
    return review


def _copied_fields(product):
    keys = {
        "tenant": ("tenant",),
        "owner_team_id": ("owner_team_id", "ownerTeamId"),
        "project_id": ("project_id", "projectId"),
        "domain_ids": ("domain_ids", "domainIds"),
        "primary_domain_id": ("primary_domain_id", "primaryDomainId"),
        "product_type_id": ("product_type_id", "productTypeId"),
        "product_type": ("product_type", "productType"),
        "description": ("description",),
        "tags": ("tags",),
        "input_ports": ("input_ports", "inputPorts"),
        "output_ports": ("output_ports", "outputPorts"),
        "management_ports": ("management_ports", "managementPorts"),
        "support_channels": ("support_channels", "support"),
        "team": ("team",),
        "consumer_principals": ("consumer_principals", "consumerPrincipals"),
        "custom_properties": ("custom_properties", "customProperties"),
        "authoritative_definitions": (
            "authoritative_definitions",
            "authoritativeDefinitions",
        ),
    }

    def normalize(value, drop_id=False):
        if isinstance(value, dict):
            return {
                k: normalize(v)
                for k, v in value.items()
                if k not in ("created_at", "updated_at") and not (drop_id and k == "id")
            }
        if isinstance(value, list):
            return [normalize(v, drop_id=drop_id) for v in value]
        return value

    result = {}
    for key, aliases in keys.items():
        value = next((product[name] for name in aliases if name in product), None)
        if value not in (None, [], {}):
            result[key] = normalize(
                value,
                drop_id=key
                in {
                    "input_ports",
                    "output_ports",
                    "management_ports",
                    "support_channels",
                    "custom_properties",
                    "authoritative_definitions",
                },
            )
    return result


def _get_created_version(adapter, ident):
    for attempt in range(4):
        try:
            return adapter.get_product(ident)
        except IntegrationError as exc:
            if str(exc) != "Ontos returned HTTP 404" or attempt == 3:
                raise
            time.sleep(1)


def _version_payload(current, proposed, version):
    payload = deepcopy(current)
    payload["id"] = str(uuid4())
    payload["parent_product_id"] = current["id"]
    payload["version_family_id"] = (
        current.get("version_family_id")
        or current.get("versionFamilyId")
        or current["id"]
    )
    for key in (
        "parentProductId",
        "versionFamilyId",
        "created_at",
        "updated_at",
        "versionCount",
        "publication_scope",
        "publicationScope",
        "published_at",
        "published_by",
        "certified_at",
        "certified_by",
        "certification_level",
        "inherited_certification_level",
        "certification_expires_at",
        "certification_notes",
    ):
        payload.pop(key, None)
    payload["version"] = version
    payload["status"] = "draft"
    payload["name"] = proposed["name"]
    existing = (
        payload.get("customProperties") or payload.pop("custom_properties", []) or []
    )
    payload["customProperties"] = existing + proposed["customProperties"]
    description = dict(payload.get("description") or {})
    if "description" in proposed:
        description.update(proposed["description"])
    else:
        description.pop("purpose", None)
    payload["description"] = description
    return payload


def _create_odps_version(adapter, args, *, emit=None):
    emit = emit or _emit
    review = _version_review(adapter, args)
    if adapter.profile.read_only:
        raise IntegrationError("The connection is configured read-only")
    if args.execute:
        if args.reviewed_sha256 != review["review_sha256"]:
            raise IntegrationError("Review digest does not match; review again")
    elif args.mode == "agent":
        pass
    elif not args.json and sys.stdin.isatty() and sys.stdout.isatty():
        emit(review, False)
        try:
            confirmed = input("Create this new Ontos version? [y/N]: ").strip().lower()
        except EOFError:
            confirmed = ""
        if confirmed not in ("y", "yes"):
            return 1
    else:
        emit(review, args.json)
        return 1
    if _version_review(adapter, args)["review_sha256"] != review["review_sha256"]:
        raise IntegrationError("Source or target changed; review again")
    target_version = review["new_version"]
    if not args.resume_id:
        payload = _version_payload(
            review["current"], review["proposed_odps"], target_version
        )
        candidate_id = payload["id"]
        try:
            result = adapter.create_product(payload)
        except (IntegrationError, OSError, ValueError, TypeError) as exc:
            raise IntegrationError(
                "Version creation may have succeeded; inspect candidate "
                + candidate_id
                + " and the product family before retrying: "
                + str(exc)
            ) from None
        version_id = result.get("id")
        try:
            if not version_id or version_id == args.id:
                raise IntegrationError("Ontos did not return a distinct version ID")
            clone = _get_created_version(adapter, version_id)
            parent = clone.get("parentProductId") or clone.get("parent_product_id")
            family = clone.get("versionFamilyId") or clone.get("version_family_id")
            if (
                parent != args.id
                or family != payload["version_family_id"]
                or clone.get("version") != target_version
                or clone.get("status") != "draft"
            ):
                raise IntegrationError(
                    "Ontos did not confirm the requested version lineage"
                )
            if restore_odps(clone) != restore_odps(payload):
                raise IntegrationError("ODPS source was not preserved")
            expected_fields = _copied_fields(payload)
            actual_fields = _copied_fields(clone)
            if any(actual_fields.get(k) != v for k, v in expected_fields.items()):
                raise IntegrationError(
                    "The new version did not preserve all checked native fields"
                )
            if not any(
                isinstance(v, dict) and v.get("id") == version_id
                for v in adapter.list_product_versions(args.id)
            ):
                raise IntegrationError(
                    "Ontos did not list the product in the version family"
                )
        except (IntegrationError, OSError, ValueError, TypeError) as exc:
            raise IntegrationError(
                "New version "
                + str(version_id)
                + " was created but verification failed; inspect it before retrying: "
                + str(exc)
            ) from None
        emit({"review": review, "result": result} if args.json else result, args.json)
        return 0
    version = (
        review["resume_target"]
        if args.resume_id
        else adapter.create_product_version(args.id, target_version)
    )
    version_id = version.get("id")
    stage = "reading the version"
    try:
        if not version_id or version_id == args.id:
            raise IntegrationError("Ontos did not return a distinct version ID")
        clone = _get_created_version(adapter, version_id)
        parent = clone.get("parentProductId") or clone.get("parent_product_id")
        if parent != args.id or clone.get("version") != target_version:
            raise IntegrationError(
                "Ontos did not confirm the requested parent and version"
            )
        if clone.get("status") != "draft":
            raise IntegrationError("Ontos version must be a draft")
        before, after = _copied_fields(review["current"]), _copied_fields(clone)
        if any(after.get(k) != v for k, v in before.items()):
            raise IntegrationError(
                "Ontos did not preserve all checked native fields in the new version"
            )
        proposed = review["proposed_odps"]
        clone["name"] = proposed["name"]
        existing = clone.get("customProperties") or clone.get("custom_properties") or []
        clone.pop("custom_properties", None)
        clone["customProperties"] = existing + proposed["customProperties"]
        description = dict(clone.get("description") or {})
        if "description" in proposed:
            description.update(proposed["description"])
        else:
            description.pop("purpose", None)
        clone["description"] = description
        stage = "updating the version"
        result = adapter.update_product(version_id, clone)
        stage = "verifying the version"
        _verify_write(adapter, clone, result)
        expected_fields = _copied_fields(clone)
        actual_fields = _copied_fields(adapter.get_product(version_id))
        if any(actual_fields.get(k) != v for k, v in expected_fields.items()):
            raise IntegrationError(
                "The updated version did not preserve all checked native fields"
            )
    except (IntegrationError, OSError, ValueError, TypeError) as exc:
        raise IntegrationError(
            "New version "
            + str(version_id)
            + " may exist without the completed ODPS snapshot; inspect it before retrying. Failed while "
            + stage
            + ": "
            + str(exc)
        ) from None
    emit({"review": review, "result": result} if args.json else result, args.json)
    return 0


def _native_source(path, current, destination):
    source = Path(path)
    if (
        source.is_symlink()
        or not source.is_file()
        or source.stat().st_size > 5 * 1024 * 1024
    ):
        raise IntegrationError("Input must be a regular file no larger than 5 MiB")
    try:
        raw = source.read_bytes()
        edited = json.loads(raw)
    except (OSError, UnicodeError, ValueError):
        raise IntegrationError("Cannot read native Ontos JSON") from None
    if not isinstance(edited, dict) or edited.get("id") != current.get("id"):
        raise IntegrationError("Native input does not match the target product")
    _check_baseline(source, current, destination)
    allowed = {"name", "description"}
    if {k: v for k, v in edited.items() if k not in allowed} != {
        k: v for k, v in current.items() if k not in allowed
    }:
        raise IntegrationError(
            "Native input is stale or changes fields other than name and description"
        )
    if not isinstance(edited.get("name"), str) or not edited["name"].strip():
        raise IntegrationError("Product name is required")
    if edited.get("description") is not None and not isinstance(
        edited["description"], dict
    ):
        raise IntegrationError("Ontos description must be an object")
    return raw, edited


def _contract_review(raw, args, payload):
    doc = _load_unambiguous_yaml(raw.decode("utf-8"))
    contract = doc["product"].get("contract")
    version = str(doc.get("version")).lstrip("vV")
    if version == "4.2":
        if not isinstance(contract, dict) or args.contract_profile not in contract:
            raise IntegrationError("Requested ODPS 4.2 contract profile is missing")
        contract = contract[args.contract_profile]
    elif args.contract_profile != "default":
        raise IntegrationError("Contract profiles are only supported for ODPS 4.2")
    text = _resolve_product_contract({"product": {"contract": contract}}, args.input)
    if text is None:
        raise IntegrationError("No referenced ODCS contract was found")
    contract_doc = _load_unambiguous_yaml(text)
    if not isinstance(contract_doc, dict) or any(
        not isinstance(contract_doc.get(k), str) or not contract_doc[k].strip()
        for k in ("id", "name", "version")
    ):
        raise IntegrationError("ODCS contract must have an ID, name and version")
    if contract_doc.get("status") != "draft":
        raise IntegrationError(
            "Only draft ODCS contracts can be imported with a product"
        )
    if contract.get("id") is not None and contract["id"] != contract_doc["id"]:
        raise IntegrationError("Referenced ODCS contract ID does not match ODPS")
    declared_version = contract.get("contractVersion")
    if declared_version and str(declared_version).lstrip("vV") != "3.1.0":
        raise IntegrationError("ODPS contract version does not match ODCS 3.1.0")
    try:
        _check_json_keys(contract_doc)
        contract_json = json.dumps(
            contract_doc,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, RecursionError, UnicodeError):
        raise IntegrationError("ODCS contract cannot be preserved as JSON") from None
    if len(contract_json.encode("utf-8")) > 1024 * 1024:
        raise IntegrationError("ODCS contract exceeds the 1 MiB preservation limit")
    payload["customProperties"].append(
        {
            "property": "odpSourceOdcs31",
            "value": contract_json,
            "description": "Original ODCS contract source; native Ontos import may transform fields.",
        }
    )
    reference = contract.get("$ref") or contract.get("contractURL")
    local_source = None
    if isinstance(reference, str):
        parts = urlsplit(reference)
        if not parts.scheme and not parts.query and not parts.fragment:
            local_source = str(
                (Path(args.input).resolve().parent / reference).resolve()
            )
    return {
        "profile": args.contract_profile if version == "4.2" else None,
        "local_source": local_source,
        "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "document": contract_doc,
        "deliverable": {
            "name": "ODCS contract association (metadata only)",
            "version": contract_doc["version"],
        },
    }


def _review(adapter, args):
    action = args.ontos_action
    current = adapter.get_product(args.id) if action in ("update", "delete") else None
    source_hash = None
    mapped = None
    payload = None
    contract_review = None
    if action == "update" and args.native_input:
        raw, payload = _native_source(
            args.native_input, current, adapter.profile.base_url
        )
        source_hash = hashlib.sha256(raw).hexdigest()
        props = (
            payload.get("customProperties") or payload.get("custom_properties") or []
        )
        if any(
            isinstance(p, dict)
            and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
            for p in props
        ):
            restored = restore_odps(payload)
            source_property = next(
                p
                for p in map_odps_to_ontos(restored).payload["customProperties"]
                if p["property"] in SOURCE_DOCUMENT_PROPERTIES.values()
            )
            payload["customProperties"] = [
                (
                    source_property
                    if isinstance(p, dict)
                    and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
                    else p
                )
                for p in props
            ]
            payload.pop("custom_properties", None)
    elif action in ("create", "update"):
        raw, mapped = _source(args.input)
        source_hash = hashlib.sha256(raw).hexdigest()
        payload = mapped.payload
        if action == "create":
            if any(
                _source_id(p) == payload["id"]
                for p in adapter.list_products()
                if isinstance(p, dict)
            ):
                raise IntegrationError(
                    "A visible Ontos product already has this source product ID"
                )
            if args.with_contract:
                contract_review = _contract_review(raw, args, payload)
        else:
            if _source_id(current) != payload["id"]:
                raise IntegrationError(
                    "Source product ID does not match the Ontos product"
                )
            baseline_path = Path(str(args.input) + ".baseline.json")
            current_props = (
                current.get("customProperties")
                or current.get("custom_properties")
                or []
            )
            has_snapshot = any(
                isinstance(p, dict)
                and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
                for p in current_props
            )
            if has_snapshot or baseline_path.exists() or baseline_path.is_symlink():
                _check_baseline(Path(args.input), current, adapter.profile.base_url)
            if has_snapshot:
                current_document = restore_odps(current)
                proposed_document = restore_odps(mapped.payload)
                current_version = current_document["version"]
                proposed_version = proposed_document["version"]
                if str(current_version).lstrip("vV") != str(proposed_version).lstrip(
                    "vV"
                ):
                    raise IntegrationError(
                        "Changing the preserved ODPS version is not supported"
                    )
                if any(
                    isinstance(p, dict) and p.get("property") == "odpSourceOdcs31"
                    for p in current_props
                ) and current_document["product"].get("contract") != proposed_document[
                    "product"
                ].get(
                    "contract"
                ):
                    raise IntegrationError(
                        "The linked contract reference cannot be changed by a product update"
                    )
            payload = dict(current)
            payload["name"] = mapped.payload["name"]
            reserved = set(SOURCE_PROPERTIES.values()) | set(
                SOURCE_DOCUMENT_PROPERTIES.values()
            )
            existing = (
                payload.get("customProperties")
                or payload.get("custom_properties")
                or []
            )
            payload.pop("custom_properties", None)
            payload["customProperties"] = [
                p
                for p in existing
                if not isinstance(p, dict) or p.get("property") not in reserved
            ]
            payload["customProperties"].extend(
                p
                for p in mapped.payload["customProperties"]
                if p.get("property") in reserved
            )
            if "description" in mapped.payload:
                description = dict(payload.get("description") or {})
                description.update(mapped.payload["description"])
                payload["description"] = description
            elif isinstance(payload.get("description"), dict):
                description = dict(payload["description"])
                description.pop("purpose", None)
                payload["description"] = description
    review = {
        "action": action,
        "connection": adapter.profile.name,
        "destination": adapter.profile.base_url,
        "target_id": getattr(args, "id", None),
        "source_sha256": source_hash,
        "current": current,
        "proposed": payload,
        "unmapped": mapped.unmapped if mapped else [],
        "preserved": mapped.preserved if mapped else [],
        "warnings": (mapped.warnings if mapped else [])
        + [
            "Ontos may change after the pre-write check; atomic conflict protection has not been established."
        ],
    }
    if contract_review is not None:
        review["contract"] = contract_review
        review["warnings"].extend(
            [
                "Ontos will import a draft contract and create a metadata-only deliverable linking it to the product; no delivery endpoint is provisioned.",
                "ODCS source is preserved on the product; native contract import can transform or omit fields.",
                "Contract and product writes are separate; a failed product write can leave a contract behind.",
            ]
        )
    if (
        action == "update"
        and args.input
        and not Path(str(args.input) + ".baseline.json").exists()
    ):
        review["warnings"].append(
            "This input has no retrieval baseline; changes made in Ontos before review cannot be detected."
        )
    digest = hashlib.sha256(
        json.dumps(review, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()
    review["review_sha256"] = digest
    return review


def _verify_write(adapter, proposed, result):
    written_id = result.get("id")
    try:
        expected = restore_odps(proposed)
        verified = adapter.get_product(written_id)
        if restore_odps(verified) != expected:
            raise IntegrationError("Mismatch")
    except Exception:
        raise IntegrationError(
            "Ontos write may have succeeded but ODPS preservation could not be verified; inspect product ID "
            + str(written_id)
            + " before retrying"
        ) from None


def _execute_create(adapter, review):
    contract = review.get("contract")
    proposed = deepcopy(review["proposed"])
    contract_id = None
    if contract:
        contract_id = adapter.import_odcs(contract["document"])
        port = dict(contract["deliverable"], contract_id=contract_id)
        proposed["output_ports"] = [port]
    try:
        result = adapter.create_product(proposed)
        if contract_id:
            _verify_write(adapter, proposed, result)
            ids = adapter.get_product_contracts(result["id"])
            if contract_id not in ids:
                raise IntegrationError(
                    "Ontos did not confirm the product-contract link"
                )
            native = adapter.get_product(result["id"])
            props = (
                native.get("customProperties") or native.get("custom_properties") or []
            )
            snapshots = [
                p.get("value")
                for p in props
                if isinstance(p, dict) and p.get("property") == "odpSourceOdcs31"
            ]
            if len(snapshots) != 1 or json.loads(snapshots[0]) != contract["document"]:
                raise IntegrationError("ODCS source preservation could not be verified")
        return result, contract_id
    except (IntegrationError, OSError, ValueError, TypeError) as exc:
        if contract_id:
            product_id = (
                result.get("id")
                if "result" in locals() and isinstance(result, dict)
                else "unknown"
            )
            raise IntegrationError(
                "Contract "
                + contract_id
                + " was imported; product "
                + str(product_id)
                + " may exist. Inspect both before retrying: "
                + str(exc)
            ) from None
        raise


def _directory_review(adapter, args):
    root = Path(args.input)
    if root.is_symlink():
        raise IntegrationError("Source folder must not be a symbolic link")
    files = iter_catalog_input_files(root, recursive=True)
    if not files:
        raise IntegrationError("No YAML or JSON product files found")
    entries = []
    for path in files:
        item = {"file": str(path), "status": "eligible"}
        one = copy(args)
        one.input = str(path)
        try:
            item["review"] = _review(adapter, one)
        except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
            item["status"] = "skipped"
            item["reason"] = str(exc)
        entries.append(item)
    referenced = {
        item["review"]["contract"].get("local_source")
        for item in entries
        if "review" in item and "contract" in item["review"]
    }
    for item in entries:
        if (
            item["status"] == "skipped"
            and str(Path(item["file"]).resolve()) in referenced
        ):
            item["status"] = "contract_source"
            item["reason"] = "Referenced ODCS contract; not a separate product"
    counts = {}
    for item in entries:
        if "review" in item:
            ident = item["review"]["proposed"]["id"]
            counts[ident] = counts.get(ident, 0) + 1
    for item in entries:
        if "review" in item and counts[item["review"]["proposed"]["id"]] > 1:
            item["status"] = "skipped"
            item["reason"] = "Multiple source files have the same product identifier"
    review = {
        "action": "create",
        "connection": adapter.profile.name,
        "destination": adapter.profile.base_url,
        "products": entries,
    }
    review["review_sha256"] = _fingerprint(review)
    return review


def _create_directory(adapter, args, *, emit=None):
    emit = emit or _emit
    review = _directory_review(adapter, args)
    if adapter.profile.read_only:
        raise IntegrationError("The connection is configured read-only")
    eligible = [item for item in review["products"] if item["status"] == "eligible"]
    if args.execute:
        if args.reviewed_sha256 != review["review_sha256"]:
            raise IntegrationError("Review digest does not match; review again")
    elif args.mode == "agent":
        pass
    elif not args.json and sys.stdin.isatty() and sys.stdout.isatty():
        emit(review, False)
        if not eligible:
            return 1
        try:
            confirmed = (
                input("Create " + str(len(eligible)) + " eligible product(s)? [y/N] ")
                .strip()
                .lower()
            )
        except EOFError:
            confirmed = ""
        if confirmed not in ("y", "yes"):
            return 1
    else:
        emit(review, args.json)
        return 1
    if _directory_review(adapter, args)["review_sha256"] != review["review_sha256"]:
        raise IntegrationError("Sources or destination changed; review again")
    halted = False
    for item in eligible:
        if halted:
            item["status"] = "skipped"
            item["reason"] = "Batch stopped after a previous failure"
            continue
        one = copy(args)
        one.input = item["file"]
        try:
            if (
                _review(adapter, one)["review_sha256"]
                != item["review"]["review_sha256"]
            ):
                raise IntegrationError("Source or destination changed; review again")
            result, contract_id = _execute_create(adapter, item["review"])
            item["result"] = result
            _verify_write(adapter, item["review"]["proposed"], result)
            if contract_id:
                item["contract_id"] = contract_id
            item["status"] = "created"
        except (IntegrationError, OSError, UnicodeError, ValueError) as exc:
            item["status"] = "failed"
            item["reason"] = str(exc)
            halted = True
    emit(review, args.json)
    return (
        0
        if eligible
        and all(
            item["status"] in ("created", "contract_source")
            for item in review["products"]
        )
        else 1
    )


def handle_ontos(args):
    """Review or perform an Ontos product operation."""
    if args.mode == "agent":
        args.json = True
    try:
        if (
            args.mode == "agent"
            and getattr(args, "reviewed_sha256", None)
            and not args.execute
        ):
            raise IntegrationError("--reviewed-sha256 requires --execute")
        _, profile = _select(args.config, args.connection)
        if profile.platform != "databricks" or getattr(profile, "databricks_service", None) not in (
            None,
            "ontos",
        ):
            raise IntegrationError("The selected connection is not an Ontos connection")
        with open_integration(profile) as adapter:
            action = args.ontos_action
            if action in ("version", "new-version"):
                return _create_odps_version(adapter, args)
            if action == "create" and Path(args.input).is_dir():
                return _create_directory(adapter, args)
            if action == "list":
                result = (
                    adapter.list_products()
                    if args.format == "native"
                    else adapter.list_products_odpc()
                )
                _emit(result, args.json)
                return 0
            if action == "search":
                _emit(
                    adapter.search_products_odpc(
                        args.query, offset=args.offset, limit=args.limit
                    ),
                    args.json,
                )
                return 0
            if action == "compare":
                source = Path(args.source)
                if (
                    source.is_symlink()
                    or not source.is_file()
                    or source.stat().st_size > 5 * 1024 * 1024
                ):
                    raise IntegrationError(
                        "Input must be a regular file no larger than 5 MiB"
                    )
                report = adapter.compare_product(
                    source.read_text(encoding="utf-8"), product_id=args.id
                )
                _emit(report, args.json)
                return 0 if report["source_validation"]["valid"] else 1
            if action == "export":
                from open_data_products.integrations.cli import _save_output_set

                target = Path(args.output)
                suffix = target.suffix.lower()
                if suffix not in (".yaml", ".yml", ".json"):
                    raise IntegrationError(
                        "ODPC output must use a .yaml, .yml or .json extension"
                    )
                document = adapter.list_products_odpc()
                rendered = (
                    json.dumps(document, indent=2, ensure_ascii=False) + "\n"
                    if suffix == ".json"
                    else yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
                )
                _save_output_set([(target, rendered)])
                _emit(
                    {
                        "status": "exported",
                        "output": str(target),
                        "format": "json" if suffix == ".json" else "yaml",
                        "products": len(document["catalog"]["productReferences"]),
                    },
                    args.json,
                )
                return 0
            if action == "get":
                native = adapter.get_product(args.id)
                if args.format == "odps":
                    result = restore_odps(native)
                elif args.format == "odps-draft":
                    result = _native_odps_draft(native, args.odps_version)
                    print(
                        "ODPS draft is incomplete: supply visibility, type, and any missing status before validation and creating a new version.",
                        file=sys.stderr,
                    )
                else:
                    result = native
                if args.output:
                    output = Path(args.output)
                    baseline = Path(str(output) + ".baseline.json")
                    if baseline.exists() or baseline.is_symlink():
                        raise IntegrationError(
                            "Retrieval baseline already exists; choose a new output path"
                        )
                    with output.open("x", encoding="utf-8") as out:
                        if args.format in ("odps", "odps-draft"):
                            yaml.safe_dump(
                                result, out, sort_keys=False, allow_unicode=True
                            )
                        else:
                            json.dump(result, out, indent=2, ensure_ascii=False)
                            out.write("\n")
                    try:
                        with baseline.open("x", encoding="utf-8") as out:
                            json.dump(
                                {
                                    "product_id": native["id"],
                                    "destination": profile.base_url,
                                    "sha256": _fingerprint(native),
                                },
                                out,
                                indent=2,
                            )
                            out.write("\n")
                    except OSError:
                        output.unlink()
                        raise
                _emit(result, args.json)
                return 0
            review = _review(adapter, args)
            if profile.read_only:
                raise IntegrationError("The connection is configured read-only")
            digest = args.reviewed_sha256
            if args.execute:
                if digest != review["review_sha256"]:
                    raise IntegrationError("Review digest does not match; review again")
                if action == "delete" and not args.confirm_permanent:
                    raise IntegrationError("Deletion requires --confirm-permanent")
            elif args.mode == "agent":
                if action == "delete" and not args.confirm_permanent:
                    raise IntegrationError("Deletion requires --confirm-permanent")
                digest = review["review_sha256"]
            elif not args.json and sys.stdin.isatty() and sys.stdout.isatty():
                _emit(review, False)
                try:
                    confirmed = (
                        input("Execute this Ontos " + action + "? [y/N]: ")
                        .strip()
                        .lower()
                    )
                except EOFError:
                    confirmed = ""
                if confirmed not in ("y", "yes"):
                    return 1
                digest = review["review_sha256"]
            else:
                _emit(review, args.json)
                return 1
            if _review(adapter, args)["review_sha256"] != digest:
                raise IntegrationError("Source or target changed; review again")
            if action == "create":
                result, contract_id = _execute_create(adapter, review)
            elif action == "update":
                result = adapter.update_product(args.id, review["proposed"])
            else:
                adapter.delete_product(args.id)
                result = {
                    "deleted_id": args.id,
                    "verification": "delete request succeeded",
                }
            if action in ("create", "update"):
                props = (
                    review["proposed"].get("customProperties")
                    or review["proposed"].get("custom_properties")
                    or []
                )
                if any(
                    isinstance(p, dict)
                    and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
                    for p in props
                ):
                    _verify_write(adapter, review["proposed"], result)
            output = {"review": review, "result": result} if args.json else result
            if action == "create" and contract_id:
                output = {
                    "review": review,
                    "result": result,
                    "contract_id": contract_id,
                }
            _emit(output, args.json)
            return 0
    except (IntegrationError, OSError, ValueError) as exc:
        print_error_payload(exc, as_json=args.json)
        return 1
