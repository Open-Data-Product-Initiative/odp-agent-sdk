"""Versioned connection profiles with lazily resolved credentials."""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Union
from urllib.parse import urlsplit, urlunsplit
import os
import re
import subprocess

import yaml


class IntegrationError(Exception):
    """A sanitized integration error."""


class ConfigurationError(IntegrationError):
    """An invalid integration configuration."""


class _UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader: yaml.SafeLoader, node: yaml.MappingNode) -> dict:
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ConfigurationError("Configuration has a duplicate or invalid key")
        result[key] = loader.construct_object(value_node)
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _object(value: object, keys: set, label: str) -> dict:
    if not isinstance(value, dict) or set(value) - set(keys):
        raise ConfigurationError("Invalid or unknown fields in " + label)
    return value


def _boolean(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError(label + " must be a boolean")
    return value


@dataclass(frozen=True)
class ConnectionProfile:
    """A named connection without a resolved credential."""

    name: str
    platform: str
    base_url: str
    token_env: str
    read_only: bool = True
    timeout_seconds: float = 30
    verify_tls: bool = True
    allow_insecure_http: bool = False
    ca_bundle: Optional[str] = None
    token_source: str = "env"
    keychain_service: Optional[str] = None
    keychain_account: Optional[str] = None
    workspace_url: Optional[str] = None
    databricks_auth: Optional[str] = None
    databricks_service: Optional[str] = None
    aws_region: Optional[str] = None
    aws_profile: Optional[str] = None
    aws_domain: Optional[str] = None
    aws_project: Optional[str] = None
    aws_sso_start_url: Optional[str] = None
    aws_sso_region: Optional[str] = None
    aws_sso_account_id: Optional[str] = None
    aws_sso_role_name: Optional[str] = None
    sparql_url: Optional[str] = None
    sparql_token_source: str = "none"
    sparql_token_env: str = ""
    sparql_keychain_service: Optional[str] = None
    sparql_keychain_account: Optional[str] = None
    token_required: bool = True
    search_time_limit_seconds: Optional[int] = None
    retry_delay_seconds: float = 1

    def token(self) -> str:
        """Resolve the bearer token only when making a request."""
        value: Optional[str]
        if self.token_source == "keychain":
            try:
                result = subprocess.run(
                    [
                        "/usr/bin/security",
                        "find-generic-password",
                        "-s",
                        self.keychain_service or "",
                        "-a",
                        self.keychain_account or "",
                        "-w",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                raise ConfigurationError(
                    "Could not access the configured Keychain credential"
                ) from None
            if result.returncode != 0:
                raise ConfigurationError(
                    "Configured Keychain credential is unavailable"
                )
            value = result.stdout.rstrip("\n")
        elif self.token_source == "keyring":
            try:
                import keyring

                value = keyring.get_password(
                    self.keychain_service or "", self.keychain_account or ""
                )
            except Exception:
                raise ConfigurationError(
                    "Could not access the configured credential store"
                ) from None
        elif self.token_source == "env":
            value = os.environ.get(self.token_env)
        else:
            raise ConfigurationError("Unsupported credential source")
        if not value:
            if self.token_source == "env":
                raise ConfigurationError(
                    "Credential "
                    + self.token_env
                    + " is missing. Run 'open-data-products config credentials set --name "
                    + self.token_env
                    + "'."
                )
            raise ConfigurationError("Configured credential store entry is missing")
        if "\r" in value or "\n" in value:
            raise ConfigurationError("Credential contains invalid characters")
        return value


@dataclass(frozen=True)
class IntegrationConfig:
    """A set of named connection profiles."""

    connections: Dict[str, ConnectionProfile]
    default_connection: Optional[str] = None

    def select(self, name: Optional[str] = None) -> ConnectionProfile:
        """Select an explicitly named or configured default connection."""
        selected = name if name is not None else self.default_connection
        if not selected or selected not in self.connections:
            raise ConfigurationError(
                "Integration connection is missing or not configured; "
                "select one by name"
            )
        return self.connections[selected]


def load_integration_config(path: Union[str, Path]) -> IntegrationConfig:
    """Load connection profiles without resolving secrets or contacting hosts."""
    try:
        with Path(path).open(encoding="utf-8") as handle:
            root = yaml.load(handle, Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ConfigurationError("Cannot read integration configuration") from None
    root = _object(
        root,
        {"version", "default_connection", "connections", "storage"},
        "configuration",
    )
    if type(root.get("version")) is not int or root["version"] != 1:
        raise ConfigurationError("Unsupported integration configuration version")
    entries = root.get("connections")
    if not isinstance(entries, dict) or not entries:
        raise ConfigurationError("At least one named connection is required")
    profiles = {}
    for name, raw in entries.items():
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]*", name
        ):
            raise ConfigurationError("Invalid connection name")
        if isinstance(raw, dict) and raw.get("platform") == "jira_cloud":
            # Jira has its own connection type and loader.
            continue
        if isinstance(raw, dict) and raw.get("platform") == "aws":
            raw = _object(
                raw,
                {
                    "platform",
                    "region",
                    "profile",
                    "domain",
                    "project",
                    "read_only",
                    "sso",
                },
                "connection",
            )
            if not _boolean(raw.get("read_only", True), "read_only"):
                raise ConfigurationError("AWS discovery connections must be read-only")
            for key in ("region", "domain"):
                if not isinstance(raw.get(key), str) or not re.fullmatch(
                    r"[A-Za-z0-9_-]{1,128}", raw[key]
                ):
                    raise ConfigurationError("AWS connection requires a valid " + key)
            aws_profile = raw.get("profile")
            project = raw.get("project")
            if project is not None and (
                not isinstance(project, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", project)
            ):
                raise ConfigurationError("Invalid AWS project ID")
            if aws_profile is not None and (
                not isinstance(aws_profile, str)
                or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,128}", aws_profile)
            ):
                raise ConfigurationError("Invalid AWS profile name")
            sso = raw.get("sso")
            if sso is not None:
                if aws_profile:
                    raise ConfigurationError(
                        "Choose an AWS profile or SSO settings, not both"
                    )
                sso = _object(
                    sso,
                    {"start_url", "region", "account_id", "role_name"},
                    "AWS SSO settings",
                )
                url = sso.get("start_url")
                try:
                    parts = urlsplit(url) if isinstance(url, str) else None
                except ValueError:
                    parts = None
                if (
                    not parts
                    or parts.scheme != "https"
                    or not parts.hostname
                    or parts.username
                    or parts.password
                    or parts.query
                    or parts.fragment
                    or any(c.isspace() or ord(c) < 32 for c in url)
                ):
                    raise ConfigurationError("Invalid IAM Identity Center start URL")
                for key, pattern in (
                    ("region", r"[A-Za-z0-9_-]{1,128}"),
                    ("account_id", r"[0-9]{12}"),
                    ("role_name", r"[A-Za-z0-9_+=,.@-]{1,128}"),
                ):
                    if not isinstance(sso.get(key), str) or not re.fullmatch(
                        pattern, sso[key]
                    ):
                        raise ConfigurationError("Invalid AWS SSO " + key)
            profiles[name] = ConnectionProfile(
                name,
                "aws",
                "",
                "",
                aws_region=raw["region"],
                aws_profile=aws_profile,
                aws_domain=raw["domain"],
                aws_project=project,
                aws_sso_start_url=sso.get("start_url") if sso else None,
                aws_sso_region=sso.get("region") if sso else None,
                aws_sso_account_id=sso.get("account_id") if sso else None,
                aws_sso_role_name=sso.get("role_name") if sso else None,
            )
            continue
        if isinstance(raw, dict) and raw.get("platform") == "databricks":
            raw = _object(
                raw,
                {
                    "platform",
                    "service",
                    "base_url",
                    "workspace_url",
                    "read_only",
                    "auth",
                },
                "connection",
            )
            service = raw.get("service")
            if service not in ("ontos", "unity-catalog", "marketplace"):
                raise ConfigurationError("Unsupported Databricks service")
            auth = _object(raw.get("auth"), {"type"}, "authentication")
            auth_type = auth.get("type")
            if auth_type != "oauth_browser":
                raise ConfigurationError("Unsupported Databricks authentication")
            urls = []
            for key in ("base_url", "workspace_url"):
                url = raw.get(key)
                if key == "base_url" and service != "ontos" and url is None:
                    url = raw.get("workspace_url")
                if not isinstance(url, str) or any(
                    c.isspace() or ord(c) < 32 for c in url
                ):
                    raise ConfigurationError("Invalid Databricks URL")
                try:
                    parts = urlsplit(url)
                    _ = parts.port
                except ValueError:
                    raise ConfigurationError("Invalid Databricks URL") from None
                if (
                    parts.scheme != "https"
                    or not parts.hostname
                    or parts.username
                    or parts.password
                    or parts.query
                    or parts.fragment
                    or parts.path not in ("", "/")
                ):
                    raise ConfigurationError("Databricks URLs must be HTTPS origins")
                urls.append(urlunsplit((parts.scheme, parts.netloc, "", "", "")))
            if service != "ontos" and urls[0] != urls[1]:
                raise ConfigurationError("Databricks workspace service URLs must match")
            profiles[name] = ConnectionProfile(
                name,
                "databricks",
                urls[0],
                "",
                read_only=_boolean(raw.get("read_only", True), "read_only"),
                workspace_url=urls[1],
                databricks_auth=auth_type,
                databricks_service=service,
            )
            continue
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
        if raw.get("platform") not in ("openmetadata", "datahub", "semantics"):
            raise ConfigurationError("Connection adapter is unavailable")
        if raw.get("platform") != "semantics" and (
            "sparql_url" in raw or "sparql_auth" in raw
        ):
            raise ConfigurationError("SPARQL settings require a semantics connection")
        if raw.get("platform") != "semantics" and "search_time_limit_seconds" in raw:
            raise ConfigurationError(
                "Search time limit requires a semantics connection"
            )
        search_time_limit = raw.get("search_time_limit_seconds")
        if search_time_limit is not None and (
            type(search_time_limit) is not int or search_time_limit <= 0
        ):
            raise ConfigurationError("Search time limit must be a positive integer")
        anonymous = raw.get("platform") == "semantics" and raw.get("auth") is None
        auth = _object(
            raw.get("auth") if not anonymous else {"type": "none"},
            (
                {"type", "token", "required"}
                if raw.get("platform") == "semantics"
                else {"type", "token"}
            ),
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
        timeout = http.get(
            "timeout_seconds", 60 if raw["platform"] == "semantics" else 30
        )
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not 0 < timeout <= 300
        ):
            raise ConfigurationError(
                "HTTP timeout must be greater than 0 and at most 300 seconds"
            )
        if raw["platform"] != "semantics" and "retry_delay_seconds" in http:
            raise ConfigurationError("Retry delay requires a semantics connection")
        retry_delay = http.get("retry_delay_seconds", 1)
        if (
            isinstance(retry_delay, bool)
            or not isinstance(retry_delay, (int, float))
            or not 0 <= retry_delay <= 300
        ):
            raise ConfigurationError("Retry delay must be between 0 and 300 seconds")
        verify = _boolean(http.get("verify_tls", True), "verify_tls")
        insecure = _boolean(
            http.get("allow_insecure_http", False), "allow_insecure_http"
        )
        read_only = _boolean(raw.get("read_only", True), "read_only")
        if raw["platform"] == "semantics" and not read_only:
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
        profiles[name] = ConnectionProfile(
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
    if not profiles:
        raise ConfigurationError("No platform connections configured")
    default = root.get("default_connection")
    if default is not None and (not isinstance(default, str) or default not in entries):
        raise ConfigurationError("Default connection is not configured")
    return IntegrationConfig(profiles, default)
