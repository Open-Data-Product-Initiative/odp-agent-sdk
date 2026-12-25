"""Guided local configuration and secret-free status reporting."""

import getpass
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import urlsplit, urlunsplit

import yaml

from .cli_core import color_status
from .configuration import (
    parse_configuration_mapping as _mapping,
    read_configuration_file as _read,
    write_configuration_file as _write,
)
from ._guided_handoff import _load_env_file, _resolve_discovery_profile
from .generation import BUILT_IN_PROVIDERS, resolve_generation_settings
from .integrations.adapter import open_integration
from .integrations.jira import JiraCloudAdapter, JiraConnection, load_jira_connection


def require_llm_configuration(
    config_path=None, env_file=None, *, provider=None, check_credentials=False
):
    """Require user-owned LLM settings before CLI generation."""
    path = Path(config_path or "generation.config.yaml").expanduser()
    if not path.is_file():
        raise ValueError(
            "LLM configuration is required. Run 'open-data-products config setup' "
            "in this project directory or pass an existing generation config with --config."
        )
    environment = Path(env_file or ".env").expanduser()
    if env_file or environment.exists() or environment.is_symlink():
        _load_env_file(str(environment))
    if check_credentials:
        settings = resolve_generation_settings(config_path=str(path), provider=provider)
        key = settings.api_key_env
        if key and not os.environ.get(key):
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                raise ValueError(
                    "LLM credential "
                    + key
                    + " is missing. Run 'open-data-products config credentials set --name "
                    + key
                    + "'."
                )
            raise ValueError(
                "LLM credential reference is invalid. Run 'open-data-products config setup'."
            )
    return str(path)


def _prompt(label, default=None):
    value = input(label + (" [" + default + "]" if default else "") + ": ").strip()
    value = value or default
    if not value or "\n" in value or "\r" in value:
        raise ValueError(label + " is required")
    return value


def _secret(label):
    value = getpass.getpass(label + " (leave blank to keep existing): ")
    if "\n" in value or "\r" in value:
        raise ValueError("Credentials cannot contain newlines")
    return value


def _provider_url(value):
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        raise ValueError("Invalid provider URL") from None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or any(c.isspace() or ord(c) < 32 for c in value)
        or (
            parts.scheme == "http"
            and parts.hostname not in ("localhost", "127.0.0.1", "::1")
        )
    ):
        raise ValueError(
            "Provider URL must use HTTPS, except for localhost; credentials and query strings are not allowed"
        )
    return value


def _origin(value):
    """Return an endpoint origin without credential-bearing URL components."""
    try:
        parts = urlsplit(value or "")
        hostname = parts.hostname
        port = parts.port
        if parts.scheme not in ("http", "https") or not hostname:
            return None
        host = "[" + hostname + "]" if ":" in hostname else hostname
        return urlunsplit(
            (parts.scheme, host + ((":" + str(port)) if port else ""), "", "", "")
        )
    except (TypeError, ValueError):
        return None


def _test_failure(exc):
    """Report a safe status code without exposing remote error bodies."""
    status = getattr(exc, "status", None) or getattr(exc, "code", None)
    if not isinstance(status, int):
        match = re.search(r"\bHTTP\s+([1-5][0-9]{2})\b", str(exc))
        status = int(match.group(1)) if match else None
    if isinstance(status, int) and 100 <= status <= 599:
        return (
            "failed (HTTP " + str(status) + "); inspect configuration and credentials"
        )
    return "failed; inspect configuration and credentials"


def _record_test_failure(result, scope, status, *, credential=None, llm=False):
    if (
        "HTTP 401" in status
        and credential
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", credential)
    ):
        step = {
            "scope": scope,
            "reason": "authentication failed (HTTP 401)",
            "command": "open-data-products config credentials set --name " + credential,
        }
    else:
        reason = (
            "access denied; verify permissions"
            if "HTTP 403" in status
            else (
                "rate limit or quota; check provider usage"
                if "HTTP 429" in status
                else "connection test failed; verify endpoint and network"
            )
        )
        step = {
            "scope": scope,
            "reason": reason,
            "command": (
                "open-data-products config test"
                if llm
                else "open-data-products config status --test"
            ),
        }
    if step not in result["next_steps"]:
        result["next_steps"].append(step)


def _profile_env(prefix, name, suffix, default_name):
    if name == default_name:
        return prefix + "_" + suffix
    identifier = re.sub(r"[^A-Za-z0-9_]", "_", name).upper()
    return prefix + "_" + identifier + "_" + suffix


def _connection_mode(profile, action):
    if action == "add":
        mode = _prompt("Access mode (read-only or read-write)", "read-write")
    elif action == "edit":
        mode = input("Access mode (read-only/read-write; blank to keep): ").strip()
        if not mode:
            return
    else:
        return
    if mode not in ("read-only", "read-write"):
        raise ValueError("Access mode must be read-only or read-write")
    profile["read_only"] = mode == "read-only"


def _lookup_label(value):
    return "".join(
        " " if unicodedata.category(char) in {"Cc", "Cf"} else char for char in value
    )[:100]


def _choose_jira_option(label, options, identifier):
    if not options:
        print("No selectable " + label + " returned; enter it manually.")
        return None
    for index, item in enumerate(options, 1):
        print(
            "  "
            + str(index)
            + ". "
            + item[identifier]
            + " — "
            + _lookup_label(item["name"])
        )
    selected = input(
        "Choose " + label + " number, or press Enter for manual entry: "
    ).strip()
    if not selected:
        return None
    if (
        not selected.isascii()
        or not selected.isdigit()
        or not 1 <= int(selected) <= len(options)
    ):
        print("Selection not recognised; enter it manually.")
        return None
    return options[int(selected) - 1][identifier]


def _discover_jira_setup(name, profile, values, env_path):
    """Offer bounded read-only Jira discovery without storing credentials."""
    saved = dict(os.environ)
    project = None
    try:
        if env_path.exists():
            _load_env_file(str(env_path))
        auth = profile["auth"]
        if any(
            variable in saved and variable in values
            for variable in (auth["email_env"], auth["token_env"])
        ):
            print(
                "Existing process environment credentials take precedence over newly entered values during lookup."
            )
        for variable in (auth["email_env"], auth["token_env"]):
            if variable not in saved and variable in values:
                os.environ[variable] = values[variable]
        if not os.environ.get(auth["email_env"]) or not os.environ.get(
            auth["token_env"]
        ):
            print(
                "Jira credentials are not available for discovery; enter project and issue type manually."
            )
            return None, None
        answer = (
            input(
                "Find Jira projects and issue types now using read-only requests? [Y/n]: "
            )
            .strip()
            .lower()
        )
        if answer not in ("", "y", "yes"):
            return None, None
        http = profile.get("http", {})
        connection = JiraConnection(
            name=name,
            base_url=profile["base_url"],
            email_env=auth["email_env"],
            token_env=auth["token_env"],
            read_only=profile.get("read_only", True),
            timeout_seconds=http.get("timeout_seconds", 30),
        )
        adapter = JiraCloudAdapter(connection)
        listing = adapter.list_setup_projects()
        if listing["truncated"]:
            print(
                "Showing the first 50 projects; use manual entry if yours is not listed."
            )
        project = _choose_jira_option("project", listing["projects"], "key")
        if not project:
            return None, None
        types = adapter.list_setup_issue_types(project)
        if types["truncated"]:
            print(
                "Showing the first 50 issue types; use manual entry if yours is not listed."
            )
        issue = _choose_jira_option("standalone issue type", types["issue_types"], "id")
        print(
            "Selection does not guarantee issue creation; Jira delivery checks required fields and permissions."
        )
        return project, issue
    except Exception as exc:
        print(
            "Jira lookup unavailable ("
            + _test_failure(exc)
            + "); enter remaining values manually."
        )
        return project, None
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _env_update(original, values):
    text = original.decode("utf-8") if original else ""
    lines = text.splitlines(keepends=True)
    keys = set(values)
    kept = []
    for line in lines:
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if not match or match.group(1) not in keys:
            kept.append(line)
    out = "".join(kept)
    if out and not out.endswith("\n"):
        out += "\n"
    for name, value in values.items():
        out += name + "=" + shlex.quote(value) + "\n"
    return out.encode("utf-8")


def _ignored_env():
    try:
        return (
            subprocess.run(
                ["git", "check-ignore", "-q", "--", ".env"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            ).returncode
            == 0
        )
    except OSError:
        return False


def _print_setup_overview(title="Current settings (local checks only):"):
    """Show existing local settings without contacting services or revealing secrets."""
    print(title)
    try:
        status = config_status()
    except Exception:
        print(
            "  Some settings cannot be read. Check generation.config.yaml, connections.yaml and .env."
        )
        return
    organization = status["organization"]
    print(
        "  Organization: "
        + organization.get("status", "unknown")
        + ("; " + organization["legalName"] if organization.get("legalName") else "")
    )
    print("    Change: open-data-products config organization edit")
    generation = status["generation"]
    if generation.get("status") == "configured":
        print(
            "  LLM: "
            + generation["provider"]
            + " / "
            + generation["model"]
            + "; credential "
            + generation["credential"]
        )
        if generation.get("dependency"):
            print("    Optional dependency: " + generation["dependency"])
    else:
        print("  LLM: " + generation.get("status", "unknown"))
    for platform, label in (
        ("openmetadata", "OpenMetadata"),
        ("datahub", "DataHub"),
        ("jira_cloud", "Jira"),
        ("databricks", "Databricks Ontos"),
        ("aws", "AWS"),
        ("semantics", "Semantics"),
    ):
        connections = [
            item for item in status["connections"] if item.get("platform") == platform
        ]
        if not connections:
            print("  " + label + ": not configured (optional)")
        for item in connections:
            print(
                "  "
                + label
                + ": "
                + str(item.get("name"))
                + "; "
                + item.get("status", "unknown")
                + (
                    "; credential " + item["credential"]
                    if item.get("credential")
                    else ""
                )
            )
    print("  Optional extensions: open-data-products config extensions list")
    return status


def _print_setting_section(kind):
    """Show the selected settings and safe commands for changing them."""
    labels = {
        "llm": "LLM",
        "openmetadata": "OpenMetadata",
        "datahub": "DataHub",
        "jira_cloud": "Jira",
    }
    print("\nCurrent " + labels[kind] + " settings (local checks only):")
    try:
        status = config_status()
    except Exception:
        print("  Settings cannot be read; check the project configuration files.")
        return
    if kind == "llm":
        item = status["generation"]
        if item.get("status") == "configured":
            print("  Provider: " + item["provider"] + "; model: " + item["model"])
            if item.get("endpoint_origin"):
                print("  Endpoint origin: " + item["endpoint_origin"])
            print("  Credential: " + item["credential"] + " (value hidden)")
            if item.get("dependency"):
                print("  Optional dependency: " + item["dependency"])
            variable = item.get("credential_variable")
            if variable and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
                print(
                    "  Change credential: open-data-products config credentials set --name "
                    + variable
                )
        else:
            print("  " + item.get("status", "unknown"))
        print("  List: open-data-products config llm list")
        print("  Add: open-data-products config llm add")
        print("  Select: open-data-products config llm use --name PROVIDER")
        print(
            "  Edit model or endpoint: open-data-products config llm edit --name PROVIDER"
        )
        return
    entries = [item for item in status["connections"] if item.get("platform") == kind]
    if not entries:
        print("  Not configured (optional)")
    for item in entries:
        name = str(item.get("name", ""))
        print(
            "  "
            + name
            + ": "
            + item.get("status", "unknown")
            + ("; " + item["mode"] if item.get("mode") else "")
            + ("; credential " + item["credential"] if item.get("credential") else "")
        )
        if item.get("endpoint_origin"):
            print("    Endpoint origin: " + item["endpoint_origin"])
        if kind == "jira_cloud":
            print(
                "    Project: "
                + item.get("project_key", item.get("project", "missing"))
                + "; issue type ID: "
                + item.get("issue_type_id", item.get("issue_type", "missing"))
            )
        print(
            "    Change connection: open-data-products config connections edit --name "
            + shlex.quote(name)
        )
        variables = item.get("credential_variables", [])
        if item.get("credential_variable"):
            variables = [item["credential_variable"]]
        elif item.get("credential") in (
            "not checked (Keychain)",
            "not checked (keyring)",
        ):
            print("    Change credential using your configured credential store.")
        for variable in variables:
            if isinstance(variable, str) and re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_]*", variable
            ):
                print(
                    "    Change credential: open-data-products config credentials set --name "
                    + variable
                )
    print("  List: open-data-products config connections list")
    print("  Add: open-data-products config connections add")


def run_setup(
    *, llm_only=False, llm_edit_name=None, connection_action=None, connection_name=None
):
    """Review and save selected local configuration interactively."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Configuration setup requires an interactive terminal")
    metadata_platform = "openmetadata"
    if llm_only or llm_edit_name:
        choice = "1"
    elif connection_action == "add":
        print(
            "Connection type: 1) OpenMetadata  2) Jira Cloud  3) Databricks Ontos  4) AWS  5) DataHub  6) Unity Catalog  7) Databricks Marketplace  8) Semantics"
        )
        from .plugins import list_connection_providers

        providers = list_connection_providers()
        for index, platform in enumerate(providers, start=9):
            print("  " + str(index) + ") " + platform + " (installed provider)")
        selected = _prompt("Selection")
        if selected.isdigit() and 9 <= int(selected) < 9 + len(providers):
            return _setup_plugin_connection(providers[int(selected) - 9])
        if selected == "8":
            return _setup_semantics_connection()
        if selected in ("6", "7"):
            return _setup_databricks_workspace(
                "unity-catalog" if selected == "6" else "marketplace"
            )
        if selected == "4":
            return _setup_aws_connection()
        if selected == "3":
            return _setup_ontos_connection()
        if selected not in ("1", "2", "5"):
            raise ValueError("Choose a listed connection type")
        metadata_platform = "datahub" if selected == "5" else "openmetadata"
        choice = "3" if selected == "2" else "2"
    elif connection_action == "edit":
        root = _mapping(_read(Path("connections.yaml")), "connection configuration")
        entries = root.get("connections")
        entry = entries.get(connection_name) if isinstance(entries, dict) else None
        platform = entry.get("platform") if isinstance(entry, dict) else None
        if entry is None:
            from ._optional_extensions import discover_setup_plugins

            owners = []
            for _, _, _, setup_entry in discover_setup_plugins():
                try:
                    setup = setup_entry.load()
                    owns = getattr(setup, "owns_connection", None)
                    if (
                        callable(owns)
                        and owns(connection_name)
                        and all(existing is not setup for existing in owners)
                    ):
                        owners.append(setup)
                except (ImportError, ValueError, OSError):
                    raise ValueError(
                        "Cannot inspect plugin-owned connection settings"
                    ) from None
            if len(owners) > 1:
                raise ValueError("Connection name belongs to multiple plugins")
            if owners:
                return owners[0](connection_name)
        if platform == "semantics":
            return _setup_semantics_connection(connection_name)
        if platform == "aws":
            return _setup_aws_connection(connection_name)
        if platform == "databricks" and entry.get("service") == "ontos":
            return _setup_ontos_connection(connection_name)
        if platform == "databricks" and entry.get("service") in (
            "unity-catalog",
            "marketplace",
        ):
            return _setup_databricks_workspace(entry["service"], connection_name)
        if platform not in ("openmetadata", "datahub", "jira_cloud"):
            from .plugins import list_connection_providers

            if platform in list_connection_providers():
                return _setup_plugin_connection(platform, connection_name)
            raise ValueError(
                "Connection is missing or its platform is not supported for editing"
            )
        metadata_platform = "datahub" if platform == "datahub" else "openmetadata"
        choice = "3" if platform == "jira_cloud" else "2"
    else:
        from ._optional_extensions import discover_setup_plugins

        _print_setup_overview()
        setup_plugins = discover_setup_plugins()
        print("Start from a goal: 6) Get to a first result (recommended)")
        print(
            "Configure: 1) LLM provider  2) OpenMetadata  3) Jira  4) LLM, OpenMetadata and Jira  5) Organization  8) Databricks Ontos  9) Optional extensions"
        )
        if setup_plugins:
            print("Installed plugin setup (runs selected plugin code):")
            for index, (name, distribution, version, _) in enumerate(setup_plugins, 10):
                print(
                    "  "
                    + str(index)
                    + ") "
                    + name
                    + " ("
                    + distribution
                    + " "
                    + version
                    + ")"
                )
        choice = _prompt("Selection")
        plugin_index = (
            int(choice) - 10 if choice.isascii() and choice.isdecimal() else -1
        )
        if 0 <= plugin_index < len(setup_plugins):
            name, _, _, entry = setup_plugins[plugin_index]
            try:
                handler = entry.load()
                if not callable(handler):
                    raise TypeError("entry point is not callable")
                result = handler()
                if result is None:
                    return 0
                if type(result) is not int:
                    raise TypeError("setup handler must return an integer or None")
                return result
            except Exception as exc:
                raise ValueError(
                    "Plugin setup '"
                    + name
                    + "' failed ("
                    + type(exc).__name__
                    + "). Check the plugin's installation and setup documentation."
                ) from None
        if choice == "8":
            return _setup_ontos_connection()
        if choice == "9":
            from ._optional_extensions import print_extensions

            return print_extensions()
        if choice == "6":
            print("Choose a first result:")
            print("  1) Generate an ODPS product from a business document (LLM)")
            print("  2) Generate an ODPS product from an ODCS contract (offline)")
            print(
                "  3) Prepare a handover and deliver to Jira (LLM and Jira; metadata optional)"
            )
            goal = _prompt("Selection")
            if goal == "2":
                print(
                    "No LLM or platform setup is required. Optional organization defaults: open-data-products config organization edit"
                )
                print(
                    "Next: open-data-products product wrap-contract --input contract.yaml --output product.yaml"
                )
                return 0
            if goal == "1":
                print(
                    "Configure the LLM now. Organization and platform connections are optional."
                )
                choice = "1"
            elif goal == "3":
                print(
                    "Configure the LLM and Jira connection. OpenMetadata discovery is optional."
                )
                choice = "7"
            else:
                raise ValueError("Choose a first result: 1, 2 or 3")
    if choice == "5":
        from ._organization import edit_organization

        return edit_organization()
    if choice not in ("1", "2", "3", "4", "7"):
        raise ValueError("Choose a listed setup option")
    llm, metadata, jira = (
        choice in ("1", "4", "7"),
        choice in ("2", "4"),
        choice in ("3", "4", "7"),
    )
    generation, connections, env = (
        Path("generation.config.yaml"),
        Path("connections.yaml"),
        Path(".env"),
    )
    original = {
        generation: _read(generation) if llm else b"",
        connections: _read(connections) if metadata or jira else b"",
        env: _read(env),
    }
    gen = _mapping(original[generation], "generation configuration") if llm else {}
    conn = (
        _mapping(original[connections], "connection configuration")
        if metadata or jira
        else {}
    )
    if metadata or jira:
        if conn and (
            conn.get("version") != 1 or not isinstance(conn.get("connections"), dict)
        ):
            raise ValueError("Existing connection configuration is invalid")
        conn.setdefault("version", 1)
        conn.setdefault("connections", {})
    values = {}
    changed = []
    metadata_name = None
    jira_name = None
    review = []
    if llm:
        _print_setting_section("llm")
        providers = gen.setdefault("providers", {})
        if not isinstance(providers, dict):
            raise ValueError("Existing providers must be a mapping")
        print("Built-in providers: " + ", ".join(sorted(BUILT_IN_PROVIDERS)))
        if providers:
            print("Configured providers: " + ", ".join(sorted(providers)))
        print(
            "Enter an existing provider name, or a new name to add a custom provider."
        )
        provider = llm_edit_name or _prompt(
            "Provider", str(gen.get("provider") or "ollama")
        )
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", provider):
            raise ValueError("Invalid provider name")
        existing = providers.get(provider)
        if (
            llm_edit_name
            and existing is None
            and provider == (gen.get("provider") or "ollama")
            and provider in BUILT_IN_PROVIDERS
        ):
            existing = dict(BUILT_IN_PROVIDERS[provider])
        if llm_edit_name and not isinstance(existing, dict):
            raise ValueError("Provider is not configured; use config llm add first")
        if llm_only and provider in providers:
            raise ValueError("Provider already exists; use config llm use to select it")
        new_custom = existing is None and provider not in BUILT_IN_PROVIDERS
        if existing is not None and not isinstance(existing, dict):
            raise ValueError("Existing provider must be a mapping")
        if existing is not None:
            profile = dict(existing)
        elif provider in BUILT_IN_PROVIDERS:
            profile = dict(BUILT_IN_PROVIDERS[provider])
        else:
            provider_type = _prompt(
                "Provider type (openai, openai-chat, anthropic, ollama, llama-cpp)",
                "openai-chat",
            )
            if provider_type not in (
                "openai",
                "openai-chat",
                "anthropic",
                "ollama",
                "llama-cpp",
            ):
                raise ValueError("Unsupported provider type")
            profile = {"type": provider_type}
            if provider_type != "llama-cpp":
                profile["baseUrl"] = _provider_url(_prompt("Provider base URL"))
            if provider_type in ("openai", "anthropic"):
                default_key = (
                    re.sub(r"[^A-Za-z0-9_]", "_", provider).upper() + "_API_KEY"
                )
                if default_key[0].isdigit():
                    default_key = "PROVIDER_" + default_key
                profile["apiKeyEnv"] = _prompt(
                    "API key environment variable", default_key
                )
            elif provider_type == "openai-chat":
                key = input(
                    "API key environment variable (optional; blank for none): "
                ).strip()
                if key:
                    profile["apiKeyEnv"] = key
            review.append(
                "Custom provider type: "
                + provider_type
                + ("; URL: " + profile["baseUrl"] if "baseUrl" in profile else "")
            )
        if llm_edit_name:
            print(
                "Editing provider: "
                + provider
                + "; current model: "
                + _lookup_label(str(profile.get("model") or "not specified"))
            )
            current_origin = _origin(profile.get("baseUrl"))
            if current_origin:
                print(
                    "Current endpoint origin: " + current_origin + " (URL path omitted)"
                )
        if llm_edit_name and profile.get("type") != "llama-cpp":
            endpoint = input("Provider base URL (blank to keep current): ").strip()
            if endpoint:
                profile["baseUrl"] = _provider_url(endpoint)
                review.append("Provider endpoint: " + profile["baseUrl"])
        model = _prompt(
            "Model",
            None if new_custom else str(profile.get("model") or gen.get("model") or ""),
        )
        profile["model"] = model
        if profile.get("type") == "llama-cpp":
            profile["modelPath"] = _prompt(
                "Local model file path", str(profile.get("modelPath") or "")
            )
        providers[provider] = profile
        if not llm_only and not llm_edit_name:
            gen["provider"] = provider
        review.append("LLM provider: " + provider + "; model: " + model)
        if llm_only or llm_edit_name:
            review.append(
                "The active provider will not change; use config llm use to select the new provider."
            )
        key = profile.get("apiKeyEnv")
        if key:
            if not isinstance(key, str) or not re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_]*", key
            ):
                raise ValueError(
                    "Invalid provider credential environment variable name"
                )
            secret = _secret("API key for " + str(key))
            if secret:
                values[key] = secret
        changed.append(generation)
    if metadata:
        _print_setting_section(metadata_platform)
        platform_label = "DataHub" if metadata_platform == "datahub" else "OpenMetadata"
        name = (
            connection_name
            if connection_action == "edit"
            else _prompt(platform_label + " connection name", metadata_platform)
        )
        metadata_name = name
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
            raise ValueError("Invalid connection name")
        existing = conn["connections"].get(name)
        if connection_action == "add" and name in conn["connections"]:
            raise ValueError(
                "Connection already exists; use config connections edit --name NAME"
            )
        if existing is not None and (
            not isinstance(existing, dict)
            or existing.get("platform") != metadata_platform
        ):
            raise ValueError("Connection name already belongs to another platform")
        url = _prompt(
            platform_label + " base URL", existing.get("base_url") if existing else None
        )
        token_env = _profile_env(
            metadata_platform.upper(), name, "TOKEN", metadata_platform
        )
        profile = (
            dict(existing)
            if existing
            else {
                "platform": metadata_platform,
                "read_only": False,
                "auth": {
                    "type": "bearer_token",
                    "token": {"source": "env", "name": token_env},
                },
            }
        )
        profile["base_url"] = url
        _connection_mode(profile, connection_action)
        if urlsplit(url).scheme == "http" and not profile.get("http", {}).get(
            "allow_insecure_http", False
        ):
            print(
                color_status(
                    "Warning: HTTP sends the " + platform_label + " token without TLS.",
                    "warning",
                )
            )
            if input("Allow HTTP for this connection? [y/N]: ").strip().lower() not in (
                "y",
                "yes",
            ):
                raise ValueError(
                    "Use HTTPS or explicitly allow HTTP for this connection"
                )
            http = dict(profile.get("http") or {})
            http["allow_insecure_http"] = True
            profile["http"] = http
            review.append(
                platform_label
                + " transport: HTTP explicitly allowed; token is not protected by TLS"
            )
        token_config = profile.get("auth", {}).get("token", {})
        source = token_config.get("source")
        token_env = token_config.get("name") if source == "env" else None
        if source not in ("env", "keychain", "keyring") or (
            source == "env"
            and (
                not isinstance(token_env, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token_env)
            )
        ):
            raise ValueError("Invalid " + platform_label + " credential reference")
        conn["connections"][name] = profile
        conn.setdefault("default_connection", name)
        review.append(
            platform_label
            + " connection: "
            + name
            + "; URL: "
            + url
            + "; credential: "
            + (token_env or "credential store (unchanged)")
            + "; mode: "
            + ("read-only" if profile.get("read_only", True) else "read-write")
        )
        if token_env:
            secret = _secret(platform_label + " token")
            if secret:
                values[token_env] = secret
        changed.append(connections)
    if jira:
        _print_setting_section("jira_cloud")
        name = (
            connection_name
            if connection_action == "edit"
            else _prompt("Jira connection name", "jira")
        )
        jira_name = name
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
            raise ValueError("Invalid connection name")
        if metadata and name == metadata_name:
            raise ValueError(
                "Jira and OpenMetadata must use different connection names"
            )
        existing = conn["connections"].get(name)
        if connection_action == "add" and name in conn["connections"]:
            raise ValueError(
                "Connection already exists; use config connections edit --name NAME"
            )
        if existing is not None and (
            not isinstance(existing, dict) or existing.get("platform") != "jira_cloud"
        ):
            raise ValueError("Connection name already belongs to another platform")
        url = _prompt(
            "Jira Cloud site URL", existing.get("base_url") if existing else None
        )
        email_env = _profile_env("JIRA", name, "EMAIL", "jira")
        token_env = _profile_env("JIRA", name, "API_TOKEN", "jira")
        profile = (
            dict(existing)
            if existing
            else {
                "platform": "jira_cloud",
                "read_only": False,
                "auth": {
                    "type": "basic_env",
                    "email_env": email_env,
                    "token_env": token_env,
                },
            }
        )
        profile["base_url"] = url
        _connection_mode(profile, connection_action)
        auth = profile.get("auth", {})
        email_env, token_env = auth.get("email_env"), auth.get("token_env")
        if not all(
            isinstance(value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value)
            for value in (email_env, token_env)
        ):
            raise ValueError("Invalid Jira credential references")
        conn["connections"][name] = profile
        conn.setdefault("default_connection", name)
        email = _secret("Jira account email")
        token = _secret("Jira API token")
        if email:
            values[email_env] = email
        if token:
            values[token_env] = token
        found_project, found_issue_type = _discover_jira_setup(
            name, profile, values, env
        )
        if connection_action == "edit":
            project = (
                found_project
                or input("Jira project key (blank to leave unchanged): ").strip()
            )
            issue_type = (
                found_issue_type
                or input(
                    "Jira numeric issue type ID (blank to leave unchanged): "
                ).strip()
            )
        else:
            project = found_project or _prompt("Jira project key")
            issue_type = found_issue_type or _prompt("Jira numeric issue type ID")
        if issue_type and not issue_type.isdigit():
            raise ValueError("Jira issue type ID must be numeric")
        if project:
            values["JIRA_PROJECT"] = project
        if issue_type:
            values["JIRA_ISSUE_TYPE_ID"] = issue_type
        review.append(
            "Jira connection: "
            + name
            + "; URL: "
            + url
            + "; credentials: "
            + email_env
            + ", "
            + token_env
            + "; mode: "
            + ("read-only" if profile.get("read_only", True) else "read-write")
            + "; project: "
            + (project or "unchanged")
            + "; issue type ID: "
            + (issue_type or "unchanged")
        )
        review.append(
            "Jira project and issue type are shared by guided Jira delivery across connections."
        )
        if connections not in changed:
            changed.append(connections)
    if values:
        changed.append(env)
    payload = {
        generation: yaml.safe_dump(gen, sort_keys=False).encode(),
        connections: yaml.safe_dump(conn, sort_keys=False).encode(),
        env: _env_update(original[env], values),
    }
    with tempfile.TemporaryDirectory(prefix="odp-setup-validation-") as directory:
        temp = Path(directory)
        if llm:
            path = temp / "generation.config.yaml"
            path.write_bytes(payload[generation])
            resolve_generation_settings(config_path=str(path), provider=provider)
        if metadata or jira:
            path = temp / "connections.yaml"
            path.write_bytes(payload[connections])
            if metadata:
                _resolve_discovery_profile(str(path), metadata_name)
            if jira:
                load_jira_connection(path, jira_name)
    for line in review:
        print(line)
    print("Files to create or update: " + ", ".join(str(p) for p in changed))
    if values:
        print("Environment variables to update: " + ", ".join(sorted(values)))
    print(
        "Existing selected settings may be replaced; unrelated YAML values are retained. YAML comments and formatting may change."
    )
    if env in changed and not _ignored_env():
        print(
            "Warning: .env is not known to be ignored by Git. Keep it out of commits."
        )
    print(
        "Secrets are not displayed. Existing process environment values take precedence over .env."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    written = []
    try:
        for path in changed:
            _write(path, payload[path], original[path])
            written.append(str(path))
    except (OSError, ValueError):
        print("Saved before error: " + (", ".join(written) or "none"), file=sys.stderr)
        raise
    saved_status = _print_setup_overview("Setup saved (local checks only):")
    print("For details: open-data-products config show")
    if llm_only:
        print("Next: open-data-products config llm use --name " + shlex.quote(provider))
    elif llm_edit_name:
        print("Provider updated; the active provider selection is unchanged.")
    elif llm:
        if saved_status:
            for step in saved_status["next_steps"]:
                if step["scope"] == "LLM":
                    print("Before LLM generation: " + step["command"])
        print("Choose a first result:")
        print(
            "Draft a product: open-data-products generate --input BUSINESS_DOCUMENT --kind odps-product --output products/"
        )
        print(
            "Prepare a handover: open-data-products handover prepare --input BUSINESS_DOCUMENT"
        )
        print(
            "Wrap a contract without an LLM: open-data-products product wrap-contract --input CONTRACT --output PRODUCT"
        )
        print(
            "Optional check: open-data-products config test (sends a short LLM prompt; may incur cost)"
        )
    elif metadata or jira:
        print(
            "Next: open-data-products config status --test (read-only platform checks)"
        )
    return 0


def config_status(*, test=False, llm_test=False):
    """Inspect local settings and optionally test read-only connections."""
    from ._optional_extensions import extension_status

    from ._cli_settings import pretty_enabled

    result = {
        "pretty": pretty_enabled(),
        "generation": {"status": "not configured"},
        "connections": [],
        "extensions": extension_status(),
        "next_steps": [],
        "notes": [
            "Local checks only; connectivity was not tested.",
            "Generation, guided handover and platform CLI commands load .env; other workflows may require exported environment variables.",
            "Endpoint origins are shown without paths, user information or query strings.",
        ],
    }
    from ._organization import load_organization

    try:
        organization = load_organization()
        result["organization"] = (
            {
                "status": "configured",
                "legalName": organization["dataHolder"]["legalName"],
                "language": organization["language"],
                "fields": sorted(organization["dataHolder"]),
            }
            if organization
            else {"status": "not configured"}
        )
    except ValueError:
        result["organization"] = {"status": "invalid configuration"}
    if test and not llm_test:
        result["notes"][
            0
        ] = "Read-only OpenMetadata, Jira and Databricks Ontos connection checks requested; LLM connectivity was not tested."
    elif llm_test:
        result["notes"][
            0
        ] = "OpenMetadata, Jira and Databricks Ontos checks are read-only; the LLM test sends a short prompt and may incur cost."
    saved = dict(os.environ)
    try:
        if Path(".env").exists() or Path(".env").is_symlink():
            _read(Path(".env"))
            _load_env_file(".env")
        path = Path("generation.config.yaml")
        if path.exists() or path.is_symlink():
            _read(path)
            try:
                settings = resolve_generation_settings(config_path=str(path))
                key = settings.api_key_env
                result["generation"] = {
                    "status": "configured",
                    "provider": settings.provider,
                    "model": settings.model,
                    "credential": (
                        "present"
                        if key and os.environ.get(key)
                        else "missing" if key else "not required"
                    ),
                }
                if settings.provider_type == "llama-cpp":
                    extension = next(
                        e for e in result["extensions"] if e["name"] == "llama-cpp"
                    )
                    result["generation"]["dependency"] = extension["status"]
                    if extension["status"] == "not detected":
                        result["next_steps"].append(
                            {
                                "scope": "LLM",
                                "reason": "llama.cpp dependency not detected",
                                "command": extension["install"],
                            }
                        )
                if key:
                    result["generation"]["credential_variable"] = key
                    if not os.environ.get(key) and re.fullmatch(
                        r"[A-Za-z_][A-Za-z0-9_]*", key
                    ):
                        result["next_steps"].append(
                            {
                                "scope": "LLM",
                                "reason": "credential missing",
                                "command": "open-data-products config credentials set --name "
                                + key,
                            }
                        )
                origin = _origin(settings.base_url)
                if origin:
                    result["generation"]["endpoint_origin"] = origin
                if llm_test:
                    if key and not os.environ.get(key):
                        result["generation"][
                            "connectivity"
                        ] = "failed; credential missing"
                    else:
                        try:
                            from .generation import create_generation_client

                            response = create_generation_client(settings)(
                                "Reply with OK.", settings.model
                            )
                            if not isinstance(response, str) or not response.strip():
                                raise ValueError("Empty model response")
                            result["generation"]["connectivity"] = "passed"
                        except Exception as exc:
                            result["generation"]["connectivity"] = _test_failure(exc)
                            _record_test_failure(
                                result,
                                "LLM",
                                result["generation"]["connectivity"],
                                credential=key,
                                llm=True,
                            )
            except (ValueError, OSError):
                result["generation"] = {"status": "invalid configuration"}
                result["next_steps"].append(
                    {
                        "scope": "LLM",
                        "reason": "invalid configuration",
                        "command": "open-data-products config setup",
                    }
                )
        else:
            result["next_steps"].append(
                {
                    "scope": "LLM",
                    "reason": "not configured",
                    "command": "open-data-products config setup",
                }
            )
        path = Path("connections.yaml")
        if path.exists() or path.is_symlink():
            root = _mapping(_read(path), "connection configuration")
            entries = root.get("connections")
            if root.get("version") != 1 or not isinstance(entries, dict):
                raise ValueError("Invalid connection configuration")
            for name, entry in entries.items():
                if not isinstance(entry, dict):
                    result["connections"].append(
                        {"name": name, "status": "invalid configuration"}
                    )
                    continue
                platform = entry.get("platform")
                item = {
                    "name": name,
                    "platform": platform,
                    "status": "configured",
                    "default": name == root.get("default_connection"),
                }
                try:
                    if platform in ("openmetadata", "datahub"):
                        profile = _resolve_discovery_profile(str(path), name)
                        item["endpoint_origin"] = _origin(profile.base_url)
                        item["mode"] = (
                            "read-only" if profile.read_only else "read-write"
                        )
                        item["credential"] = (
                            (
                                "not checked (Keychain)"
                                if profile.token_source == "keychain"
                                else "not checked (keyring)"
                            )
                            if profile.token_source in ("keychain", "keyring")
                            else (
                                "present"
                                if os.environ.get(profile.token_env)
                                else "missing"
                            )
                        )
                        if profile.token_source == "env":
                            item["credential_variable"] = profile.token_env
                            if not os.environ.get(profile.token_env):
                                result["next_steps"].append(
                                    {
                                        "scope": name,
                                        "reason": "credential missing",
                                        "command": "open-data-products config credentials set --name "
                                        + profile.token_env,
                                    }
                                )
                        if test:
                            try:
                                with open_integration(profile) as adapter:
                                    adapter.check_connection()
                                item["connectivity"] = "passed"
                            except Exception as exc:
                                item["connectivity"] = _test_failure(exc)
                                _record_test_failure(
                                    result,
                                    name,
                                    item["connectivity"],
                                    credential=(
                                        profile.token_env
                                        if profile.token_source == "env"
                                        else None
                                    ),
                                )
                    elif platform == "semantics":
                        profile = _resolve_discovery_profile(str(path), name)
                        item["endpoint_origin"] = _origin(profile.base_url)
                        item["mode"] = "read-only"
                        item["credential"] = (
                            "not required"
                            if profile.token_source == "none"
                            else (
                                "not checked (Keychain)"
                                if profile.token_source in ("keychain", "keyring")
                                else (
                                    "present"
                                    if os.environ.get(profile.token_env)
                                    else (
                                        "missing"
                                        if profile.token_required
                                        else "optional, not set"
                                    )
                                )
                            )
                        )
                        if profile.token_source == "env":
                            item["credential_variable"] = profile.token_env
                        if test:
                            item["connectivity"] = "not tested; use semantics search"
                    elif platform == "aws":
                        profile = _resolve_discovery_profile(str(path), name)
                        item["mode"] = "read-only"
                        item["credential"] = "AWS credential chain (not checked)"
                        item["region"] = profile.aws_region
                        item["domain"] = profile.aws_domain
                        if profile.aws_project:
                            item["project"] = profile.aws_project
                        extension = next(
                            e for e in result["extensions"] if e["name"] == "aws"
                        )
                        item["dependency"] = extension["status"]
                        if extension["status"] == "not detected":
                            result["next_steps"].append(
                                {
                                    "scope": name,
                                    "reason": "AWS SDK dependency not detected",
                                    "command": extension["install"],
                                }
                            )
                        if test:
                            try:
                                with open_integration(profile) as adapter:
                                    adapter.check_connection()
                                item["connectivity"] = "passed"
                            except Exception as exc:
                                item["connectivity"] = _test_failure(exc)
                                _record_test_failure(result, name, item["connectivity"])
                    elif platform == "databricks":
                        profile = _resolve_discovery_profile(str(path), name)
                        item["endpoint_origin"] = _origin(profile.base_url)
                        item["mode"] = (
                            "read-only" if profile.read_only else "read-write"
                        )
                        item["credential"] = "Databricks OAuth (not checked)"
                        extension = next(
                            e for e in result["extensions"] if e["name"] == "databricks"
                        )
                        item["dependency"] = extension["status"]
                        if extension["status"] == "not detected":
                            result["next_steps"].append(
                                {
                                    "scope": name,
                                    "reason": "Databricks integration or SDK dependency not detected",
                                    "command": extension["install"],
                                }
                            )
                        if test:
                            try:
                                with open_integration(profile) as adapter:
                                    adapter.check_connection()
                                item["connectivity"] = "passed"
                            except Exception as exc:
                                item["connectivity"] = _test_failure(exc)
                                _record_test_failure(result, name, item["connectivity"])
                    elif platform == "jira_cloud":
                        profile = load_jira_connection(path, name)
                        item["endpoint_origin"] = _origin(profile.base_url)
                        item["mode"] = (
                            "read-only" if profile.read_only else "read-write"
                        )
                        item["credential"] = (
                            "present"
                            if os.environ.get(profile.email_env)
                            and os.environ.get(profile.token_env)
                            else "missing"
                        )
                        item["credential_variables"] = [
                            profile.email_env,
                            profile.token_env,
                        ]
                        for variable in (profile.email_env, profile.token_env):
                            if not os.environ.get(variable):
                                result["next_steps"].append(
                                    {
                                        "scope": name,
                                        "reason": "credential missing",
                                        "command": "open-data-products config credentials set --name "
                                        + variable,
                                    }
                                )
                        item["project"] = (
                            "present" if os.environ.get("JIRA_PROJECT") else "missing"
                        )
                        project = os.environ.get("JIRA_PROJECT", "")
                        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", project):
                            item["project_key"] = project
                        issue_type = os.environ.get("JIRA_ISSUE_TYPE_ID", "")
                        item["issue_type"] = (
                            "present" if issue_type.isdigit() else "missing or invalid"
                        )
                        if (
                            issue_type.isascii()
                            and issue_type.isdigit()
                            and len(issue_type) <= 20
                        ):
                            item["issue_type_id"] = issue_type
                        if not item.get("project_key") or not item.get("issue_type_id"):
                            result["next_steps"].append(
                                {
                                    "scope": name,
                                    "reason": "Jira project or issue type missing",
                                    "command": "open-data-products config connections edit --name "
                                    + shlex.quote(name),
                                }
                            )
                        if test:
                            try:
                                JiraCloudAdapter(profile)._request("GET", "myself")
                                item["connectivity"] = "passed"
                            except Exception as exc:
                                item["connectivity"] = _test_failure(exc)
                                _record_test_failure(
                                    result,
                                    name,
                                    item["connectivity"],
                                    credential=profile.token_env,
                                )
                    else:
                        item["status"] = "unsupported platform"
                except Exception:
                    item["status"] = "invalid configuration"
                    result["next_steps"].append(
                        {
                            "scope": str(name),
                            "reason": "invalid connection configuration",
                            "command": "open-data-products config show",
                        }
                    )
                result["connections"].append(item)
        else:
            result["next_steps"].append(
                {
                    "scope": "Connections",
                    "reason": "not configured",
                    "command": "open-data-products config connections add",
                }
            )
    finally:
        os.environ.clear()
        os.environ.update(saved)
    return result


def run_status(*, as_json=False, test=False, llm_test=False):
    """Print local configuration status without exposing credential values."""
    if llm_test and not as_json:
        print("Testing services. The LLM test sends a short prompt and may incur cost.")
    result = config_status(test=test, llm_test=llm_test)
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print("CLI pretty: " + ("true" if result["pretty"] else "false"))
        generation = result["generation"]
        print("LLM generation:")
        if generation.get("status") == "configured":
            print("  Provider: " + generation["provider"])
            print("  Model: " + generation["model"])
            if generation.get("endpoint_origin"):
                print("  Endpoint origin: " + generation["endpoint_origin"])
            print(
                "  Credential: "
                + color_status(
                    generation["credential"],
                    "warning" if generation["credential"] == "missing" else "passed",
                )
            )
            if generation.get("dependency"):
                print("  Optional dependency: " + generation["dependency"])
            if generation.get("credential_variable"):
                print("  Credential variable: " + generation["credential_variable"])
            if generation.get("connectivity"):
                print(
                    "  Model test: "
                    + color_status(
                        generation["connectivity"],
                        (
                            "failed"
                            if generation["connectivity"].startswith("failed")
                            else "passed"
                        ),
                    )
                )
        else:
            print(
                "  "
                + color_status(
                    generation["status"],
                    (
                        "failed"
                        if generation["status"] == "invalid configuration"
                        else "warning"
                    ),
                )
            )
        organization = result["organization"]
        print(
            "Organization: "
            + color_status(
                organization["status"],
                (
                    "passed"
                    if organization["status"] == "configured"
                    else (
                        "failed"
                        if organization["status"] == "invalid configuration"
                        else "warning"
                    )
                ),
            )
            + (
                "; " + organization["legalName"]
                if organization.get("legalName")
                else ""
            )
        )
        print("  Change: open-data-products config organization edit")
        print("Connections:")
        for connection in result["connections"]:
            print(
                "  "
                + str(connection.get("name"))
                + " ("
                + str(connection.get("platform", "unknown"))
                + "): "
                + color_status(
                    connection["status"],
                    "passed" if connection["status"] == "configured" else "failed",
                )
                + ("; default" if connection.get("default") else "")
            )
            for key, label in (
                ("endpoint_origin", "Endpoint origin"),
                ("mode", "Access mode"),
                ("credential", "Credential"),
                ("dependency", "Optional dependency"),
                ("credential_variable", "Credential variable"),
                ("project_key", "Jira project"),
                ("issue_type_id", "Jira issue type ID"),
                ("connectivity", "Connection test"),
            ):
                if connection.get(key):
                    print("    " + label + ": " + str(connection[key]))
            if connection.get("credential_variables"):
                print(
                    "    Credential variables: "
                    + ", ".join(connection["credential_variables"])
                )
            if connection.get("platform") == "jira_cloud":
                if not connection.get("project_key"):
                    print("    Jira project: " + connection.get("project", "missing"))
                if not connection.get("issue_type_id"):
                    print(
                        "    Jira issue type ID: "
                        + connection.get("issue_type", "missing")
                    )
        if not result["connections"]:
            print("  none configured")
        print("Optional extensions:")
        for extension in result["extensions"]:
            print(
                "  "
                + extension["name"]
                + ": "
                + color_status(
                    extension["status"],
                    "passed" if extension["status"] == "detected" else "warning",
                )
            )
        print("  Details: open-data-products config extensions list")
        if result["next_steps"]:
            print("Next steps:")
            for step in result["next_steps"]:
                print(
                    "  "
                    + step["scope"]
                    + " ("
                    + step["reason"]
                    + "): "
                    + step["command"]
                )
        for note in result["notes"]:
            print(note)
    llm_failed = llm_test and (
        result["generation"].get("status") == "invalid configuration"
        or result["generation"].get("connectivity", "").startswith("failed")
    )
    nothing_tested = (
        llm_test
        and not result["generation"].get("connectivity")
        and not any(item.get("connectivity") for item in result["connections"])
    )
    return (
        1
        if llm_failed
        or nothing_tested
        or (
            test
            and any(
                item.get("status") == "invalid configuration"
                or item.get("connectivity", "").startswith("failed")
                for item in result["connections"]
            )
        )
        else 0
    )


def run_credentials_set(name):
    """Review and store one credential in the local environment file."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Credential entry requires an interactive terminal")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Invalid credential environment variable name")
    path = Path(".env")
    original = _read(path)
    saved = dict(os.environ)
    try:
        if original:
            _load_env_file(str(path))
        if saved.get(name):
            current = "set in the process environment"
        elif os.environ.get(name):
            current = "set in .env"
        else:
            current = "not set"
    finally:
        os.environ.clear()
        os.environ.update(saved)
    print("Current credential " + name + ": " + current + " (value hidden)")
    value = getpass.getpass("Value for " + name + " (hidden): ")
    if not value or "\r" in value or "\n" in value:
        raise ValueError("Credential must be nonempty and cannot contain newlines")
    updated = _env_update(original, {name: value})
    print("Set " + name + " in .env; the value will not be displayed.")
    if not _ignored_env():
        print(
            "Warning: .env is not known to be ignored by Git. Keep it out of commits."
        )
    if name in os.environ:
        print("The current process environment takes precedence over .env.")
    if input("Save this credential? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, updated, original)
    print("Credential saved to .env.")
    return 0


def run_llm_add():
    """Add an LLM provider without changing the active provider."""
    return run_setup(llm_only=True)


def run_llm_edit(name):
    """Edit a configured LLM provider without changing the active selection."""
    return run_setup(llm_edit_name=name)


def run_connections_add():
    """Add a named connection using a supported platform type."""
    return run_setup(connection_action="add")


def _setup_semantics_connection(connection_name=None):
    """Delegate semantics setup to the separately installed extension."""
    try:
        from open_data_products_semantics.setup import configure
    except ModuleNotFoundError as exc:
        if exc.name != "open_data_products_semantics":
            raise ValueError("Semantics extension dependency is unavailable") from None
        raise ValueError(
            "Semantics extension is not installed; install it with python -m pip install git+https://github.com/Open-Data-Product-Initiative/open-semantics.git"
        ) from None
    return configure(connection_name)


def _setup_aws_connection(connection_name=None):
    """Review and save an AWS credential-chain connection."""
    from .integrations.config import load_integration_config

    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if root.get("version") != 1 or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid connection configuration")
    name = connection_name or _prompt("Connection name", "aws")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or (
        not connection_name and name in root["connections"]
    ):
        raise ValueError("Invalid or already configured connection name")
    existing = root["connections"].get(name, {})
    region = _prompt("AWS region", existing.get("region"))
    domain = _prompt("DataZone domain ID", existing.get("domain"))
    profile = {"platform": "aws", "region": region, "domain": domain, "read_only": True}
    project = input(
        "DataZone project ID for inventory (optional) [{}]: ".format(
            existing.get("project", "")
        )
    ).strip() or existing.get("project")
    if project:
        profile["project"] = project
    method = _prompt(
        "AWS sign-in: 1) existing credentials or profile  2) IAM Identity Center",
        "2" if existing.get("sso") else "1",
    )
    if method == "1":
        aws_profile = input(
            "AWS profile (blank to keep, '-' for default credential chain) [{}]: ".format(
                existing.get("profile", "")
            )
        ).strip() or existing.get("profile")
        if aws_profile and aws_profile != "-":
            profile["profile"] = aws_profile
    elif method == "2":
        sso = existing.get("sso", {})
        profile["sso"] = {
            "start_url": _prompt("IAM Identity Center start URL", sso.get("start_url")),
            "region": _prompt(
                "IAM Identity Center region", sso.get("region") or region
            ),
            "account_id": _prompt("AWS account ID", sso.get("account_id")),
            "role_name": _prompt("IAM Identity Center role name", sso.get("role_name")),
        }
    else:
        raise ValueError("Choose 1 or 2")
    with tempfile.TemporaryDirectory(prefix="odp-aws-config-") as directory:
        candidate = Path(directory) / "connections.yaml"
        candidate.write_text(
            yaml.safe_dump({"version": 1, "connections": {name: profile}}),
            encoding="utf-8",
        )
        load_integration_config(candidate)
    root["connections"][name] = profile
    root.setdefault("default_connection", name)
    print(
        "AWS connection: " + name + "; mode: read-only; credentials use the AWS chain."
    )
    print(
        "YAML comments and formatting may change; no credential is stored in this file."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, yaml.safe_dump(root, sort_keys=False).encode(), previous)
    print("Saved. Run open-data-products connect " + name)
    return 0


def _setup_plugin_connection(platform, connection_name=None):
    """Review and save a connection using a generic installed provider."""
    from .plugins import _external_connection, load_connection_provider

    provider = load_connection_provider(platform)
    setup = getattr(provider, "setup", None)
    if not callable(setup):
        raise ValueError(
            "This provider does not offer interactive setup; use its documented connection fields"
        )
    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if (
        type(root.get("version")) is not int
        or root["version"] != 1
        or not isinstance(root.get("connections"), dict)
    ):
        raise ValueError("Invalid connection configuration")
    name = connection_name or _prompt("Connection name", platform)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or (
        not connection_name and name in root["connections"]
    ):
        raise ValueError("Invalid or already configured connection name")
    existing = root["connections"].get(name, {})
    if existing and (
        not isinstance(existing, dict) or existing.get("platform") != platform
    ):
        raise ValueError("Connection platform does not match the provider")
    try:
        settings = setup(existing.get("settings", {}))
    except Exception:
        raise ValueError("The selected connection provider setup failed") from None
    if not isinstance(settings, dict):
        raise ValueError("Provider setup must return a settings mapping")
    mode = _prompt(
        "Access mode (read-only or read-write)",
        "read-only" if existing.get("read_only", True) else "read-write",
    )
    if mode not in ("read-only", "read-write"):
        raise ValueError("Choose read-only or read-write")
    auth = existing.get("auth")
    current_source = (
        auth.get("token", {}).get("source", "none")
        if isinstance(auth, dict) and isinstance(auth.get("token"), dict)
        else "none"
    )
    source = _prompt(
        "Credential reference (none, env, keyring or keychain)", current_source
    )
    if source == "none":
        auth = None
    elif source == "env":
        token_name = _prompt(
            "Credential environment variable",
            auth.get("token", {}).get("name") if current_source == "env" else None,
        )
        auth = {"type": "bearer_token", "token": {"source": "env", "name": token_name}}
    elif source in ("keychain", "keyring"):
        token = auth.get("token", {}) if current_source == source else {}
        service = _prompt("Credential store service", token.get("service"))
        account = _prompt("Credential store account", token.get("account"))
        auth = {
            "type": "bearer_token",
            "token": {"source": source, "service": service, "account": account},
        }
    else:
        raise ValueError("Choose none, env, keyring or keychain")
    profile = {
        "platform": platform,
        "read_only": mode == "read-only",
        "settings": settings,
    }
    if auth is not None:
        profile["auth"] = auth
    if existing.get("service"):
        profile["service"] = existing["service"]
    _external_connection(name, profile)
    root["connections"][name] = profile
    root.setdefault("default_connection", name)
    print("Connection: " + name + "; platform: " + platform + "; mode: " + mode)
    print(
        "YAML comments and formatting may change; no credential is stored in this file."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, yaml.safe_dump(root, sort_keys=False).encode(), previous)
    print("Saved connection " + name + ".")
    return 0


def _setup_ontos_connection(connection_name=None):
    """Add an Ontos connection with browser-based Databricks login."""
    from .integrations.config import load_integration_config
    from ._optional_extensions import extension_status

    dependency = next(e for e in extension_status() if e["name"] == "databricks")
    print("Databricks integration: " + dependency["status"] + " (local detection only)")
    if dependency["status"] == "not detected":
        print("Install when needed: " + dependency["install"])

    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if root.get("version") != 1 or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid connection configuration")
    name = connection_name or _prompt("Connection name", "ontos")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or (
        not connection_name and name in root["connections"]
    ):
        raise ValueError("Invalid or already configured connection name")
    existing = root["connections"].get(name) if connection_name else None
    workspace = _prompt(
        "Databricks workspace URL", existing.get("workspace_url") if existing else None
    )
    app_url = _prompt("Ontos app URL", existing.get("base_url") if existing else None)
    mode = _prompt(
        "Access mode (read-only or read-write)",
        (
            "read-only"
            if not existing or existing.get("read_only", True)
            else "read-write"
        ),
    )
    if mode not in ("read-only", "read-write"):
        raise ValueError("Choose read-only or read-write")
    profile = {
        "platform": "databricks",
        "service": "ontos",
        "workspace_url": workspace,
        "base_url": app_url,
        "read_only": mode == "read-only",
        "auth": (
            existing.get("auth", {"type": "oauth_browser"})
            if existing
            else {"type": "oauth_browser"}
        ),
    }
    root["connections"][name] = profile
    root.setdefault("default_connection", name)
    payload = yaml.safe_dump(root, sort_keys=False).encode()
    with tempfile.TemporaryDirectory(prefix="odp-ontos-config-") as directory:
        temp = Path(directory) / "connections.yaml"
        temp.write_bytes(
            yaml.safe_dump({"version": 1, "connections": {name: profile}}).encode()
        )
        load_integration_config(temp)
    print("Ontos connection: " + name + "; mode: " + mode)
    print(
        "YAML comments and formatting may change; no credential is stored in this file."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, payload, previous)
    print(
        "Saved. Run open-data-products connect "
        + name
        + " to sign in and check access."
    )
    return 0


def _setup_databricks_workspace(service, connection_name=None):
    """Review a workspace-only Databricks connection before saving."""
    from .integrations.config import load_integration_config

    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if root.get("version") != 1 or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid connection configuration")
    name = connection_name or _prompt("Connection name", service)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or (
        not connection_name and name in root["connections"]
    ):
        raise ValueError("Invalid or already configured connection name")
    existing = root["connections"].get(name) if connection_name else None
    workspace = _prompt(
        "Databricks workspace URL", existing.get("workspace_url") if existing else None
    )
    mode = "read-only"
    profile = {
        "platform": "databricks",
        "service": service,
        "workspace_url": workspace,
        "read_only": mode == "read-only",
        "auth": {"type": "oauth_browser"},
    }
    root["connections"][name] = profile
    root.setdefault("default_connection", name)
    payload = yaml.safe_dump(root, sort_keys=False).encode()
    with tempfile.TemporaryDirectory(prefix="odp-workspace-config-") as directory:
        candidate = Path(directory) / "connections.yaml"
        candidate.write_bytes(
            yaml.safe_dump({"version": 1, "connections": {name: profile}}).encode()
        )
        load_integration_config(candidate)
    print("Databricks " + service + " connection: " + name + "; mode: " + mode)
    print(
        "YAML comments and formatting may change; no credential is stored in this file."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, payload, previous)
    print("Saved. Run open-data-products connect " + name + " to check access.")
    return 0


def run_connections_edit(name):
    """Review changes to an existing named connection."""
    return run_setup(connection_action="edit", connection_name=name)


def run_connections_list(*, as_json=False):
    """List named connections without resolving credentials."""
    root = _mapping(_read(Path("connections.yaml")), "connection configuration")
    if not root:
        entries = {}
    elif root.get("version") == 1 and isinstance(root.get("connections"), dict):
        entries = root["connections"]
    else:
        raise ValueError("Invalid connection configuration")
    default = root.get("default_connection")
    items = []
    for name, entry in sorted(entries.items()):
        if not isinstance(entry, dict):
            items.append({"name": name, "status": "invalid configuration"})
            continue
        platform = entry.get("platform")
        mode = entry.get("read_only", True)
        items.append(
            {
                "name": name,
                "platform": platform,
                "supported": platform
                in ("openmetadata", "datahub", "jira_cloud", "aws", "semantics")
                or (
                    platform == "databricks"
                    and entry.get("service")
                    in ("ontos", "unity-catalog", "marketplace")
                ),
                "mode": (
                    ("read-only" if mode else "read-write")
                    if isinstance(mode, bool)
                    else "invalid"
                ),
                "default": name == default,
            }
        )
    if as_json:
        print(json.dumps({"connections": items}, indent=2))
    else:
        if not items:
            print(
                "No connections configured. Run open-data-products config connections add."
            )
        for item in items:
            print(
                item["name"]
                + ": "
                + str(item.get("platform", "invalid"))
                + "; "
                + str(item.get("mode", "invalid"))
                + ("; default" if item.get("default") else "")
                + ("; unsupported platform" if not item.get("supported", False) else "")
            )
    return 0


def run_llm_list(*, as_json=False):
    """List built-in and locally configured provider names."""
    generation = _mapping(
        _read(Path("generation.config.yaml")), "generation configuration"
    )
    configured = generation.get("providers", {})
    if not isinstance(configured, dict):
        raise ValueError("Existing providers must be a mapping")
    active = generation.get("provider") or "ollama"
    items = [
        {
            "name": name,
            "built_in": name in BUILT_IN_PROVIDERS,
            "configured": name in configured,
            "active": name == active,
        }
        for name in sorted(set(BUILT_IN_PROVIDERS) | set(configured) | {active})
    ]
    if as_json:
        print(json.dumps({"providers": items}, indent=2))
    else:
        for item in items:
            labels = [key for key in ("active", "configured", "built_in") if item[key]]
            print(item["name"] + " (" + ", ".join(labels) + ")")
    return 0


def run_llm_use(name):
    """Review and select an existing configured LLM provider."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Selecting an LLM provider requires an interactive terminal")
    path = Path("generation.config.yaml")
    original = _read(path)
    generation = _mapping(original, "generation configuration")
    providers = generation.get("providers", {})
    if (
        not isinstance(providers, dict)
        or name not in providers
        or not isinstance(providers[name], dict)
    ):
        raise ValueError("Provider is not configured; use config llm add first")
    generation["provider"] = name
    payload = yaml.safe_dump(generation, sort_keys=False).encode()
    with tempfile.TemporaryDirectory(prefix="odp-provider-validation-") as directory:
        candidate = Path(directory) / "generation.config.yaml"
        candidate.write_bytes(payload)
        settings = resolve_generation_settings(config_path=str(candidate))
    print("Select provider: " + name + "; model: " + settings.model)
    print("Update generation.config.yaml; YAML comments and formatting may change.")
    if input("Save this selection? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    _write(path, payload, original)
    print("Active LLM provider: " + name)
    return 0
