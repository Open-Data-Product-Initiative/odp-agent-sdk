"""Add or edit plugin-owned vocabulary-service connection profiles."""

import re
from pathlib import Path

import yaml

try:
    from open_data_products.configuration import (
        parse_configuration_mapping as _mapping,
        read_configuration_file as _read,
        write_configuration_file as _write,
    )
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products.configuration":
        raise
    # SDK 0.9 installations predate the public configuration interface.
    from open_data_products._config_setup import _mapping, _read, _write


def configure(connection_name=None, workspace_path="."):
    """Review and save a plugin-owned vocabulary connection."""
    from open_data_products.plugins import open_workspace
    from .connections import plugin_profiles, plugin_settings, validate_profile

    workspace = open_workspace(workspace_path)
    path = workspace.plugin_data("semantics").path("config.yaml")
    previous = _read(path)
    settings = plugin_settings(workspace)
    group = settings.setdefault("connections", {"profiles": {}})
    if (
        not isinstance(group, dict)
        or set(group) - {"default_connection", "profiles"}
        or not isinstance(group.get("profiles"), dict)
    ):
        raise ValueError("Invalid Semantics plugin connections")
    entries = group["profiles"]
    if entries:
        plugin_profiles(settings)
    elif "default_connection" in group:
        raise ValueError("Default Semantics connection is not configured")
    name = (
        connection_name or input("Connection name [semantics]: ").strip() or "semantics"
    )
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError("Invalid connection name")
    if not connection_name and name in entries:
        raise ValueError("Connection name already exists")
    existing = entries.get(name, {})
    if connection_name and name not in entries:
        legacy_path = Path(workspace_path) / "connections.yaml"
        legacy = _mapping(_read(legacy_path), "legacy connection configuration")
        legacy_entries = legacy.get("connections", {})
        candidate = (
            legacy_entries.get(name) if isinstance(legacy_entries, dict) else None
        )
        if not isinstance(candidate, dict) or candidate.get("platform") != "semantics":
            raise ValueError("Semantics connection not found")
        validate_profile(name, candidate)
        existing = {key: value for key, value in candidate.items() if key != "platform"}
    if not isinstance(existing, dict):
        raise ValueError("Invalid Semantics connection")
    profile = dict(existing) if existing else {"read_only": True}
    url = input(
        "Vocabulary API URL [{}]: ".format(profile.get("base_url", ""))
    ).strip() or profile.get("base_url", "")
    existing_auth = profile.get("auth")
    token_name = input(
        "API token environment variable [SEMANTICS_API_TOKEN] (blank keeps existing or uses default): "
    ).strip()
    profile["base_url"] = url
    if token_name or not existing_auth:
        profile["auth"] = {
            "type": "bearer_token",
            "required": False,
            "token": {"source": "env", "name": token_name or "SEMANTICS_API_TOKEN"},
        }
    sparql_url = input(
        "SPARQL endpoint URL (optional) [{}]: ".format(profile.get("sparql_url", ""))
    ).strip() or profile.get("sparql_url", "")
    if sparql_url:
        profile["sparql_url"] = sparql_url
        sparql_token = input(
            "SPARQL bearer token environment variable (blank keeps existing or none): "
        ).strip()
        if sparql_token:
            profile["sparql_auth"] = {
                "type": "bearer_token",
                "token": {"source": "env", "name": sparql_token},
            }
    http = dict(profile.get("http", {}))
    http_timeout = http.get("timeout_seconds", 60)
    search_limit = profile.get("search_time_limit_seconds")
    retry_delay = http.get("retry_delay_seconds", 1)
    timeout_input = input(
        "Vocabulary request timeout in seconds [{}]: ".format(http_timeout)
    ).strip()
    limit_input = input(
        "Original search time limit in seconds (0 = unlimited) [{}]: ".format(
            search_limit if search_limit is not None else 0
        )
    ).strip()
    retry_input = input("Retry delay in seconds [{}]: ".format(retry_delay)).strip()
    try:
        if timeout_input:
            http_timeout = float(timeout_input)
        if limit_input:
            search_limit = int(limit_input)
            if search_limit == 0:
                search_limit = None
        if retry_input:
            retry_delay = float(retry_input)
    except ValueError:
        raise ValueError("Timeout and search time limit must be numbers") from None
    http["timeout_seconds"] = http_timeout
    http["retry_delay_seconds"] = retry_delay
    profile["http"] = http
    profile["search_time_limit_seconds"] = search_limit
    validate_profile(name, profile)
    print(
        "Connection: {}; URL: {}; read-only; credentials are stored as references.".format(
            name, url
        )
    )
    if sparql_url:
        print("Exact lookup: {}.".format(sparql_url))
    print(
        "Request timeout: {}s; original search time limit: {}; retry delay: {}s.".format(
            http_timeout,
            search_limit if search_limit is not None else "unlimited",
            retry_delay,
        )
    )
    print(
        "Search sends terms; analysis sends attribute names. YAML formatting may change."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    entries[name] = profile
    group.setdefault("default_connection", name)
    payload = {"version": 1, "plugin_id": "semantics", "settings": settings}
    path.parent.mkdir(parents=True, exist_ok=True)
    path = workspace.plugin_data("semantics").path("config.yaml")
    _write(path, yaml.safe_dump(payload, sort_keys=False).encode(), previous)
    print(
        "Saved plugin connection. Run open-data-products semantics search --connection {} --term wheat".format(
            name
        )
    )
    return 0


def owns_connection(name):
    """Determine whether this workspace has a plugin-owned named profile."""
    from open_data_products.plugins import open_workspace
    from .connections import plugin_settings

    group = plugin_settings(open_workspace(".")).get("connections", {})
    profiles = group.get("profiles", {}) if isinstance(group, dict) else {}
    return isinstance(profiles, dict) and name in profiles


configure.owns_connection = owns_connection
