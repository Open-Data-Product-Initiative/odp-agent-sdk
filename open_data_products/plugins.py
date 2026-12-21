"""Public workspace services for independently distributed plugins."""

from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Optional, Sequence, Tuple, Union
from urllib.parse import urlsplit
import ipaddress
import re

import yaml

from .integrations.config import ConnectionProfile
from .integrations.config import (
    IntegrationError,
    ConfigurationError as IntegrationConfigurationError,
    _UniqueLoader,
)

PLUGIN_API_VERSION = "1.0"


class PluginError(IntegrationError):
    """A sanitized plugin service error."""

    code = "plugin_error"


class WorkspaceNotFoundError(PluginError):
    code = "workspace_not_found"


class WorkspaceFormatError(PluginError):
    code = "workspace_format"


class ConfigurationError(PluginError, IntegrationConfigurationError):
    code = "configuration_error"


class ConnectionNotSelectedError(ConfigurationError):
    code = "connection_not_selected"


class ConnectionTypeError(ConfigurationError):
    code = "connection_type"


class ReadOnlyConnectionError(PluginError):
    code = "read_only_connection"


class CredentialError(PluginError):
    code = "credential_error"


class LLMConfigurationError(ConfigurationError):
    code = "llm_configuration"


class ProviderError(PluginError):
    code = "provider_error"


class CompatibilityError(PluginError):
    code = "compatibility_error"


_CONNECTION_PROVIDER_GROUP = "open_data_products.connection_providers"
_BUILT_IN_PLATFORMS = frozenset(
    ("aws", "databricks", "datahub", "openmetadata", "semantics")
)


def _provider_entries():
    entries = metadata.entry_points()
    if hasattr(entries, "select"):
        return tuple(entries.select(group=_CONNECTION_PROVIDER_GROUP))
    return tuple(entries.get(_CONNECTION_PROVIDER_GROUP, ()))


def list_connection_providers() -> Tuple[str, ...]:
    """List provider identifiers without importing plugin code."""
    return tuple(
        sorted(
            entry.name
            for entry in _provider_entries()
            if isinstance(entry.name, str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", entry.name)
        )
    )


def load_connection_provider(platform: str):
    """Load the selected connection provider, rejecting duplicates."""
    if not isinstance(platform, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", platform
    ):
        raise ConfigurationError("Invalid connection provider identifier")
    entries = [entry for entry in _provider_entries() if entry.name == platform]
    if not entries:
        raise ConfigurationError("Connection provider is not installed: " + platform)
    if len(entries) != 1:
        raise ConfigurationError("Found multiple connection providers for " + platform)
    try:
        provider = entries[0].load()
        if isinstance(provider, type):
            provider = provider()
        if getattr(provider, "platform", None) != platform or not callable(
            getattr(provider, "validate", None)
        ):
            raise ValueError("invalid provider")
    except Exception:
        raise ConfigurationError(
            "Cannot load connection provider: " + platform
        ) from None
    return provider


def _freeze_settings(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str) or re.search(
                r"password|secret|token|api[_-]?key|license[_-]?key", key, re.I
            ):
                raise ConfigurationError(
                    "Connection settings must not contain credentials"
                )
            result[key] = _freeze_settings(item)
        return MappingProxyType(result)
    if isinstance(value, list):
        return tuple(_freeze_settings(item) for item in value)
    if isinstance(value, str):
        if "://" in value:
            try:
                parts = urlsplit(value)
                if parts.username or parts.password or parts.query or parts.fragment:
                    raise ConfigurationError(
                        "Connection endpoint must not contain credentials or query values"
                    )
            except ValueError:
                raise ConfigurationError("Invalid connection endpoint") from None
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise ConfigurationError("Connection provider returned invalid settings")


def _external_connection(name, raw):
    if not isinstance(raw, dict) or set(raw) - {
        "platform",
        "service",
        "read_only",
        "settings",
        "auth",
    }:
        raise ConfigurationError("Invalid plugin connection fields")
    platform = raw.get("platform")
    provider = load_connection_provider(platform)
    read_only = raw.get("read_only", True)
    if not isinstance(read_only, bool):
        raise ConfigurationError("read_only must be a boolean")
    service = raw.get("service")
    if service is not None and (not isinstance(service, str) or not service):
        raise ConfigurationError("Invalid connection service")
    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        raise ConfigurationError("Plugin connection settings must be a mapping")
    # Reject credential-like fields before invoking plugin validation.
    _freeze_settings(settings)
    try:
        validated = provider.validate(settings)
    except Exception:
        raise ConfigurationError("Connection provider rejected the settings") from None
    if not isinstance(validated, dict):
        raise ConfigurationError("Connection provider must return a mapping")
    safe_settings = _freeze_settings(validated)
    auth = raw.get("auth")
    source, env, service_name, account = "none", "", None, None
    if auth is not None:
        if (
            not isinstance(auth, dict)
            or set(auth) != {"type", "token"}
            or auth.get("type") != "bearer_token"
            or not isinstance(auth.get("token"), dict)
        ):
            raise ConfigurationError("Invalid credential reference")
        token = auth["token"]
        source = token.get("source")
        if (
            source == "env"
            and set(token) == {"source", "name"}
            and isinstance(token.get("name"), str)
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token["name"])
        ):
            env = token["name"]
        elif (
            source in ("keychain", "keyring")
            and set(token) == {"source", "service", "account"}
            and all(
                isinstance(token.get(k), str)
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}", token[k])
                for k in ("service", "account")
            )
        ):
            service_name, account = token["service"], token["account"]
        else:
            raise ConfigurationError("Invalid credential reference")
    profile = ConnectionProfile(
        name,
        platform,
        "",
        env,
        read_only=read_only,
        token_source=source,
        keychain_service=service_name,
        keychain_account=account,
    )
    return PluginConnection(name, platform, service, read_only, safe_settings, profile)


@dataclass(frozen=True)
class PluginData:
    """Resolve paths in one plugin-owned workspace namespace."""

    root: Path

    def path(self, *parts: str) -> Path:
        """Resolve a relative path without creating files."""
        for part in parts:
            if not isinstance(part, str) or not part or Path(part).is_absolute():
                raise PluginError("Plugin data path must be relative")
            if any(value in ("..", ".") for value in Path(part).parts):
                raise PluginError("Plugin data path cannot traverse directories")
        target = self.root.joinpath(*parts)
        resolved_root = self.root.resolve()
        # Reject symlinks even if they currently point within the namespace.
        workspace_root = self.root.parent.parent.parent
        candidate = workspace_root
        for component in target.relative_to(workspace_root).parts:
            candidate = candidate / component
            if candidate.is_symlink():
                raise PluginError("Plugin data paths cannot contain symbolic links")
        try:
            target.resolve().relative_to(resolved_root)
        except ValueError:
            raise PluginError("Plugin data path escapes its namespace") from None
        return target


@dataclass(frozen=True)
class PluginConnection:
    """Immutable connection details without resolved secrets."""

    name: str
    platform: str
    service: Optional[str]
    read_only: bool
    settings: Mapping[str, object]
    _profile: object = field(repr=False, compare=False)

    @property
    def base_url(self) -> str:
        return str(self.settings.get("base_url") or "")

    @property
    def workspace_url(self) -> Optional[str]:
        value = self.settings.get("workspace_url")
        return value if isinstance(value, str) else None

    @property
    def databricks_service(self) -> Optional[str]:
        return self.service

    @property
    def timeout_seconds(self) -> float:
        return float(self.settings.get("timeout_seconds", 30))

    def require_write_access(self) -> None:
        """Reject remote mutations for a read-only profile."""
        if self.read_only:
            raise ReadOnlyConnectionError("The connection is configured read-only")


@dataclass(frozen=True, repr=False)
class CredentialHandle:
    """Resolve a connection credential only when requested."""

    _profile: object

    def __repr__(self) -> str:
        return "<CredentialHandle>"

    def token(self) -> str:
        """Resolve a bearer token without storing it on the handle."""
        try:
            return self._profile.token()
        except IntegrationError as exc:
            raise CredentialError(str(exc)) from None


class ConnectionService:
    """Select existing SDK-managed connection profiles."""

    def __init__(self, root: Path, config: Optional[Path]):
        self._root = root
        self._config = config

    def _configuration_selection(self):
        config = self._config
        selection = {}
        selection_path = self._root / ".open-data-products" / "integrations.yaml"
        if config is None and selection_path.is_file():
            try:
                selection = yaml.load(
                    selection_path.read_text(encoding="utf-8"), Loader=_UniqueLoader
                )
            except (OSError, UnicodeError, yaml.YAMLError, IntegrationError):
                raise ConfigurationError(
                    "Cannot read workspace connection selection"
                ) from None
            if (
                not isinstance(selection, dict)
                or set(selection) != {"config", "connection"}
                or not all(
                    isinstance(selection.get(k), str) and selection[k]
                    for k in ("config", "connection")
                )
            ):
                raise ConfigurationError("Invalid workspace connection selection")
        configured = config or selection.get("config") or "connections.yaml"
        path = Path(configured).expanduser()
        if not path.is_absolute():
            path = self._root / path
        return path, selection

    def settings(self):
        """Read the selected connections file for workspace-wide settings."""
        from .configuration import parse_configuration_mapping, read_configuration_file

        path, _ = self._configuration_selection()
        try:
            data = parse_configuration_mapping(
                read_configuration_file(path), "connection configuration"
            )
            if data and (type(data.get("version")) is not int or data["version"] != 1):
                raise ValueError("Unsupported connection configuration version")
            return data
        except (ValueError, OSError, IntegrationError):
            raise ConfigurationError("Invalid connection configuration") from None

    def select(
        self, name: Optional[str] = None, expected_platform: Optional[str] = None
    ) -> PluginConnection:
        """Select and validate a profile without network access."""
        from ._guided_handoff import _resolve_discovery_profile

        path, selection = self._configuration_selection()
        if not path.is_file():
            raise ConfigurationError(
                "Connection configuration is required; run open-data-products config setup"
            )
        try:
            root = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueLoader)
            default = root.get("default_connection") if isinstance(root, dict) else None
        except (OSError, UnicodeError, yaml.YAMLError, IntegrationError):
            raise ConfigurationError("Cannot read connection configuration") from None
        selected = name or selection.get("connection") or default
        if not selected:
            raise ConnectionNotSelectedError("Select a platform connection by name")
        if (
            not isinstance(root, dict)
            or set(root) - {"version", "default_connection", "connections", "storage"}
            or type(root.get("version")) is not int
            or root.get("version") != 1
            or not isinstance(root.get("connections"), dict)
        ):
            raise ConfigurationError("Invalid connection registry")
        raw = root["connections"].get(selected)
        if not isinstance(raw, dict):
            raise ConnectionNotSelectedError(
                "The selected connection is not configured"
            )
        if not isinstance(raw.get("platform"), str):
            raise ConfigurationError("Invalid connection platform")
        if expected_platform and raw.get("platform") != expected_platform:
            raise ConnectionTypeError(
                "The selected connection has a different platform"
            )
        if raw.get("platform") not in _BUILT_IN_PLATFORMS:
            return _external_connection(selected, raw)
        try:
            profile = _resolve_discovery_profile(str(path), selected)
        except IntegrationError as exc:
            raise ConfigurationError(str(exc)) from None
        if expected_platform and profile.platform != expected_platform:
            raise ConnectionTypeError(
                "The selected connection has a different platform"
            )
        keys = (
            "base_url",
            "workspace_url",
            "databricks_auth",
            "timeout_seconds",
            "verify_tls",
            "allow_insecure_http",
            "ca_bundle",
            "aws_region",
            "aws_profile",
            "aws_domain",
            "aws_project",
            "sparql_url",
        )
        settings = MappingProxyType(
            {
                key: getattr(profile, key)
                for key in keys
                if getattr(profile, key, None) is not None
            }
        )
        return PluginConnection(
            profile.name,
            profile.platform,
            profile.databricks_service,
            profile.read_only,
            settings,
            profile,
        )

    def credentials(self, connection: PluginConnection) -> CredentialHandle:
        """Return a lazy credential handle for a selected profile."""
        if not isinstance(connection, PluginConnection):
            raise ConfigurationError("A selected connection is required")
        return CredentialHandle(connection._profile)


@dataclass(frozen=True)
class GenerationResult:
    text: str
    provider: str
    model: str
    usage: Optional[Mapping[str, object]] = None


@dataclass(frozen=True)
class PluginLLM:
    """Resolved generation configuration with lazy client creation."""

    provider: str
    model: str
    _settings: object = field(repr=False)

    def generate(
        self, *, prompt: str, purpose: str, allow_external: bool = False
    ) -> GenerationResult:
        """Generate text after checking whether external access is authorized."""
        from .generation import create_generation_client

        if (
            not isinstance(prompt, str)
            or not isinstance(purpose, str)
            or not purpose.strip()
        ):
            raise LLMConfigurationError("A prompt and purpose are required")
        url = self._settings.base_url
        external = False
        if url:
            host = urlsplit(url).hostname
            try:
                local = bool(
                    host
                    and (
                        host.lower() == "localhost"
                        or ipaddress.ip_address(host).is_loopback
                    )
                )
            except ValueError:
                local = False
            external = not local
        if external and allow_external is not True:
            raise ProviderError("External LLM access requires allow_external=True")
        try:
            client = create_generation_client(self._settings)
            value = client(prompt, self.model)
        except Exception:
            raise ProviderError(
                "LLM generation failed; check provider configuration and access"
            ) from None
        if not isinstance(value, str):
            raise ProviderError("LLM provider returned an invalid result")
        return GenerationResult(value, self.provider, self.model)


class LLMService:
    """Select a configured generation provider and model."""

    def __init__(self, config: Path):
        self._config = config

    def select(
        self,
        *,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        require: Sequence[str] = (),
    ) -> PluginLLM:
        """Resolve generation settings without contacting a provider."""
        from .generation import resolve_generation_settings, validate_config

        if set(require) - {"text_generation"}:
            raise LLMConfigurationError("Requested LLM capabilities are unsupported")
        if not self._config.is_file():
            raise LLMConfigurationError(
                "LLM configuration is required; run open-data-products config setup"
            )
        try:
            validation = validate_config(config_path=self._config)
            if not validation["valid"]:
                # Validation returns a list of human-readable errors.
                raise LLMConfigurationError("Invalid LLM configuration")
            settings = resolve_generation_settings(
                config_path=self._config, provider=provider, model=model
            )
        except LLMConfigurationError:
            raise
        except (ValueError, OSError, yaml.YAMLError):
            raise LLMConfigurationError("Invalid LLM configuration") from None
        return PluginLLM(settings.provider, settings.model, settings)


@dataclass(frozen=True)
class Workspace:
    """Workspace context providing shared plugin services."""

    root: Path
    connections: ConnectionService
    llm: LLMService

    @property
    def storage(self):
        """Resolve workspace-scoped storage without creating a database."""
        import hashlib
        from .persistence import StorageError, StorageProfile, StoreManager

        marker = self.root / ".open-data-products" / "workspace.yaml"
        if marker.is_file():
            try:
                prior = yaml.load(
                    marker.read_text(encoding="utf-8"), Loader=_UniqueLoader
                )
                if isinstance(prior, dict) and ({"storage", "semantics"} & set(prior)):
                    raise StorageError(
                        "MIGRATION_REQUIRED",
                        "Move storage to connections.yaml and Semantics settings to the plugin configuration",
                    )
            except StorageError:
                raise
            except (OSError, UnicodeError, yaml.YAMLError, IntegrationError):
                raise StorageError(
                    "INVALID_RECORD", "Invalid workspace metadata"
                ) from None
        try:
            settings = self.connections.settings().get("storage", {})
            if not isinstance(settings, dict) or set(settings) - {
                "path",
                "journal_mode",
                "busy_timeout_ms",
                "max_cache_entries",
                "max_cache_bytes",
                "workspace",
            }:
                raise ValueError("Invalid storage settings")
        except (ValueError, IntegrationError):
            raise StorageError(
                "INVALID_RECORD", "Invalid connection storage settings"
            ) from None
        settings = dict(settings)
        workspace_key = settings.pop("workspace", None) or (
            "ws-" + hashlib.sha256(str(self.root).encode("utf-8")).hexdigest()
        )
        return StoreManager(StorageProfile(**settings), workspace=workspace_key)

    def plugin_data(self, plugin_id: str) -> PluginData:
        """Return a plugin-specific workspace namespace."""
        if not isinstance(plugin_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", plugin_id
        ):
            raise PluginError("Invalid plugin identifier")
        return PluginData(self.root / ".open-data-products" / "plugins" / plugin_id)


def open_workspace(
    path: Union[str, Path] = ".",
    *,
    connections_file: Optional[Union[str, Path]] = None,
    llm_config_file: Optional[Union[str, Path]] = None,
) -> Workspace:
    """Open an existing workspace without creating files or contacting services."""
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise WorkspaceNotFoundError("Workspace directory does not exist")
    metadata_dir = root / ".open-data-products"
    marker = metadata_dir / "workspace.yaml"
    if metadata_dir.is_symlink() or marker.is_symlink():
        raise WorkspaceFormatError("Workspace metadata cannot be a symbolic link")
    if marker.exists():
        try:
            if not marker.is_file() or marker.stat().st_size > 1024 * 1024:
                raise WorkspaceFormatError("Invalid workspace metadata")
            data = yaml.load(marker.read_text(encoding="utf-8"), Loader=_UniqueLoader)
            if (
                not isinstance(data, dict)
                or type(data.get("version")) is not int
                or data["version"] != 1
            ):
                raise WorkspaceFormatError("Unsupported workspace metadata version")
        except WorkspaceFormatError:
            raise
        except (OSError, UnicodeError, yaml.YAMLError, IntegrationError):
            raise WorkspaceFormatError("Invalid workspace metadata") from None
    config = (
        Path(connections_file).expanduser() if connections_file is not None else None
    )
    llm = (
        Path(llm_config_file).expanduser()
        if llm_config_file is not None
        else Path("generation.config.yaml")
    )
    if not llm.is_absolute():
        llm = root / llm
    return Workspace(root, ConnectionService(root, config), LLMService(llm))


def load_yaml_document(source: Union[str, bytes]) -> object:
    """Load a YAML document while rejecting duplicate or invalid mapping keys."""
    try:
        return yaml.load(source, Loader=_UniqueLoader)
    except (yaml.YAMLError, IntegrationError, UnicodeError):
        raise ConfigurationError("Cannot parse YAML document") from None


def load_unambiguous_yaml(source: str) -> object:
    """Load a document while rejecting aliases, duplicates and deep nesting."""
    from .integrations._source import _load_unambiguous_yaml

    return _load_unambiguous_yaml(source)


def resolve_product_contract(
    document: object, source_path: Optional[str]
) -> Optional[str]:
    """Resolve an inline or linked ODCS source; remote references may use the network."""
    from .integrations._source import _resolve_product_contract

    return _resolve_product_contract(document, source_path)


def check_json_keys(value: object) -> None:
    """Reject values that cannot be safely preserved as JSON."""
    from .integrations._serialization import _check_json_keys

    _check_json_keys(value)


def default_environment_file(explicit):
    """Select the optional environment file used by local plugin commands."""
    from ._guided_handoff import _default_env_file

    return _default_env_file(explicit)


def load_environment_file(path):
    """Load validated environment assignments without overwriting existing values."""
    from ._guided_handoff import _load_env_file

    return _load_env_file(path)


def confirm_action(prompt):
    """Ask for explicit confirmation on an interactive terminal."""
    from ._guided_handoff import _confirm

    return _confirm(prompt)


def safe_terminal_text(value):
    """Escape terminal controls in untrusted text."""
    from ._guided_handoff import _safe_display

    return _safe_display(value)


def mcp_json_envelope(payload):
    """Return a JSON MCP content envelope."""
    from .mcp._response import json_envelope

    return json_envelope(payload)


def guard_mcp_handler(handler):
    """Wrap a plugin MCP handler with sanitized error reporting."""
    from .mcp._handover import _guard

    return _guard(handler)
