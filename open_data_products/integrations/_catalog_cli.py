"""Common read-only catalog CLI commands."""

import json
from datetime import date, datetime
from pathlib import Path

from ..cli_core import print_error_payload
from ._guided_cli import _select
from .adapter import open_integration
from .catalog import CatalogFacade
from .config import IntegrationError


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Response contains an unsupported value")


def add_catalog_parser(subparsers):
    """Register the common catalog commands."""
    parser = subparsers.add_parser(
        "catalog", help="Browse products in the selected platform"
    )
    actions = parser.add_subparsers(dest="catalog_action", required=True)
    for action in (
        "list",
        "search",
        "get",
        "revisions",
        "asset",
        "schema",
        "draft",
        "compare",
    ):
        command = actions.add_parser(
            action,
            help={
                "list": "List product references",
                "search": "Search product references",
                "get": "Retrieve a product summary",
                "revisions": "List product revisions when supported",
                "asset": "Inspect an asset when supported",
                "schema": "Inspect a table schema when supported",
                "draft": "Create an evidence-based ODPS draft when supported",
                "compare": "Compare an ODPS source to a product when supported",
            }[action],
        )
        _add_catalog_arguments(command, action)


def _add_catalog_arguments(command, action):
    command.add_argument("--config", help="Connection configuration YAML")
    command.add_argument(
        "--connection", help="Named connection; defaults to workspace selection"
    )
    command.add_argument("--json", action="store_true", help="Emit structured JSON")
    if action in ("list", "search"):
        command.add_argument(
            "--scope",
            choices=("inventory", "listings"),
            help="AWS: inventory is project products; listings are published products",
        )
        command.add_argument(
            "--limit", type=int, default=20, help="Maximum results per page (1–50)"
        )
        command.add_argument(
            "--cursor", help="Continuation cursor returned by the previous page"
        )
    if action == "search":
        command.add_argument("query", help="Text to search")
    if action in ("get", "revisions", "asset", "draft", "compare"):
        command.add_argument(
            "--id",
            required=True,
            help="Asset identifier" if action == "asset" else "Product identifier",
        )
    if action in ("get", "asset", "draft", "compare"):
        command.add_argument("--revision", help="Revision to retrieve, where supported")
    if action == "revisions":
        command.add_argument(
            "--cursor", help="Continuation cursor from the previous page"
        )
    if action == "schema":
        command.add_argument(
            "--database", required=True, help="Database containing the table"
        )
        command.add_argument("--table", required=True, help="Table name")
        command.add_argument("--catalog-id", help="AWS Glue catalog ID, when needed")

    if action in ("draft", "compare"):
        command.add_argument(
            "--language", help="Explicit ISO 639-1 language; required for AWS"
        )
    if action == "compare":
        command.add_argument(
            "--source", required=True, help="Local ODPS YAML or JSON source"
        )
        command.add_argument("--domain", help="OpenMetadata domain when required")


def add_aws_parser(subparsers):
    """Register AWS commands using the shared catalog operations."""
    parser = subparsers.add_parser("aws", help="Inspect AWS DataZone and Glue")
    groups = parser.add_subparsers(dest="aws_group", required=True)
    for group, operations in (
        ("products", ("list", "search", "get", "revisions")),
        ("assets", ("get",)),
        ("schema", ("get",)),
    ):
        group_parser = groups.add_parser(group, help="Inspect AWS " + group)
        actions = group_parser.add_subparsers(dest="aws_action", required=True)
        for operation in operations:
            action = {"assets": "asset", "schema": "schema"}.get(group, operation)
            description = {
                "list": "List inventory products or published listings",
                "search": "Search inventory products or published listings",
                "get": "Retrieve a product summary",
                "revisions": "List product revisions",
                "asset": "Retrieve an asset",
                "schema": "Retrieve a Glue table schema",
            }[action]
            command = actions.add_parser(operation, help=description)
            command.set_defaults(catalog_action=action)
            _add_catalog_arguments(command, action)


def handle_catalog(args):
    """Execute a common read-only catalog operation."""
    try:
        _, profile = _select(args.config, args.connection)
        if args.command == "aws" and profile.platform != "aws":
            raise IntegrationError("Select an AWS connection")
        with open_integration(profile) as adapter:
            facade = CatalogFacade(adapter)
            if args.catalog_action in ("list", "search"):
                result = facade.products(
                    query=getattr(args, "query", None),
                    scope=args.scope,
                    limit=args.limit,
                    cursor=args.cursor,
                )
            elif args.catalog_action == "get":
                result = facade.get(args.id, revision=args.revision)
            elif args.catalog_action == "revisions":
                result = facade.revisions(args.id, cursor=args.cursor)
            elif args.catalog_action == "asset":
                result = facade.asset(args.id, revision=args.revision)
            elif args.catalog_action == "draft":
                result = facade.draft(
                    args.id, language=args.language, revision=args.revision
                )
            elif args.catalog_action == "compare":
                path = Path(args.source).expanduser()
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or path.stat().st_size > 5 * 1024 * 1024
                ):
                    raise IntegrationError(
                        "Source must be a regular file no larger than 5 MiB"
                    )
                with path.open("rb") as handle:
                    content = handle.read(5 * 1024 * 1024 + 1)
                if len(content) > 5 * 1024 * 1024:
                    raise IntegrationError(
                        "Source must be a regular file no larger than 5 MiB"
                    )
                try:
                    source = content.decode("utf-8")
                except UnicodeError:
                    raise IntegrationError("Source must use UTF-8") from None
                result = facade.compare(
                    args.id,
                    source,
                    language=args.language,
                    revision=args.revision,
                    domain=args.domain,
                )
            else:
                result = facade.schema(
                    args.database, args.table, catalog_id=args.catalog_id
                )
        if args.json or args.catalog_action in (
            "get",
            "asset",
            "schema",
            "draft",
            "compare",
        ):
            print(
                json.dumps(result, indent=2, ensure_ascii=False, default=_json_default)
            )
        else:
            for item in result["items"]:
                if args.catalog_action == "revisions":
                    print(
                        "{}\t{}".format(
                            item.get("revision", "(unknown)"), item.get("createdAt", "")
                        )
                    )
                else:
                    print("{}\t{}".format(item.get("name") or "(unnamed)", item["id"]))
            if not result["items"]:
                print(
                    "No revisions found."
                    if args.catalog_action == "revisions"
                    else "No products found."
                )
            for warning in result.get("warnings", []):
                print("Note: " + warning)
            if result["next_cursor"]:
                print(
                    "More results are available; use --json to retrieve the continuation cursor."
                )
            elif result["complete"] is False:
                print("Results are incomplete; continuation is unavailable.")
        if (
            args.catalog_action == "compare"
            and not result["source_validation"]["valid"]
        ):
            return 1
        return 0
    except (IntegrationError, OSError) as exc:
        message = (
            str(exc)
            if isinstance(exc, IntegrationError)
            else "Unable to read source file"
        )
        print_error_payload(message, as_json=args.json, spec="catalog")
        return 1
