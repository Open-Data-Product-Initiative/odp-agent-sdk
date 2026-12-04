"""CLI for DataHub metadata."""

import json
from pathlib import Path

from ..cli_core import print_error_payload
from .adapter import open_integration
from .config import IntegrationError, load_integration_config


def add_datahub_parser(subparsers):
    """Register DataHub metadata commands."""
    parser = subparsers.add_parser(
        "datahub", help="Inspect and manage DataHub catalog metadata"
    )
    commands = parser.add_subparsers(dest="datahub_command", required=True)
    for name in (
        "check",
        "discover",
        "domains",
        "domain-create",
        "products",
        "get",
        "lineage",
    ):
        command = commands.add_parser(name)
        if name == "products":
            actions = command.add_subparsers(dest="datahub_action", required=True)
            targets = [
                actions.add_parser(action)
                for action in (
                    "list",
                    "search",
                    "create",
                    "update",
                    "delete",
                    "export",
                    "compare",
                    "assign",
                    "contract-import",
                    "contract-get",
                )
            ]
            targets[1].add_argument("--query", required=True)
            for target in targets[:2]:
                target.add_argument("--odpc", action="store_true")
                target.add_argument("--limit", type=int, default=20)
                target.add_argument("--page", action="store_true")
                target.add_argument("--cursor")
            targets[2].add_argument("--input", required=True)
            targets[2].add_argument("--domain", required=True)
            targets[2].add_argument("--language", default="en")
            for target in targets[3:]:
                target.add_argument("--id", required=True)
            targets[3].add_argument("--title")
            targets[3].add_argument("--description")
            targets[4].add_argument("--confirm-permanent", action="store_true")
            for target in targets[2:5]:
                target.add_argument("--execute", action="store_true")
                target.add_argument("--reviewed-sha256")
            targets[6].add_argument("--input", required=True)
            targets[7].add_argument("--owner", action="append")
            targets[7].add_argument("--tag", action="append")
            targets[7].add_argument("--domain")
            targets[8].add_argument("--input", required=True)
            for target in (targets[7], targets[8]):
                target.add_argument("--execute", action="store_true")
                target.add_argument("--reviewed-sha256")
        else:
            targets = [command]
        for target in targets:
            target.add_argument("--config", default="connections.yaml")
            target.add_argument("--connection")
            target.add_argument("--json", action="store_true")
            if name in ("discover", "domains", "lineage"):
                target.add_argument("--limit", type=int, default=20)
            if name == "domains":
                target.add_argument("--page", action="store_true")
                target.add_argument("--cursor")
            if name == "discover":
                target.add_argument("--query")
                target.add_argument("--id")
            if name in ("get", "lineage"):
                target.add_argument("--id", required=True)
            if name == "domain-create":
                target.add_argument("--name", required=True)
                target.add_argument("--domain-id", required=True)
                target.add_argument("--description", required=True)
                target.add_argument("--parent")
                target.add_argument("--execute", action="store_true")
                target.add_argument("--reviewed-sha256")


def handle_datahub(args):
    """Execute a DataHub metadata operation."""
    try:
        profile = load_integration_config(args.config).select(args.connection)
        if profile.platform != "datahub":
            raise IntegrationError("Select a DataHub connection")
        with open_integration(profile) as adapter:
            if args.datahub_command == "check":
                result = adapter.check_connection()
            elif args.datahub_command == "discover":
                result = adapter.discover_context(
                    product_id=args.id, query=args.query, limit=args.limit
                )
            elif args.datahub_command == "domains":
                result = (
                    adapter.list_domains_page(limit=args.limit, cursor=args.cursor)
                    if args.page or args.cursor
                    else adapter.list_domains(limit=args.limit)
                )
            elif args.datahub_command == "domain-create":
                options = {
                    "name": args.name,
                    "domain_id": args.domain_id,
                    "description": args.description,
                    "parent": args.parent,
                }
                if args.execute:
                    if not args.reviewed_sha256:
                        raise IntegrationError("Execution requires --reviewed-sha256")
                    result = adapter.create_domain(
                        reviewed_sha256=args.reviewed_sha256, **options
                    )
                else:
                    result = adapter.review_domain_create(**options)
            elif args.datahub_command == "get":
                result = adapter.get_native(args.id)
            elif args.datahub_command == "lineage":
                result = adapter.get_lineage(args.id, limit=args.limit)
            elif args.datahub_action in ("create", "update", "delete"):
                action = args.datahub_action
                if args.execute and not args.reviewed_sha256:
                    raise IntegrationError("Execution requires --reviewed-sha256")
                if action == "create":
                    source_path = Path(args.input)
                    if source_path.stat().st_size > 1024 * 1024:
                        raise IntegrationError(
                            "ODPS input exceeds the preservation limit"
                        )
                    source = source_path.read_text(encoding="utf-8")
                    options = {"domain": args.domain, "language": args.language}
                    result = (
                        adapter.create_product(
                            source, reviewed_sha256=args.reviewed_sha256, **options
                        )
                        if args.execute
                        else adapter.review_create(source, **options)
                    )
                elif action == "update":
                    options = {"title": args.title, "description": args.description}
                    result = (
                        adapter.update_product(
                            args.id, reviewed_sha256=args.reviewed_sha256, **options
                        )
                        if args.execute
                        else adapter.review_update(args.id, **options)
                    )
                else:
                    result = (
                        adapter.delete_product(
                            args.id,
                            reviewed_sha256=args.reviewed_sha256,
                            confirm_permanent=args.confirm_permanent,
                        )
                        if args.execute
                        else adapter.review_delete(args.id)
                    )
            elif args.datahub_action == "export":
                result = adapter.export_odps(args.id)
            elif args.datahub_action == "contract-get":
                result = adapter.get_preserved_contract_source(args.id)
            elif args.datahub_action in ("compare", "assign", "contract-import"):
                action = args.datahub_action
                if action == "assign":
                    if args.execute and not args.reviewed_sha256:
                        raise IntegrationError("Execution requires --reviewed-sha256")
                    options = {
                        "owners": args.owner,
                        "tags": args.tag,
                        "domain": args.domain,
                    }
                    result = (
                        adapter.assign_metadata(
                            args.id, reviewed_sha256=args.reviewed_sha256, **options
                        )
                        if args.execute
                        else adapter.review_assignments(args.id, **options)
                    )
                else:
                    source_path = Path(args.input)
                    if source_path.stat().st_size > 1024 * 1024:
                        raise IntegrationError("Input exceeds the 1 MiB limit")
                    source = source_path.read_text(encoding="utf-8")
                    if action == "compare":
                        result = adapter.compare_product(source, product_id=args.id)
                    elif args.execute:
                        if not args.reviewed_sha256:
                            raise IntegrationError(
                                "Execution requires --reviewed-sha256"
                            )
                        result = adapter.import_contract(
                            source,
                            product_id=args.id,
                            reviewed_sha256=args.reviewed_sha256,
                        )
                    else:
                        result = adapter.review_contract_import(
                            source, product_id=args.id
                        )
            elif args.datahub_action == "search":
                if args.odpc and (args.page or args.cursor):
                    raise IntegrationError(
                        "ODPC search cannot be combined with page or cursor"
                    )
                result = (
                    adapter.search_products_odpc(args.query, limit=args.limit)
                    if args.odpc
                    else (
                        adapter.search_products_page(
                            args.query, limit=args.limit, cursor=args.cursor
                        )
                        if args.page or args.cursor
                        else adapter.search_products(args.query, limit=args.limit)
                    )
                )
            else:
                if args.odpc and (args.page or args.cursor):
                    raise IntegrationError(
                        "ODPC listing cannot be combined with page or cursor"
                    )
                result = (
                    adapter.list_products_odpc(limit=args.limit)
                    if args.odpc
                    else (
                        adapter.list_products_page(limit=args.limit, cursor=args.cursor)
                        if args.page or args.cursor
                        else adapter.list_products(limit=args.limit)
                    )
                )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (IntegrationError, OSError, UnicodeError) as exc:
        print_error_payload(
            (
                str(exc)
                if isinstance(exc, IntegrationError)
                else "Unable to read configuration"
            ),
            as_json=args.json,
        )
        return 1
