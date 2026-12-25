"""Command bridge for the optional semantics distribution."""

import importlib
import sys

_METHODS = ("exact", "normalized-levenshtein", "jaro-winkler", "jaccard", "mixed")

_FORMATS = (
    "text/turtle",
    "application/rdf+xml",
    "application/ld+json",
    "application/n-triples",
    "application/trig",
    "application/n-quads",
    "application/json",
    "application/yaml",
)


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
    context = actions.add_parser(
        "context", help="Build reusable LLM context from source documents"
    )
    context.add_argument(
        "--source-dir",
        required=True,
        help="Folder whose supported documents are sent to the configured model, including subfolders",
    )
    context.add_argument("--output", required=True, help="Write derived context JSON")
    context.add_argument("--llm-config", default="generation.config.yaml")
    analyze = actions.add_parser(
        "analyze",
        help="Analyze a JSON sample; field names are sent to the vocabulary service",
    )
    analyze.add_argument(
        "--payload",
        dest="input",
        required=True,
        help="Example JSON payload",
    )
    analyze.add_argument("--product", help="ODPS 4.3 development product to update")
    analyze.add_argument(
        "--odps-output", help="Write the updated product as a new file"
    )
    analyze.add_argument(
        "--placement",
        choices=("inline", "external"),
        default="inline",
        help="Write payload semantics inline or in a separate document",
    )
    analyze.add_argument(
        "--format",
        choices=_FORMATS,
        default="application/json",
        help="ODPS semantic document media type",
    )
    analyze.add_argument("--artifact", help="External semantic document output path")
    analyze.add_argument(
        "--output",
        required=True,
        help="Assessment report JSON path; the semantic document is written alongside it",
    )
    analyze.add_argument(
        "--search-time-limit",
        type=int,
        default=None,
        help="Override connection search time limit in seconds (default: unlimited)",
    )
    analyze.add_argument(
        "--language",
        default="en",
        help="Language tag for exact preferred labels (default: en)",
    )
    analyze.add_argument(
        "--llm",
        action="store_true",
        help="Use professional-semantics for LLM-assisted vocabulary search and assessment",
    )
    analyze.add_argument(
        "--context",
        help="Data product domain and purpose, sent to the configured model",
    )
    analyze.add_argument(
        "--derived-context", help="Source-backed context JSON from semantics context"
    )
    analyze.add_argument(
        "--llm-config",
        default="generation.config.yaml",
        help="SDK generation provider configuration",
    )
    for action in (search, analyze):
        modes = action.add_mutually_exclusive_group()
        modes.add_argument(
            "--no-cache", action="store_true", help="Bypass the persistent cache"
        )
        modes.add_argument(
            "--refresh", action="store_true", help="Fetch fresh vocabulary results"
        )
        modes.add_argument(
            "--offline", action="store_true", help="Use only unexpired cached results"
        )
        action.add_argument(
            "--cache-workspace",
            default=".",
            help="Workspace containing storage configuration",
        )
        action.add_argument(
            "--cache-ttl",
            type=int,
            default=None,
            help="Positive result TTL in seconds (default: 604800)",
        )
        action.add_argument(
            "--cache-empty-ttl",
            type=int,
            default=None,
            help="Empty result TTL in seconds (default: 3600)",
        )
        action.add_argument(
            "--method",
            dest="match_method",
            choices=_METHODS,
            default="normalized-levenshtein",
            help="Label matching method; jaro-winkler, jaccard and mixed require professional-semantics",
        )
        action.add_argument(
            "--config",
            default="connections.yaml",
            help="Connection configuration (default: connections.yaml)",
        )
        action.add_argument(
            "--connection",
            default=None,
            help="Named plugin connection (or legacy profile if plugin connections are absent)",
        )
        action.add_argument("--json", action="store_true", help="Print JSON to stdout")
        if action is search:
            action.add_argument(
                "--output", help="Write JSON report without overwriting"
            )
    config = actions.add_parser("config", help="Configure plugin-owned connections")
    config_actions = config.add_subparsers(dest="config_action", required=True)
    setup = config_actions.add_parser(
        "setup", help="Create or edit a plugin connection"
    )
    setup.add_argument("--cache-workspace", default=".")
    setup.add_argument("--connection")
    show = config_actions.add_parser("show", help="Show plugin-owned connection status")
    show.add_argument("--cache-workspace", default=".")
    show.add_argument("--json", action="store_true")
    test = config_actions.add_parser(
        "test", help="Test configured vocabulary endpoints"
    )
    test.add_argument("--cache-workspace", default=".")
    test.add_argument(
        "--config",
        default="connections.yaml",
        help="SDK storage or legacy connection file",
    )
    test.add_argument("--connection", help="Named Semantics profile")
    test.add_argument(
        "--term", default="test", help="Test term sent to configured services"
    )
    test.add_argument("--language", default="en", help="Language for the exact search")
    test.add_argument("--json", action="store_true")
    migrate = config_actions.add_parser(
        "migrate", help="Copy a legacy connection to the plugin"
    )
    migrate.add_argument("--cache-workspace", default=".")
    migrate.add_argument(
        "--config", default="connections.yaml", help="Legacy SDK connection file"
    )
    migrate.add_argument("--connection", help="Legacy Semantics profile name")
    cache = actions.add_parser("cache", help="Manage the persistent vocabulary cache")
    cache_actions = cache.add_subparsers(dest="cache_action", required=True)
    clear = cache_actions.add_parser("clear", help="Clear vocabulary search results")
    clear.add_argument("--cache-workspace", default=".")
    clear.add_argument(
        "--config", default="connections.yaml", help="Connection configuration file"
    )
    export = actions.add_parser(
        "export", help="Export reviewed mappings and ODPS 4.3 development snippet"
    )
    for action in (analyze, export):
        action.add_argument(
            "--payload-schema",
            help="Local JSON Schema with dataset and field description annotations",
        )
    export.add_argument(
        "--json-layout",
        choices=("fields", "detailed"),
        default="fields",
        help="JSON export layout (default: concise field meanings)",
    )
    export.add_argument("--report", required=True)
    export.add_argument(
        "--decisions",
        help="Optional explicit review decisions; omitted selects available suggestions automatically",
    )
    export.add_argument(
        "--placement",
        choices=("inline", "external"),
        default="external",
        help="Embed semantic JSON or reference a separate file",
    )
    export.add_argument(
        "--format",
        choices=_FORMATS,
        default="application/json",
        help="ODPS semantic document media type",
    )
    export.add_argument(
        "--artifact",
        help="Semantic document output path, required with --placement external",
    )
    export.add_argument("--snippet", required=True)
    export.add_argument(
        "--product",
        help="Existing ODPS 4.3 development document; write a new updated copy to --snippet",
    )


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
                "Semantics plugin is not installed. Install Open Semantics with: python -m pip install git+https://github.com/Open-Data-Product-Initiative/open-semantics.git",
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
