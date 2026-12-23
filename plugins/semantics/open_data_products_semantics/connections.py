"""Plugin-owned Semantics connection validation and workspace configuration."""

import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

from open_data_products.integrations.config import (
    ConnectionProfile,
    ConfigurationError,
    IntegrationError,
)
from open_data_products.configuration import (
    read_configuration_file,
    parse_configuration_mapping,
)


def _object(value, keys, label):
    if not isinstance(value, dict) or set(value) - set(keys):
        raise ConfigurationError("Invalid or unknown fields in " + label)
    return value


def _boolean(value, label):
    if not isinstance(value, bool):
        raise ConfigurationError(label + " must be a boolean")
    return value


def validate_profile(name, raw):
    """Validate a Semantics profile without resolving secrets or contacting services."""
    if not isinstance(name, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*", name
    ):
        raise ConfigurationError("Invalid connection name")
    if not isinstance(raw, dict):
        raise ConfigurationError("Invalid semantics connection")
    raw = dict(raw)
    raw.setdefault("platform", "semantics")
    if raw["platform"] != "semantics":
        raise ConfigurationError("Selected connection is not a semantics connection")
    raw = _object(
        raw,
        {
            "platform",
            "base_url",
            "read_only",
            "auth",
            "http",
            "sparql_url",
            "sparql_auth",
            "search_time_limit_seconds",
        },
        "connection",
    )
    search_time_limit = raw.get("search_time_limit_seconds")
    if search_time_limit is not None and (
        type(search_time_limit) is not int or search_time_limit <= 0
    ):
        raise ConfigurationError("Search time limit must be a positive integer")
    anonymous = raw.get("auth") is None
    auth = _object(
        raw.get("auth") if not anonymous else {"type": "none"},
        {"type", "token", "required"},
        "authentication",
    )
    token_required = _boolean(auth.get("required", True), "authentication required")
    token = _object(
        auth.get("token") if not anonymous else {},
        {"source", "name", "service", "account"},
        "credential reference",
    )
    source = "none" if anonymous else token.get("source")
    if not anonymous and (
        auth.get("type") != "bearer_token"
        or source not in ("env", "keychain", "keyring")
    ):
        raise ConfigurationError(
            "Only environment, keyring or Keychain bearer token references are supported"
        )
    env: Optional[str] = ""
    service = account = None
    if source == "env":
        env = token.get("name")
        if (
            set(token) != {"source", "name"}
            or not isinstance(env, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env)
        ):
            raise ConfigurationError("Invalid credential environment variable name")
    elif source in ("keychain", "keyring"):
        service, account = token.get("service"), token.get("account")
        if set(token) != {"source", "service", "account"} or any(
            not isinstance(v, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}", v)
            for v in (service, account)
        ):
            raise ConfigurationError("Invalid Keychain service or account")
    if not token_required and source != "env":
        raise ConfigurationError(
            "Optional authentication requires an environment variable reference"
        )
    http = _object(
        raw.get("http", {}),
        {
            "timeout_seconds",
            "verify_tls",
            "allow_insecure_http",
            "ca_bundle",
            "retry_delay_seconds",
        },
        "HTTP settings",
    )
    timeout = http.get("timeout_seconds", 60)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not 0 < timeout <= 300
    ):
        raise ConfigurationError(
            "HTTP timeout must be greater than 0 and at most 300 seconds"
        )
    retry_delay = http.get("retry_delay_seconds", 1)
    if (
        isinstance(retry_delay, bool)
        or not isinstance(retry_delay, (int, float))
        or not 0 <= retry_delay <= 300
    ):
        raise ConfigurationError("Retry delay must be between 0 and 300 seconds")
    verify = _boolean(http.get("verify_tls", True), "verify_tls")
    insecure = _boolean(http.get("allow_insecure_http", False), "allow_insecure_http")
    read_only = _boolean(raw.get("read_only", True), "read_only")
    if not read_only:
        raise ConfigurationError("Semantics connections must be read-only")
    ca = http.get("ca_bundle")
    if ca is not None and (not isinstance(ca, str) or not ca or not verify):
        raise ConfigurationError("A CA bundle requires TLS verification")
    url = raw.get("base_url")
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
        raise ConfigurationError("Invalid base URL")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        raise ConfigurationError("Invalid base URL") from None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or (parts.scheme == "http" and not insecure)
    ):
        raise ConfigurationError("Invalid or disallowed base URL")
    normalized = urlunsplit(
        (parts.scheme, parts.netloc, parts.path.rstrip("/"), "", "")
    )
    sparql_url = raw.get("sparql_url")
    if sparql_url is not None:
        if not isinstance(sparql_url, str) or any(
            c.isspace() or ord(c) < 32 for c in sparql_url
        ):
            raise ConfigurationError("Invalid SPARQL URL")
        try:
            sparql_parts = urlsplit(sparql_url)
            _ = sparql_parts.port
        except ValueError:
            raise ConfigurationError("Invalid SPARQL URL") from None
        if (
            sparql_parts.scheme not in ("http", "https")
            or not sparql_parts.hostname
            or sparql_parts.username
            or sparql_parts.password
            or sparql_parts.query
            or sparql_parts.fragment
            or (sparql_parts.scheme == "http" and not insecure)
        ):
            raise ConfigurationError("Invalid or disallowed SPARQL URL")
        sparql_url = urlunsplit(
            (
                sparql_parts.scheme,
                sparql_parts.netloc,
                sparql_parts.path.rstrip("/"),
                "",
                "",
            )
        )
    sparql_source, sparql_env, sparql_service, sparql_account = (
        "none",
        "",
        None,
        None,
    )
    if raw.get("sparql_auth") is not None:
        if not sparql_url:
            raise ConfigurationError("SPARQL authentication requires a SPARQL URL")
        sparql_auth = _object(
            raw["sparql_auth"], {"type", "token"}, "SPARQL authentication"
        )
        sparql_token = _object(
            sparql_auth.get("token"),
            {"source", "name", "service", "account"},
            "SPARQL credential reference",
        )
        sparql_source = sparql_token.get("source")
        if sparql_auth.get("type") != "bearer_token" or sparql_source not in (
            "env",
            "keychain",
            "keyring",
        ):
            raise ConfigurationError("Unsupported SPARQL credential reference")
        if sparql_source == "env":
            sparql_env = sparql_token.get("name")
            if (
                set(sparql_token) != {"source", "name"}
                or not isinstance(sparql_env, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sparql_env)
            ):
                raise ConfigurationError(
                    "Invalid SPARQL credential environment variable"
                )
        else:
            sparql_service, sparql_account = sparql_token.get(
                "service"
            ), sparql_token.get("account")
            if set(sparql_token) != {"source", "service", "account"} or any(
                not isinstance(v, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}", v)
                for v in (sparql_service, sparql_account)
            ):
                raise ConfigurationError("Invalid SPARQL Keychain reference")
    return ConnectionProfile(
        name,
        raw["platform"],
        normalized,
        env or "",
        read_only,
        float(timeout),
        verify,
        insecure,
        ca,
        source,
        service,
        account,
        sparql_url=sparql_url,
        sparql_token_source=sparql_source,
        sparql_token_env=sparql_env,
        sparql_keychain_service=sparql_service,
        sparql_keychain_account=sparql_account,
        token_required=token_required,
        search_time_limit_seconds=search_time_limit,
        retry_delay_seconds=float(retry_delay),
    )


def plugin_settings(workspace):
    """Read and validate the plugin-owned configuration envelope."""
    path = workspace.plugin_data("semantics").path("config.yaml")
    try:
        from open_data_products.plugins import load_unambiguous_yaml

        exists = path.exists()
        content = read_configuration_file(path)
        root = load_unambiguous_yaml(content.decode("utf-8")) if exists else {}
    except (ValueError, OSError, UnicodeError, IntegrationError):
        raise ValueError("Invalid Semantics plugin configuration") from None
    if not exists:
        return {}
    if (
        not isinstance(root, dict)
        or set(root) != {"version", "plugin_id", "settings"}
        or type(root["version"]) is not int
        or root["version"] != 1
        or root["plugin_id"] != "semantics"
        or not isinstance(root["settings"], dict)
        or set(root["settings"]) - {"cache", "search", "connections"}
    ):
        raise ValueError("Invalid Semantics plugin configuration")
    return root["settings"]


def plugin_profiles(settings):
    """Validate configured plugin profiles once, without resolving credentials."""
    group = settings["connections"]
    if (
        not isinstance(group, dict)
        or set(group) - {"default_connection", "profiles"}
        or not isinstance(group.get("profiles"), dict)
        or not group["profiles"]
    ):
        raise ConfigurationError("Invalid Semantics plugin connections")
    profiles = {
        key: validate_profile(key, value) for key, value in group["profiles"].items()
    }
    default = group.get("default_connection")
    if default is not None and (
        not isinstance(default, str) or default not in profiles
    ):
        raise ConfigurationError("Default Semantics connection is not configured")
    return profiles, default


def select_profile(workspace, legacy_config, name=None, *, legacy_default=None):
    """Select a plugin-owned profile or read a legacy profile without changing it."""
    settings = plugin_settings(workspace)
    if "connections" not in settings:
        root = parse_configuration_mapping(
            read_configuration_file(Path(legacy_config)), "legacy connections"
        )
        if (
            set(root) - {"version", "default_connection", "connections", "storage"}
            or type(root.get("version")) is not int
            or root["version"] != 1
            or not isinstance(root.get("connections"), dict)
        ):
            raise ConfigurationError("Invalid legacy connection configuration")
        entries = root["connections"]
        default = root.get("default_connection")
        if default is not None and (
            not isinstance(default, str) or default not in entries
        ):
            raise ConfigurationError("Default connection is not configured")
        selected = name or legacy_default or default
        raw = entries.get(selected)
        if not isinstance(raw, dict) or raw.get("platform") != "semantics":
            raise ConfigurationError(
                "Selected Semantics connection is missing or not configured"
            )
        return validate_profile(selected, raw)
    profiles, default = plugin_profiles(settings)
    selected = name or default or (next(iter(profiles)) if len(profiles) == 1 else None)
    if not selected or selected not in profiles:
        raise ConfigurationError("Semantics connection is missing or not configured")
    return profiles[selected]


def migrate_legacy_profile(workspace, legacy_config, name=None):
    """Copy one legacy connection without modifying the source or replacing a profile."""
    import yaml
    from open_data_products.configuration import write_configuration_file

    source = Path(legacy_config)
    source_bytes = read_configuration_file(source)
    root = parse_configuration_mapping(source_bytes, "legacy connections")
    if type(root.get("version")) is not int or root["version"] != 1:
        raise ConfigurationError("Invalid legacy connection configuration")
    entries = root.get("connections")
    if not isinstance(entries, dict):
        raise ConfigurationError("Invalid legacy connection configuration")
    default = root.get("default_connection")
    available = [
        key
        for key, value in entries.items()
        if isinstance(value, dict) and value.get("platform") == "semantics"
    ]
    selected = name or ("semantics" if "semantics" in available else None)
    selected = selected or (default if default in available else None)
    selected = selected or (available[0] if len(available) == 1 else None)
    raw = entries.get(selected)
    if not isinstance(raw, dict) or raw.get("platform") != "semantics":
        raise ConfigurationError("Selected legacy Semantics connection not found")
    validate_profile(selected, raw)
    destination = workspace.plugin_data("semantics").path("config.yaml")
    previous = read_configuration_file(destination)
    settings = plugin_settings(workspace)
    if read_configuration_file(destination) != previous:
        raise ValueError("Plugin configuration changed during migration")
    if "connections" in settings:
        plugin_profiles(settings)
        group = settings["connections"]
    else:
        group = {"default_connection": selected, "profiles": {}}
        settings["connections"] = group
    if selected in group["profiles"]:
        raise ValueError(
            "Plugin connection already exists; migration did not overwrite it"
        )
    group["profiles"][selected] = {
        key: value for key, value in raw.items() if key != "platform"
    }
    group.setdefault("default_connection", selected)
    payload = {"version": 1, "plugin_id": "semantics", "settings": settings}
    # Recheck the source before writing the destination, never remove the source.
    if read_configuration_file(source) != source_bytes:
        raise ValueError("Legacy connections changed during migration")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Resolve again after creating the directory to reject symlink components.
    destination = workspace.plugin_data("semantics").path("config.yaml")
    write_configuration_file(
        destination, yaml.safe_dump(payload, sort_keys=False).encode(), previous
    )
    return selected
