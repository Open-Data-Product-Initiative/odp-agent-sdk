"""Inspect optional SDK dependency availability without installing software."""

import configparser
from importlib import metadata, util
import re
import shutil
import sys

from .cli_core import color_status

_EXTENSIONS = (
    (
        "semantics",
        "Vocabulary search and payload semantics",
        "open-data-products-semantics",
    ),
    ("keyring", "System credential-store backend", "keyring"),
    ("aws", "AWS DataZone discovery", "open-data-products-aws"),
    ("openmetadata", "OpenMetadata integration", "open-data-products-openmetadata"),
    ("jira", "Jira Cloud integration", "open-data-products-jira"),
    ("databricks", "Databricks integrations", "open-data-products-databricks"),
    ("mcp", "Modern MCP protocol transport (Python 3.11+)", "mcp"),
    ("contracts", "Data Contract CLI validation and export", "datacontract-cli"),
    ("measurements", "Token-count measurement", "tiktoken"),
    ("email", "Outlook .msg document intake", "extract-msg"),
    ("llama-cpp", "Embedded llama.cpp model provider", "llama-cpp-python"),
    ("dev", "Development and testing tools", None),
)

_PLUGIN_SETUP_GROUP = "open_data_products.config_setup"


def register_cli_roots(subparsers):
    """List installed CLI roots without importing their plugins."""
    group = "open_data_products.cli.v1"
    entries = metadata.entry_points()
    candidates = (
        entries.select(group=group)
        if hasattr(entries, "select")
        else entries.get(group, ())
    )
    roots = {}
    for entry in candidates:
        if not isinstance(entry.name, str) or not re.fullmatch(
            r"[a-z][a-z0-9-]{0,79}", entry.name
        ):
            continue
        if entry.name in subparsers.choices:
            continue
        roots.setdefault(entry.name, []).append(entry)
    for name in sorted(roots):
        subparsers.add_parser(
            name, help="Commands provided by an installed SDK extension"
        )
    return roots


def discover_setup_plugins():
    """Find installed plugin setup entry points without importing plugin code."""
    found = []
    for dist in metadata.distributions():
        try:
            distribution = dist.metadata.get("Name", "")
            version = dist.version
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", distribution):
                continue
            if not isinstance(version, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._+!-]{0,79}", version
            ):
                continue
            for entry in dist.entry_points:
                if entry.group != _PLUGIN_SETUP_GROUP:
                    continue
                # Entry point names are displayed in the terminal and in JSON.
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", entry.name):
                    continue
                found.append((entry.name, distribution, version, entry))
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            configparser.Error,
        ):
            continue
    return sorted(found, key=lambda item: (item[0].lower(), item[1].lower(), item[2]))


def setup_plugin_descriptions(plugins):
    """Describe discovered entry points without importing their implementations."""
    return [
        {"name": name, "distribution": distribution, "version": version}
        for name, distribution, version, _ in plugins
    ]


def _distribution_version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _contract_module_present():
    try:
        return util.find_spec("datacontract") is not None
    except (ImportError, ValueError, AttributeError):
        return False


def extension_status():
    """Report optional dependency detection and installation guidance."""
    results = []
    for extra, description, distribution in _EXTENSIONS:
        version = _distribution_version(distribution) if distribution else None
        executable = (
            bool(shutil.which("datacontract")) if extra == "contracts" else False
        )
        module = _contract_module_present() if extra == "contracts" else False
        detected = bool(version or executable or module)
        if extra == "databricks":
            detected = bool(version and _distribution_version("databricks-sdk"))
        if extra == "aws":
            detected = bool(version and _distribution_version("boto3"))
        if extra == "mcp" and version:
            try:
                detected = int(version.split(".")[0]) >= 2
            except ValueError:
                detected = False
        supported = (
            not (extra == "contracts" and sys.version_info >= (3, 13))
            and not (extra == "measurements" and sys.version_info < (3, 9))
            and not (extra == "mcp" and sys.version_info < (3, 11))
        )
        if extra == "dev":
            status = "not verifiable"
        elif detected:
            status = "detected"
        elif not supported:
            status = "not supported by this Python version"
        else:
            status = "not detected"
        note = "Dependency detection does not verify import, compatibility or connectivity."
        if extra == "databricks":
            note += (
                " Both the Databricks integration and SDK distributions are required."
            )
        if extra == "dev":
            note = (
                "The complete development toolchain and its versions are not checked."
            )
        elif extra == "contracts" and executable and not (version or module):
            note = "An external datacontract command was detected; its version and compatibility were not tested."
        if not supported and extra == "contracts":
            note += " The packaged extra installs datacontract-cli only on Python below 3.13; an existing external command may still be usable."
        elif not supported and extra == "mcp":
            note += " Modern MCP requires Python 3.11 or later."
        elif not supported:
            note += " The packaged extra installs tiktoken only on Python 3.9 or later."
        elif extra == "mcp" and version and not detected:
            note += " MCP SDK 2 or later is required for the modern transport."
        item = {
            "name": extra,
            "purpose": description,
            "status": status,
            "install": "python -m pip install 'open-data-products[" + extra + "]'",
            "note": note,
        }
        if extra == "semantics":
            item["install"] = "python -m pip install git+https://github.com/Open-Data-Product-Initiative/open-semantics.git"
        if version:
            item["distribution_version"] = version
        results.append(item)
    return results


def print_extensions(*, as_json=False):
    """Display optional extension status and installation commands."""
    import json

    items = extension_status()
    plugins = setup_plugin_descriptions(discover_setup_plugins())
    from . import plugin_contract

    declarations = plugin_contract.discover_plugins()
    from ._plugin_metrics import report_detected_plugins

    report_detected_plugins(declarations)
    if as_json:
        print(
            json.dumps(
                {
                    "extensions": items,
                    "setup_plugins": plugins,
                    "plugins": declarations,
                },
                indent=2,
            )
        )
    else:
        print("Optional extensions (local detection only; no installation):")
        for item in items:
            print(
                "  "
                + item["name"]
                + ": "
                + color_status(
                    item["status"],
                    "passed" if item["status"] == "detected" else "warning",
                )
                + " — "
                + item["purpose"]
            )
            if item.get("distribution_version"):
                print(
                    "    Detected distribution version: " + item["distribution_version"]
                )
            print("    " + item["note"])
            print("    Install: " + item["install"])
        print("Installed plugin setup options (metadata only):")
        if not plugins:
            print("  None detected.")
        for plugin in plugins:
            print(
                "  "
                + plugin["name"]
                + " — "
                + plugin["distribution"]
                + " "
                + plugin["version"]
            )
        print("  Configure: open-data-products config setup")
        print("Installed plugin capabilities (declared metadata only):")
        if not declarations:
            print("  None detected.")
        for declaration in declarations:
            print("  " + declaration["id"] + ": " + declaration["status"])
            for capability in declaration.get("capabilities", []):
                print("    " + capability["id"] + " — " + capability["description"])
    return 0
