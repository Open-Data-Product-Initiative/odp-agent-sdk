"""Command-line access to the Ontos product lifecycle."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

from open_data_products.cli_core import print_error_payload
from open_data_products.integrations._guided_cli import _emit, _select
from ._ontos_mapping import (
    SOURCE_DOCUMENT_PROPERTIES,
    restore_odps,
)
from open_data_products.integrations.adapter import open_integration
from open_data_products.integrations.config import IntegrationError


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
        epilog='Example: open-data-products databricks ontos products search "customer"\nRemote write commands require professional-databricks.',
    )
    actions = products.add_subparsers(dest="ontos_action", required=True)
    for action in (
        "list",
        "search",
        "compare",
        "export",
        "get",
    ):
        help_text = {
            "list": "List products as an ODPC catalog or native records",
            "search": "Search products and return an ODPC catalog",
            "compare": "Compare an ODPS source with an Ontos product",
            "export": "Export visible products as an ODPC catalog",
            "get": "Retrieve a product or prepare an ODPS draft",
        }.get(action)
        descriptions = {
            "list": "List visible products as an ODPC catalog by default.\nNative JSON is available with --format native --json.",
            "search": "Search the Ontos shared index and return an ODPC catalog. Candidate limits,\nindex lag, permissions and unavailable hits can affect results.",
            "compare": "Compare a proposed ODPS 4.1 or 4.2 file with a product without writing.\nMissing or invalid source snapshots are unverified.",
            "export": "Save visible Ontos product references as a new ODPC catalog.\nOntos may collapse product versions.",
            "get": "Retrieve native metadata, a preserved ODPS source, or an incomplete ODPS draft.\nSaving output also saves a retrieval baseline.",
        }
        examples = {
            "list": "Example: open-data-products databricks ontos products list --format native --json",
            "search": 'Example: open-data-products databricks ontos products search "customer" --limit 20',
            "compare": "Example: open-data-products databricks ontos products compare --id PRODUCT_UUID --source product.yaml",
            "export": "Example: open-data-products databricks ontos products export --output catalog.yaml",
            "get": "Example: open-data-products databricks ontos products get --id PRODUCT_UUID --format odps --output product.yaml",
        }
        parser = actions.add_parser(
            action,
            help=help_text,
            description=descriptions[action],
            epilog=examples.get(action),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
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
        if action in ("get", "compare"):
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
    try:
        from professional_databricks._ontos_cli import add_ontos_write_commands
    except ModuleNotFoundError as exc:
        if exc.name != "professional_databricks":
            raise
    else:
        add_ontos_write_commands(actions)


def _add_mode_argument(parser):
    parser.add_argument(
        "--mode",
        choices=("human", "agent"),
        default="human",
        help="human: review interactively (default); agent: run without prompts and emit JSON",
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


def handle_ontos(args):
    """Review or perform an Ontos product operation."""
    if args.ontos_action in ("create", "update", "delete", "version", "new-version"):
        from professional_databricks._ontos_cli import (
            handle_ontos as handle_professional,
        )

        return handle_professional(args)
    if args.mode == "agent":
        args.json = True
    try:
        _, profile = _select(args.config, args.connection)
        if profile.platform != "databricks" or getattr(
            profile, "databricks_service", None
        ) not in (
            None,
            "ontos",
        ):
            raise IntegrationError("The selected connection is not an Ontos connection")
        with open_integration(profile) as adapter:
            action = args.ontos_action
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
            raise IntegrationError("Unsupported Ontos action")
    except (IntegrationError, OSError, ValueError) as exc:
        print_error_payload(exc, as_json=args.json)
        return 1
