"""Command bridge for the optional semantics distribution."""

import importlib
import sys


def add_semantics_parser(subparsers):
    """Register the optional semantics command without importing the plugin."""
    parser = subparsers.add_parser(
        "semantics",
        help="Search vocabularies and analyze payload semantics (optional plugin)",
    )
    actions = parser.add_subparsers(dest="semantics_action", required=True)
    search = actions.add_parser(
        "search", help="Search the configured vocabulary service"
    )
    search.add_argument("--term", required=True)
    analyze = actions.add_parser(
        "analyze",
        help="Analyze a JSON sample; field names are sent to the vocabulary service",
    )
    analyze.add_argument("--input", required=True)
    for action in (search, analyze):
        action.add_argument(
            "--method",
            dest="match_method",
            choices=("exact", "normalized-levenshtein"),
            default="normalized-levenshtein",
            help="Label matching method; not semantic confidence",
        )
        action.add_argument(
            "--config",
            default="connections.yaml",
            help="Connection configuration (default: connections.yaml)",
        )
        action.add_argument(
            "--connection",
            default="semantics",
            help="Named semantics connection (default: semantics)",
        )
        action.add_argument("--json", action="store_true", help="Print JSON to stdout")
        action.add_argument("--output", help="Write JSON report without overwriting")
    export = actions.add_parser(
        "export", help="Export reviewed mappings and ODPS 4.3 development snippet"
    )
    export.add_argument("--report", required=True)
    export.add_argument("--decisions", required=True)
    export.add_argument("--artifact", required=True)
    export.add_argument("--snippet", required=True)


def handle_semantics_command(args):
    """Load the installed plugin only when its command is invoked."""
    try:
        plugin = importlib.import_module("open_data_products_semantics.cli")
    except ModuleNotFoundError as exc:
        if exc.name != "open_data_products_semantics":
            print(
                "Semantics plugin dependency is missing: " + str(exc.name),
                file=sys.stderr,
            )
        else:
            print(
                "Semantics plugin is not installed. Install the local distribution with: python -m pip install ./plugins/semantics",
                file=sys.stderr,
            )
        return 1
    if getattr(plugin, "API_VERSION", None) != 1:
        print(
            "Incompatible semantics plugin: SDK requires command API version 1.",
            file=sys.stderr,
        )
        return 1
    return plugin.run(args)
