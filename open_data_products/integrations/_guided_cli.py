"""Interactive shortcuts built on reviewed platform integration operations."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from uuid import UUID
from typing import Dict, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

import yaml

from ..cli_core import print_error_payload
from .adapter import open_integration
from .config import ConnectionProfile, IntegrationError

SETTINGS = Path(".open-data-products/integrations.yaml")


def add_guided_parsers(subparsers: argparse._SubParsersAction) -> None:
    """Add optional short commands alongside the established integrations tree."""
    connect = subparsers.add_parser(
        "connect",
        help="Select a platform connection for this workspace",
        description="Check and select a named platform connection for this workspace.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n  open-data-products connect status\n"
            "  open-data-products connect openmetadata --config connections.yaml\n"
            "  open-data-products connect aws --config connections.yaml\n\n"
            "AWS Identity Center sign-in may open a browser. A successful connection "
            "checks the caller and domain; project or catalog reads can still require "
            "additional access."
        ),
    )
    connect.add_argument("connection", nargs="?", help="Connection profile name")
    connect.add_argument("--config", help="Connection configuration YAML")
    connect.add_argument("--json", action="store_true", help="Emit structured JSON")
    products = subparsers.add_parser(
        "openmetadata",
        aliases=["products"],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Work with products in OpenMetadata (products is a compatibility alias)",
        description="Discover catalog evidence or review product operations using an OpenMetadata connection.",
        epilog=(
            'Examples:\n  open-data-products openmetadata products search "campaign"\n'
            '  open-data-products openmetadata products create ./products --domain "Banking"\n\n'
            "Next steps:\n  Use open-data-products openmetadata COMMAND --help for options and examples."
        ),
    )
    actions = products.add_subparsers(dest="guided_action", required=True)
    from .cli import add_integrations_parser

    add_integrations_parser(actions)
    _add_product_actions(actions)
    discover = actions.add_parser(
        "discover",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        help="Discover read-only catalog evidence",
        description="Retrieve available product and catalog evidence without modifying OpenMetadata.",
        epilog='Examples:\n  open-data-products openmetadata discover --id PRODUCT_UUID --json\n  open-data-products openmetadata discover --query "customer accounts" --json',
    )
    discover.add_argument("--config", help="Override connection configuration")
    discover.add_argument("--connection", help="Override connection profile")
    discover.add_argument("--id", help="Explicit product UUID")
    discover.add_argument("--query", help="Catalog search query")
    discover.add_argument(
        "--limit", type=int, default=20, help="Candidate limit, 1 to 100 (default: 20)"
    )
    discover.add_argument("--json", action="store_true", help="Emit structured JSON")
    nested = actions.add_parser("products", help="Manage OpenMetadata data products")
    _add_product_actions(
        nested.add_subparsers(dest="guided_action", required=True), mutations=True
    )


def _add_product_actions(
    actions: argparse._SubParsersAction, *, mutations: bool = False
) -> None:
    names = ("list", "search", "get", "compare", "create", "export") + (
        ("update", "delete") if mutations else ()
    )
    for name in names:
        p = actions.add_parser(
            name,
            formatter_class=argparse.RawDescriptionHelpFormatter,
            help={
                "list": "List products",
                "search": "Search products",
                "get": "Retrieve a product",
                "compare": "Compare source with a product",
                "create": "Review and create products in OpenMetadata interactively",
                "export": "Export OpenMetadata products as an ODPC catalog",
                "update": "Review and update a product by UUID",
                "delete": "Review and permanently delete a product by UUID",
            }[name],
        )
        p.add_argument("--config", help="Override connection configuration")
        p.add_argument("--connection", help="Override connection profile")
        p.add_argument("--json", action="store_true", help="Emit structured JSON")
        if name == "search":
            p.add_argument("query", help="Product search query")
            p.add_argument(
                "--offset",
                type=int,
                default=0,
                help="Search result offset (default: 0)",
            )
            p.add_argument(
                "--limit",
                type=int,
                default=20,
                help="Maximum search results (default: 20)",
            )
        if name in ("get", "compare"):
            p.add_argument(
                "product",
                nargs="?",
                help="Product UUID (positional compatibility form)",
            )
            p.add_argument(
                "--id", help="OpenMetadata product UUID; names are not accepted"
            )
        if name == "get":
            p.add_argument(
                "--format",
                choices=("native", "odps"),
                default="native",
                help="Response format (default: native)",
            )
        if name == "compare":
            p.add_argument("--source", required=True, help="Local ODPS file to compare")
            p.add_argument(
                "--domain", help="Expected destination domain; inferred when unique"
            )
        if name == "create":
            p.description = (
                "Review one ODPS 4.1 file or folder, then confirm creation in the selected\n"
                "writable OpenMetadata 2.1.0 connection. Non-interactive and --json runs\n"
                "only review; use openmetadata api products create for scripted execution.\n"
                "Creating metadata does not verify marketplace UI visibility."
            )
            p.epilog = 'Example:\n  open-data-products openmetadata products create products/ --domain "Retail Banking"'
            p.add_argument("source", help="ODPS YAML/JSON file or folder")
            p.add_argument(
                "--domain",
                required=True,
                help="Existing destination domain fully qualified name; quote the value",
            )
            p.add_argument(
                "--owner",
                action="append",
                dest="owners",
                help="Existing user:NAME or team:FQN; repeatable",
            )
            p.add_argument(
                "--tag",
                action="append",
                dest="tags",
                help="Existing classification tag FQN; repeatable",
            )
        if name == "export":
            p.add_argument(
                "--output",
                required=True,
                help="New ODPC .yaml, .yml or .json file (never overwritten)",
            )
        if name in ("update", "delete"):
            p.add_argument(
                "--id",
                required=True,
                help="OpenMetadata product UUID (names are not accepted)",
            )
            p.add_argument(
                "--execute",
                action="store_true",
                help="Execute a previously reviewed operation",
            )
            p.add_argument("--reviewed-sha256", help="Digest from a previous review")
        if name == "update":
            p.add_argument(
                "--input", "-i", help="ODPS YAML or JSON file to review for this update"
            )
            p.add_argument("--title", help="New display title")
            p.add_argument("--description", help="New description")
            p.add_argument(
                "--domain", help="Replace domains with this FQN; quote multiword values"
            )
            p.add_argument(
                "--owner",
                action="append",
                dest="owners",
                help="Add an existing user:NAME or team:FQN; repeatable",
            )
            p.add_argument(
                "--tag",
                action="append",
                dest="tags",
                help="Add an existing classification tag FQN; repeatable",
            )
        if name == "delete":
            p.add_argument(
                "--confirm-permanent",
                action="store_true",
                help="Confirm permanent recursive deletion for scripted execution",
            )


def _settings() -> Dict[str, str]:
    if not SETTINGS.exists():
        return {}
    try:
        data = yaml.safe_load(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError):
        raise IntegrationError("Cannot read workspace integration selection") from None
    if (
        not isinstance(data, dict)
        or set(data) != {"config", "connection"}
        or not all(
            isinstance(data.get(x), str) and data[x] for x in ("config", "connection")
        )
    ):
        raise IntegrationError("Invalid workspace integration selection")
    return data


def _select(
    config_path: Optional[str] = None, connection: Optional[str] = None
) -> Tuple[str, ConnectionProfile]:
    settings = {} if config_path else _settings()
    path = config_path or settings.get("config") or "connections.yaml"
    target = Path(path).expanduser()
    if not target.is_file():
        raise IntegrationError(
            "Connection configuration is required. Run 'open-data-products config setup' or supply an existing --config."
        )
    from .config import _UniqueLoader
    from .._guided_handoff import _resolve_discovery_profile

    try:
        root = yaml.load(target.read_text(encoding="utf-8"), Loader=_UniqueLoader)
        default = root.get("default_connection") if isinstance(root, dict) else None
    except (OSError, UnicodeError, yaml.YAMLError):
        raise IntegrationError("Cannot read connection configuration") from None
    name = (
        connection or (None if config_path else settings.get("connection")) or default
    )
    if not name:
        raise IntegrationError("Select a platform connection by name")
    return str(target.resolve()), _resolve_discovery_profile(str(target), name)


def _connection_status(as_json: bool) -> int:
    """Show the effective local selection without checking connectivity."""
    settings = _settings()
    unselected = False
    if not settings:
        config = Path("connections.yaml")
        if not config.exists():
            unselected = True
        else:
            from .config import _UniqueLoader

            try:
                root = yaml.load(
                    config.read_text(encoding="utf-8"), Loader=_UniqueLoader
                )
            except (OSError, UnicodeError, yaml.YAMLError):
                raise IntegrationError("Cannot read connection configuration") from None
            if (
                not isinstance(root, dict)
                or root.get("version") != 1
                or not isinstance(root.get("connections"), dict)
            ):
                raise IntegrationError("Invalid connection configuration")
            unselected = root.get("default_connection") is None
    if unselected:
        result = {"selection": "none", "connectivity": "not_checked"}
    else:
        path, profile = _select()
        result = {
            "selection": "workspace" if settings else "default",
            "connection": profile.name,
            "platform": profile.platform,
            "config": path,
            "connectivity": "not_checked",
        }
        if profile.platform == "aws":
            result["region"] = profile.aws_region
            result["domain"] = profile.aws_domain
            if profile.aws_project:
                result["project"] = profile.aws_project
        elif profile.base_url:
            parts = urlsplit(profile.base_url)
            result["endpoint"] = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        if profile.databricks_service:
            result["service"] = profile.databricks_service
    if as_json:
        print(json.dumps(result, indent=2))
    elif result["selection"] == "none":
        print("No connection selected. Run open-data-products connect CONNECTION.")
    else:
        print("Connection: " + result["connection"])
        print("Platform: " + result["platform"])
        if result.get("endpoint"):
            print("Endpoint: " + result["endpoint"])
        if result.get("service"):
            print("Service: " + result["service"])
        if result.get("region"):
            print("Region: " + result["region"])
        if result.get("domain"):
            print("Domain: " + result["domain"])
        print("Selection: " + ("workspace" if settings else "configuration default"))
        print("Connectivity: not checked")
    return 0


def _emit(value, structured=False):  # type: ignore[no-untyped-def]
    if structured:
        print(json.dumps(value, indent=2))
    elif isinstance(value, list):
        for item in value:
            print(
                f"{item.get('displayName') or item.get('name') or item.get('id')}\t{item.get('id', '')}"
            )
        if not value:
            print("No products found.")
    else:
        print(json.dumps(value, indent=2, ensure_ascii=False))


def _interactive(args: argparse.Namespace) -> bool:
    return not args.json and sys.stdin.isatty() and sys.stdout.isatty()


def _product_uuid(args: argparse.Namespace) -> str:
    """Require a UUID without resolving names through a platform listing."""
    if args.id and args.product:
        raise IntegrationError(
            "Provide the product UUID once, using --id or the positional argument"
        )
    try:
        return str(UUID(args.id or args.product))
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError(
            "A valid product UUID is required; names are not accepted"
        ) from None


def handle_guided(args):  # type: ignore[no-untyped-def]
    """Execute a short integration command using existing adapter services."""
    try:
        if (
            args.command == "connect"
            and args.connection == "status"
            and not args.config
        ):
            return _connection_status(args.json)
        path, profile = _select(args.config, args.connection)
        if args.command == "openmetadata" and profile.platform != "openmetadata":
            raise IntegrationError(
                "The selected connection is not an OpenMetadata connection"
            )
        with open_integration(profile) as adapter:
            if args.command == "connect":
                try:
                    result = adapter.check_connection()
                except IntegrationError as exc:
                    if (
                        profile.platform == "aws"
                        and getattr(exc, "category", None) == "credentials"
                        and not args.json
                        and sys.stdin.isatty()
                    ):
                        adapter.login()
                        result = adapter.check_connection()
                    else:
                        raise
                if result.get("status") != "connected":
                    raise IntegrationError("Connection check did not succeed")
                SETTINGS.parent.mkdir(parents=True, exist_ok=True)
                SETTINGS.write_text(
                    yaml.safe_dump(
                        {"config": path, "connection": profile.name}, sort_keys=True
                    ),
                    encoding="utf-8",
                )
                payload = {
                    "connection": profile.name,
                    "platform": profile.platform,
                    "config": path,
                    "status": result.get("status"),
                }
                if profile.platform == "aws":
                    for key in (
                        "region",
                        "domain",
                        "caller_account",
                        "caller_arn",
                        "domain_status",
                    ):
                        if result.get(key) is not None:
                            payload[key] = result[key]
                _emit(payload, args.json)
                return 0
            required = {
                "discover": ("discover_context",),
                "list": ("list_products_odpc",),
                "search": ("search_products_odpc",),
                "get": ("get_product",),
                "compare": ("get_product", "compare_product"),
                "create": ("review_create", "find_create_candidates", "create_product"),
                "export": ("list_products_odpc",),
                "update": ("review_update", "update_product"),
                "delete": ("review_delete", "delete_product"),
            }[args.guided_action]
            if args.guided_action == "get" and args.format == "odps":
                required += ("export_odps",)
            if any(not callable(getattr(adapter, method, None)) for method in required):
                raise IntegrationError(
                    "The selected platform does not support this operation"
                )
            if args.guided_action == "discover":
                _emit(
                    adapter.discover_context(
                        product_id=args.id, query=args.query, limit=args.limit
                    ),
                    args.json,
                )
                return 0
            if args.guided_action == "list":
                _emit(adapter.list_products_odpc(), args.json)
                return 0
            if args.guided_action == "export":
                from .cli import _save_output_set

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
            if args.guided_action == "search":
                _emit(
                    adapter.search_products_odpc(
                        args.query, offset=args.offset, limit=args.limit
                    ),
                    args.json,
                )
                return 0
            if args.guided_action == "create":
                from open_data_products_openmetadata.cli import guided_create

                return guided_create(adapter, args)
            if args.guided_action in ("update", "delete"):
                from open_data_products_openmetadata.cli import guided_mutate

                return guided_mutate(adapter, args)
            if args.guided_action == "get":
                product_id = _product_uuid(args)
                result = (
                    adapter.get_product(
                        product_id, include_domains=True, include_owners_tags=True
                    )
                    if args.format == "native"
                    else adapter.export_odps(product_id)
                )
                payload = {
                    "data": result.data,
                    "provenance": asdict(result.provenance),
                    "validation": (
                        asdict(result.validation) if result.validation else None
                    ),
                }
                _emit(payload, args.json)
                return 0 if result.validation is None or result.validation.valid else 1
            product_id = _product_uuid(args)
            domain = args.domain
            if not domain:
                result = adapter.get_product(product_id, include_domains=True)
                refs = (
                    result.data.get("domains")
                    if isinstance(result.data, dict)
                    else None
                )
                if (
                    not isinstance(refs, list)
                    or len(refs) != 1
                    or not isinstance(refs[0], dict)
                    or not refs[0].get("fullyQualifiedName")
                ):
                    raise IntegrationError(
                        "Product domain is missing or ambiguous; specify --domain"
                    )
                domain = refs[0]["fullyQualifiedName"]
            result = adapter.compare_product(
                Path(args.source).read_text(encoding="utf-8"),
                product_id=product_id,
                domain=domain,
            )
            _emit(result.to_dict(), args.json)
            return 0 if result.source_validation.valid else 1
    except (IntegrationError, OSError, UnicodeError) as exc:
        message = (
            str(exc)
            if isinstance(exc, IntegrationError)
            else "Unable to read or write a local file"
        )
        print_error_payload(message, as_json=getattr(args, "json", False))
        return 1
