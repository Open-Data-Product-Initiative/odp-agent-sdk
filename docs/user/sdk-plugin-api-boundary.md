# SDK plugin boundary and public API

**Status: agreed direction and proposed API, not an implemented interface.** This document records the boundary discussed for the Open Data Products SDK and its plugins. Names, examples and signatures below define the intended first API; they are not commands or functions available today. Connection-provider method signatures and their entry-point group remain to be finalized with an implementation.

The SDK and each plugin are independently owned and distributed. A plugin may depend on public SDK services; the SDK must work without knowing that a particular plugin exists. The SDK owns shared workspace services, connections and LLM configuration. Each plugin owns its commands, workflows, platform-specific operations, MCP tools, distribution and licensing.

## Boundary agreement

| Area | SDK responsibility | Plugin responsibility |
| --- | --- | --- |
| Core capabilities | Standards, validation and reusable public services. | Product- and platform-specific behavior. |
| Commands | Own `open-data-products` and all its subcommands. | Own a separate root command and every subcommand; for example, a proposed `professional-databricks` command. |
| MCP | Own its own server and tools. | Own its own MCP server, tools, handlers and safety classifications when MCP is offered. |
| Workspace | Define discovery, opening, format and shared services. | Use those services and own data inside a documented plugin namespace. |
| Connections | Own the shared registry, common setup, selection, validation and credential references. | Reuse compatible profiles; supply platform-specific fields and validation through a generic contract when needed. |
| LLM | Own shared provider/model configuration and a public client interface. | Own prompts, workflows and result validation; request the configured client. |
| Remote actions | Supply reusable services and common guards. | Own platform writes, reviews, execution, outcome handling and platform-specific permissions. |
| Commercial access | Do not implement plugin-specific billing or entitlements. | Own licensing, activation, entitlement and support when the plugin is commercial. |
| Lifecycle | Publish stable, versioned public interfaces and SDK releases. | Declare compatibility and own its independent distribution, tests, documentation and releases. |

The SDK must not import a specific plugin to register commands, route MCP calls or perform work. Plugins must not import private SDK modules or monkey-patch SDK behavior. A missing, incompatible or broken plugin must not prevent the SDK or another plugin from starting or working.

A generic discovery mechanism may list installed plugins using distribution metadata without importing them. A generic MCP aggregator may be introduced later, but neither the SDK nor a plugin depends on it. A plugin with MCP support owns its server; a plugin without MCP support does not need one. Assistant skills, Python distribution installation, MCP server connections and commercial activation are separate concerns.

### Databricks scope

For Databricks, discovery, reads, comparisons and local exports stay open source. The professional plugin owns Ontos remote creation, updates, versions, deletion and contract association. This decision does not automatically set the commercial boundary for other platforms.

Both Databricks distributions use the same SDK-managed named connection, authentication configuration and `read_only` setting. Plugin installation or activation does not grant Databricks or Ontos permissions.

### Shared data and safety

A plugin owns only its namespace in a shared workspace. It preserves unknown workspace and profile data, does not modify another plugin's private files, and leaves its data in place when uninstalled unless the user explicitly deletes it. Shared configuration updates use SDK operations with validation and conflict detection. Workspace and plugin data formats have separate version and migration rules; an unsupported format must fail without changing files.

Credentials are referenced through SDK-managed mechanisms and resolved only when needed. They are not duplicated into plugin configuration, repository files or logs. Plugins are trusted code: the API cannot prevent a malicious plugin from misusing credentials it needs to perform an operation.

Remote writes require an explicit execution decision. The intended workflow produces a review summary and digest tied to source, target and proposed change; execution requires the matching digest. Destructive operations also require explicit permanent-deletion confirmation. Agent mode may be noninteractive but must not bypass that boundary. Partial or uncertain outcomes must be reported without silently retrying a potentially completed operation.

### Commercial activation

A commercial plugin owns its entitlement and activation behavior, separately from platform authentication. The proposed initial policy checks entitlement online before a commercial operation; missing, expired or revoked entitlement, or an unavailable licensing service, stops that operation with a clear error while leaving SDK reads and other plugins usable. Secure storage, activation binding, key-reuse protection and recovery remain implementation decisions. A license key by itself does not prevent reuse.

Separate packaging does not determine whether a plugin is open source or proprietary. Existing Apache-2.0 copies retain rights already granted. Actual license, ownership, new proprietary work and support terms must be stated explicitly; no activation or payment enforcement is implied by this document.

## Reusable pattern for any plugin

Databricks names in this document are examples, not reserved SDK commands or required SDK code. Another plugin follows the same pattern using its own identifiers:

1. Choose a unique plugin ID, distribution name and root command, such as `acme-quality`. The plugin owns the executable and its subcommands; the SDK does not maintain a list of them.
2. Declare compatible SDK and plugin API versions in the plugin's distribution. Import only the public SDK services needed by the plugin.
3. Open the existing workspace using `open_workspace()`. Request `plugin_data("acme-quality")` for plugin-owned files and use shared connections and LLM services only when needed.
4. Select an existing connection by name and expected platform. If the platform is new, the plugin can provide a connection provider through the generic metadata contract when that contract is implemented. It must not require a plugin-named branch in SDK code.
5. Implement the plugin's own business workflows, remote-action safeguards, licensing if applicable, and optionally its own MCP server and assistant skills.
6. Test the SDK without this plugin, the plugin with supported SDK versions, incompatible versions, and coexistence with another plugin. Installation of this plugin must not change another plugin's behavior.

```python
# Illustrative second plugin; proposed SDK API, not implemented.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
plugin_data = workspace.plugin_data("acme-quality")
connection = workspace.connections.select(
    name="quality-target", expected_platform="example-platform"
)
connection.require_write_access()
# The plugin owns its review, entitlement and remote operation.
```

`acme-quality`, `quality-target` and `example-platform` are example identifiers. The SDK API accepts identifiers; it does not hardcode these values. A plugin that needs no connection or LLM simply does not call those services. A plugin using an already supported platform reuses the existing profile and does not register a duplicate provider. Generic connection-provider discovery is planned, not available through this proposed API yet.

## Proposed public API

The SDK will expose a versioned plugin-facing namespace. In accordance with the SDK's public API convention, new public exports must be listed explicitly in `open_data_products/__init__.py`.

```python
# Proposed API: not implemented.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
workspace.connections
workspace.llm
workspace.plugin_data
```

The workspace context provides services. Opening it does not discover, load or activate plugins.

### Workspace

```python
# Proposed API: not implemented.
workspace = open_workspace(
    path=".",
    connections_file=None,
    llm_config_file=None,
)

data = workspace.plugin_data("professional-databricks")
review_path = data.path("reviews", "review.json")
```

- `path` is an explicit workspace directory, defaulting to the current directory. Opening an existing workspace does not create files, contact services, resolve credentials or load plugins.
- An explicit configuration file override applies to that invocation and takes precedence over workspace defaults. Existing `connections.yaml` and `generation.config.yaml` conventions remain supported.
- A missing workspace directory raises `WorkspaceNotFoundError`. Missing optional configuration is reported when the corresponding service is used.
- Plugin identifiers use a documented restricted format and are unique. `data.path()` rejects absolute paths, parent traversal and escapes from the namespace; resolving a path does not create it.
- The SDK provides safe shared-write operations with target validation and conflict detection. Absolute paths must not be emitted in public MCP tool responses.

### Connections

```python
# Proposed API: not implemented.
connection = workspace.connections.select(
    name="ontos",
    expected_platform="databricks",
)
connection.require_write_access()
credentials = workspace.connections.credentials(connection)
```

- Selection uses the SDK-managed connection registry. An omitted name uses the configured default; no unambiguous default raises `ConnectionNotSelectedError`.
- `expected_platform` is optional; a mismatch raises `ConnectionTypeError`. Selection validates configuration without network access or credential resolution.
- The returned profile is a read-only view exposing `name`, `platform`, `service`, `read_only` and validated non-secret platform-specific `settings`. `read_only` defaults to true when omitted.
- `require_write_access()` raises `ReadOnlyConnectionError` on a read-only profile. A plugin calls it before every remote mutation. It does not establish platform permissions or commercial entitlement, and it is a plugin contract rather than a sandbox.
- `credentials()` returns an SDK-managed handle. Credential resolution occurs when authentication is requested; diagnostic output and string representations must not expose secrets. Existing environment-variable and Keychain references and Databricks browser OAuth must be supported.

A proposed provider contract is:

```python
# Proposed API: exact signatures are not finalized.
class ConnectionProvider:
    platform: str

    def validate(self, settings):
        """Validate platform-specific settings without network access."""

    def setup(self, current):
        """Optionally guide the user through platform-specific fields."""
```

For a new platform, a plugin may provide a platform connection provider through generic distribution metadata. The SDK lists provider metadata without importing code and loads only the provider the user selects for setup or validation. A provider owns platform-specific fields; the SDK owns common profile fields, storage and credential references. Duplicate identifiers fail explicitly. If a provider is missing, preserve its profile data and report a clear error when it is used. Setup is optional when a valid profile already exists. The exact provider API and entry-point group remain to be finalized and tested with a real new platform.

### LLM configuration and generation

```python
# Proposed API: not implemented.
llm = workspace.llm.select(
    provider=None,
    model=None,
    require=("text_generation",),
)
result = llm.generate(
    prompt="Summarize the supplied product description.",
    purpose="Prepare a product handover",
    allow_external=True,
)
```

- No override selects the workspace's configured provider and model. Explicit overrides apply only to the invocation and never silently change defaults.
- Selection performs no network call or credential resolution. Required capabilities that are unsupported or cannot be established produce a clear error. No silent provider/model substitution is allowed.
- The SDK handles provider-specific client behavior and credential resolution. The plugin owns prompts, inputs, interpretation and validation.
- `allow_external=True` explicitly permits sending content to an external provider. A workflow discloses what it sends and obtains any required user decision; local provider endpoint and behavior must also be clear.
- Results provide `text`, `provider`, `model` and optional provider-reported `usage`. Errors are typed and redacted. Generated output is not automatically correct or approved.
- A plugin that does not use an LLM works without LLM configuration. Structured output, streaming, embeddings and tool calls are separate capabilities to specify when needed.

### Errors and compatibility

All plugin-facing errors inherit from `PluginError` and expose stable error codes and safe messages. The first contract covers:

| Error | Meaning |
| --- | --- |
| `WorkspaceNotFoundError` | Workspace does not exist. |
| `WorkspaceFormatError` | Workspace or plugin data version is unsupported. |
| `ConfigurationError` | Required configuration is missing or invalid. |
| `ConnectionNotSelectedError` | No connection was selected or defaulted. |
| `ConnectionTypeError` | The profile does not match the requested platform. |
| `ReadOnlyConnectionError` | A remote write was requested on a read-only profile. |
| `CredentialError` | A credential reference cannot be resolved or used. |
| `LLMConfigurationError` | LLM settings are missing, invalid or incompatible. |
| `ProviderError` | The configured external provider failed. |
| `CompatibilityError` | SDK and plugin API versions are incompatible. |

The plugin-facing API has its own version, proposed as `PLUGIN_API_VERSION = "1.0"`, independent of the SDK package version. Additions are compatible within a major version; incompatible changes require a new major version and migration guidance. Each plugin declares supported SDK, API and Python versions. It reports incompatibility when its own command or server starts, without preventing SDK or other-plugin operation. Plugin CLI exit codes and presentation are plugin-owned; stable SDK error codes remain available to automation.

### Example workflow

```python
# Proposed API: not implemented.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
connection = workspace.connections.select(
    name="ontos", expected_platform="databricks"
)
connection.require_write_access()

# Plugin-owned: check entitlement, validate review and digest,
# authenticate, execute the Ontos action and report its outcome.
```

## Implementation sequence and verification

1. Define the public interfaces and typed errors; add workspace opening and plugin-owned paths.
2. Add shared connection selection, immutable profile views, read-only guard and credential handles sufficient for existing Databricks authentication.
3. Add shared LLM selection and text-generation client access.
4. Migrate Databricks to its own root command and MCP server, remove SDK imports of the plugin, and replace its private SDK imports with the public API. Align agent mode with the review-and-execute requirement.
5. Add generic connection-provider registration when tested against a real new platform; it is not a prerequisite for using the existing Databricks profile.

Test the SDK without plugins; supported and incompatible SDK/plugin combinations; multiple plugins installed and removed; shared connection and LLM configuration; read-only and credential failures; and CLI/MCP review and write safeguards. Test installed distributions as well as source checkouts. Live platform tests require an authorized disposable environment. Local tests alone do not prove live compatibility or commercial readiness.
