"""CLI entry points for Databricks Unity Catalog and Marketplace."""

import argparse
import json

from open_data_products.cli_core import print_error_payload
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations._guided_cli import _select
from ._databricks_workspace import (
    DatabricksWorkspace,
    compare_contract,
    marketplace_get,
    marketplace_list,
    statement_status,
    unity_catalogs,
    unity_schemas,
    unity_table,
    unity_tables,
)


def _common(parser, *, paged=False):
    parser.add_argument("--config", help="Connection configuration YAML")
    parser.add_argument("--connection", help="Named Databricks connection")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON")
    if paged:
        parser.add_argument(
            "--page-size", type=int, default=50, help="Page size from 1 to 100"
        )
        parser.add_argument("--page-token", help="Continue from a prior page")


def add_workspace_parsers(services):
    """Register independent Unity Catalog and Marketplace commands."""
    unity = services.add_parser(
        "unity-catalog", help="Inspect governed Databricks assets"
    )
    objects = unity.add_subparsers(dest="unity_object", required=True)
    for kind in ("catalogs", "schemas", "tables"):
        obj = objects.add_parser(kind, help="Inspect " + kind)
        actions = obj.add_subparsers(dest="workspace_action", required=True)
        listing = actions.add_parser("list", help="List one page of visible " + kind)
        _common(listing, paged=True)
        if kind != "tables":
            get = actions.add_parser("get", help="Inspect one " + kind[:-1])
            _common(get)
            get.add_argument(
                "--name", required=True, help="Fully qualified object name"
            )
        if kind in ("schemas", "tables"):
            listing.add_argument("--catalog", required=True, help="Parent catalog name")
        if kind == "tables":
            listing.add_argument("--schema", required=True, help="Parent schema name")
            get = actions.add_parser("get", help="Inspect one table and its columns")
            _common(get)
            get.add_argument("--name", required=True, help="Fully qualified table name")
            compare = actions.add_parser(
                "compare", help="Compare a local contract model with table metadata"
            )
            _common(compare)
            compare.add_argument(
                "--name", required=True, help="Fully qualified table name"
            )
            compare.add_argument(
                "--contract", required=True, help="Local Data Contract YAML/JSON"
            )
            compare.add_argument("--model", help="Contract schema model name")
    statements = objects.add_parser(
        "statements", help="Inspect a submitted SQL statement"
    )
    statement_actions = statements.add_subparsers(
        dest="workspace_action", required=True
    )
    status = statement_actions.add_parser("get", help="Get a SQL statement state")
    _common(status)
    status.add_argument("--id", required=True, help="SQL statement ID")
    marketplace = services.add_parser(
        "marketplace", help="Inspect Databricks Marketplace listings"
    )
    objects = marketplace.add_subparsers(dest="marketplace_object", required=True)
    listing = objects.add_parser("listings", help="Inspect Marketplace listings")
    actions = listing.add_subparsers(dest="workspace_action", required=True)
    show = actions.add_parser("list", help="List one page of Marketplace listings")
    _common(show, paged=True)
    show.add_argument(
        "--scope",
        choices=("provider", "consumer"),
        default="consumer",
        help="Provider-owned or consumer-visible listings",
    )
    get = actions.add_parser("get", help="Inspect one Marketplace listing")
    _common(get)
    get.add_argument("--id", required=True, help="Marketplace listing ID")
    get.add_argument("--scope", choices=("provider", "consumer"), default="consumer")


def _show(payload, as_json):
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    from open_data_products._guided_handoff import _safe_display

    if "items" in payload:
        for item in payload["items"]:
            print(
                _safe_display(
                    str(
                        item.get("full_name")
                        or item.get("name")
                        or item.get("id")
                        or "(unnamed)"
                    )
                )
            )
        if not payload["items"]:
            print("No items in this page.")
        if payload.get("next_page_token"):
            print("Next page token: " + _safe_display(payload["next_page_token"]))
        print(payload["scope"])
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=True))


def handle_workspace(args):
    """Run a bounded Databricks workspace read operation."""
    try:
        _, profile = _select(args.config, args.connection)
        if profile.platform != "databricks":
            raise IntegrationError("Select a Databricks workspace connection")
        client = DatabricksWorkspace(profile)
        if args.databricks_service == "unity-catalog":
            if args.unity_object == "statements":
                result = statement_status(client, args.id)
            elif args.workspace_action == "get" and args.unity_object in (
                "catalogs",
                "schemas",
            ):
                from ._databricks_workspace import unity_object

                result = unity_object(client, args.unity_object, args.name)
            elif args.unity_object == "catalogs":
                result = unity_catalogs(
                    client, size=args.page_size, token=args.page_token
                )
            elif args.unity_object == "schemas":
                result = unity_schemas(
                    client, args.catalog, size=args.page_size, token=args.page_token
                )
            elif args.workspace_action == "list":
                result = unity_tables(
                    client,
                    args.catalog,
                    args.schema,
                    size=args.page_size,
                    token=args.page_token,
                )
            elif args.workspace_action == "compare":
                result = compare_contract(
                    client, args.name, args.contract, model=args.model
                )
            else:
                result = unity_table(client, args.name)
        elif args.workspace_action == "list":
            result = marketplace_list(
                client, scope=args.scope, size=args.page_size, token=args.page_token
            )
        else:
            result = marketplace_get(client, args.id, scope=args.scope)
        _show(result, args.json)
        return 0
    except (IntegrationError, OSError, UnicodeError) as exc:
        message = (
            str(exc)
            if isinstance(exc, IntegrationError)
            else "Unable to read configuration"
        )
        print_error_payload(message, as_json=args.json)
        return 1
