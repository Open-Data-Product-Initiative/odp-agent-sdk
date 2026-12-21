"""Explicit local-storage initialization and inspection commands."""

import json
import sys


def add_storage_parser(subparsers):
    """Register storage commands without opening a database."""
    parser = subparsers.add_parser(
        "storage", help="Initialize or inspect local SDK storage"
    )
    actions = parser.add_subparsers(dest="storage_action", required=True)
    for name in (
        "init",
        "status",
        "migrate",
        "purge-legacy",
        "list-legacy",
    ):
        action = actions.add_parser(
            name, help="{} local storage".format(name.capitalize())
        )
        action.add_argument(
            "--workspace",
            default=".",
            help="Workspace containing optional storage settings",
        )
        action.add_argument("--config", help="Connections configuration file")
        action.add_argument("--path", help="Absolute local database path")
        action.add_argument("--journal-mode", choices=("wal", "delete"))
        action.add_argument("--json", action="store_true", help="Emit JSON")
        if name == "purge-legacy":
            action.add_argument(
                "fingerprint", help="Fingerprint of one staged legacy import"
            )
            action.add_argument(
                "--confirm",
                action="store_true",
                help="Permanently remove the staged copy",
            )
        if name == "migrate":
            action.add_argument(
                "--quiesced",
                action="store_true",
                help="Confirm other clients and legacy cache writers have been stopped",
            )


def handle_storage_command(args):
    """Execute storage command with sanitized errors."""
    from dataclasses import replace
    from .persistence import StorageError, StoreManager
    from .plugins import PluginError, open_workspace

    try:
        from pathlib import Path

        config = Path(args.config).expanduser().resolve() if args.config else None
        manager = open_workspace(args.workspace, connections_file=config).storage
        overrides = {}
        if args.path is not None:
            overrides["path"] = args.path
        if args.journal_mode is not None:
            overrides["journal_mode"] = args.journal_mode
        if overrides:
            manager = StoreManager(
                replace(manager.profile, **overrides), workspace=manager._workspace
            )
        if args.storage_action == "init":
            result = manager.initialize()
        elif args.storage_action == "status":
            result = manager.status()
        elif args.storage_action == "migrate":
            result = manager.migrate(quiesced=args.quiesced)
        elif args.storage_action == "list-legacy":
            from .persistence.legacy import list_legacy_imports

            result = list_legacy_imports(manager)
        elif args.storage_action == "purge-legacy":
            from .persistence.legacy import purge_legacy_import

            result = purge_legacy_import(
                manager, args.fingerprint, confirmed=args.confirm
            )
        print(json.dumps(result, indent=2) if args.json else str(result))
        return 0
    except (StorageError, PluginError) as exc:
        result = {"error": exc.code, "message": str(exc)}
        print(
            json.dumps(result) if args.json else "storage: " + result["message"],
            file=sys.stderr,
        )
        return 1
