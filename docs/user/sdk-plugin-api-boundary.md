# SDK plugin boundary and public API

**Status: development implementation, not a published release.** The workspace, connection and LLM services, generic connection-provider discovery, and independent Databricks CLI and MCP implementation are present on the accompanying development branches. They require compatible source builds. Development licensing clients exist in the professional Databricks, Jira and Semantics repositories; production licensing and release distribution remain unfinished.

**Distribution direction:** Commercial products include assistant skills as well as Python extensions. Every plugin provides its own root command; plugin workflows are not routed through SDK commands. Installing the plugin resolves a compatible SDK dependency in the same Python environment. The Databricks plugin build compiles its implementation into native extension modules; wheels are specific to Python version, operating system and architecture. A separate SDK service is not required.

The SDK and each plugin are independently owned and distributed. A plugin may depend on public SDK services; the SDK must work without knowing that a particular plugin exists. The SDK owns shared workspace services, connections and LLM configuration. Each plugin owns its commands, workflows, platform-specific operations, MCP tools, distribution and licensing.

## Boundary agreement

| Area | SDK responsibility | Plugin responsibility |
| --- | --- | --- |
| Core capabilities | Standards, validation and reusable public services. | Product- and platform-specific behavior. |
| Commands | Own `open-data-products` and supported generic integration contracts. | Own a separate root command and its workflows. |
| MCP | Own its own server and tools. | Own its own MCP server, tools, handlers and safety classifications when MCP is offered. |
| Workspace | Define discovery, opening, format and shared services. | Use those services and own data inside a documented plugin namespace. |
| Connections | Own the shared registry, common setup, selection, validation and credential references. | Reuse compatible profiles; supply platform-specific fields and validation through a generic contract when needed. |
| LLM | Own shared provider/model configuration and a public client interface. | Own prompts, workflows and result validation; request the configured client. |
| Remote actions | Supply reusable services and common guards. | Own platform writes, reviews, execution, outcome handling and platform-specific permissions. |
| Commercial access | Do not implement plugin-specific billing or entitlements. | Own licensing, activation, entitlement and support when the plugin is commercial. |
| Lifecycle | Publish stable, versioned public interfaces and SDK releases. | Declare compatibility and own its extension, assistant skills, guided setup, tests, documentation and releases. |

The SDK should use documented generic integration contracts rather than hard-code a specific plugin to register commands, route MCP calls or perform work. Plugins must not import private SDK modules or monkey-patch SDK behavior. A missing, incompatible or broken plugin must not prevent the SDK or another plugin from starting or working.

A generic discovery mechanism may list installed plugins using distribution metadata without importing them. A generic MCP aggregator may be introduced later, but neither the SDK nor a plugin depends on it. A plugin with MCP support owns its server; a plugin without MCP support does not need one. Assistant skills, Python distribution installation, MCP server connections and commercial activation are separate steps in one guided product setup.

### Databricks scope

For Databricks, discovery, reads, comparisons and local exports stay open source. The professional plugin owns Ontos remote creation, updates, versions, deletion and contract association. OpenMetadata and DataHub remain in their current open SDK scope, including their existing reviewed writes; additional professional capabilities require a separate implementation and boundary. Other platforms require their own boundary decisions.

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

1. Choose a unique marketplace plugin ID and distribution name. The independent command root is the lowercase plugin name with spaces replaced by hyphens (for example, `Professional Jira` becomes `professional-jira`). Use the same canonical slug for the marketplace ID and command root; limit the slug to ASCII letters, digits and single hyphens, starting and ending with a letter or digit. Check uniqueness after Python distribution-name normalization and check the executable name separately. Marketplace uniqueness cannot guarantee uniqueness across other indexes or commands already on the customer’s PATH; installation and release checks must detect and report collisions rather than silently claim the name.
2. Declare compatible SDK and plugin API versions in the plugin's distribution. Import only the public SDK services needed by the plugin.
3. Open the existing workspace using `open_workspace()`. Request `plugin_data("acme-quality")` for plugin-owned files and use shared connections and LLM services only when needed.
4. Select an existing connection by name and expected platform. If the platform is new, the plugin can provide a connection provider through the generic metadata contract when that contract is implemented. It must not require a plugin-named branch in SDK code.
5. Implement the plugin's own business workflows, remote-action safeguards, licensing if applicable, and an MCP server if appropriate. Commercial products also include assistant skills and guided setup.
6. Test the SDK without this plugin, the plugin with supported SDK versions, incompatible versions, and coexistence with another plugin. Installation of this plugin must not change another plugin's behavior.

```python
# Illustrative second plugin.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
plugin_data = workspace.plugin_data("acme-quality")
connection = workspace.connections.select(
    name="quality-target", expected_platform="example-platform"
)
connection.require_write_access()
# The plugin owns its review, entitlement and remote operation.
```

`acme-quality`, `quality-target` and `example-platform` are example identifiers. The SDK API accepts identifiers; it does not hardcode these values. A plugin that needs no connection or LLM simply does not call those services. A plugin using an already supported platform reuses the existing profile and does not register a duplicate provider. Generic provider selection uses the `open_data_products.connection_providers` entry-point group.

## Public API

The SDK exposes a versioned plugin-facing namespace. In accordance with the SDK's public API convention, new public exports must be listed explicitly in `open_data_products/__init__.py`.

```python
# Development API: requires the accompanying SDK source build.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
workspace.connections
workspace.llm
workspace.plugin_data
```

The workspace context provides services. Opening it does not discover, load or activate plugins.

### Workspace

```python
# Development API: requires the accompanying SDK source build.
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
- A missing workspace directory raises `WorkspaceNotFoundError`. Missing optional configuration is reported when the corresponding service is used. Existing workspaces without a marker remain usable. If `.open-data-products/workspace.yaml` exists, its integer `version` must be `1`; unsupported or invalid metadata raises `WorkspaceFormatError` without modifying files. Opening does not create or migrate a marker.
- Plugin identifiers use a documented restricted format and are unique. `data.path()` rejects absolute paths, parent traversal and escapes from the namespace; resolving a path does not create it.
- The SDK provides safe shared-write operations with target validation and conflict detection. Absolute paths must not be emitted in public MCP tool responses.

### Connections

```python
# Development API: requires the accompanying SDK source build.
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

The provider contract is:

```python
class ConnectionProvider:
    platform: str

    def validate(self, settings):
        """Validate platform-specific settings without network access."""

    def setup(self, current):
        """Optionally guide the user through platform-specific fields."""
```

For a new platform, a plugin may provide a platform connection provider through generic distribution metadata. The SDK lists provider metadata without importing code and loads only the provider the user selects for setup or validation. A provider owns platform-specific fields; the SDK owns common profile fields, storage and credential references. Duplicate identifiers fail explicitly. If a provider is missing, preserve its profile data and report a clear error when it is used. Setup is optional when a valid profile already exists. Register a provider under the `open_data_products.connection_providers` entry-point group using its platform ID as the entry-point name. `validate(settings)` returns a validated non-secret settings mapping. New provider profiles use common `platform`, `service`, `read_only`, `settings` and optional bearer-token `auth` fields. Environment-variable and Keychain credential references remain SDK-managed. A provider may also implement `setup(current)` to return its platform-specific settings. `open-data-products config connections add` lists installed providers without importing them, loads only the selected provider, gathers the common name, read-only mode and optional credential reference, then reviews and saves the shared profile. Existing provider profiles can be edited through the same SDK setup flow. Providers without `setup` remain usable with a valid manually configured profile.

For example, a new plugin registers its provider in its own `pyproject.toml`:

```toml
[project.entry-points."open_data_products.connection_providers"]
example-platform = "example_plugin.connections:ExampleProvider"
```

A shared connection can then use its platform ID without SDK platform-specific code:

```yaml
version: 1
default_connection: example
connections:
  example:
    platform: example-platform
    read_only: true
    settings:
      endpoint: https://example.test
    auth:
      type: bearer_token
      token:
        source: env
        name: EXAMPLE_PLATFORM_TOKEN
```

The SDK returns the validated settings as an immutable view and resolves the referenced token only when requested. The provider validates its own fields without contacting the service. The SDK rejects credential-like keys in `settings`; credential references belong in `auth`.

### Shared command and MCP helpers

The Jira compatibility branch adds public helpers in `open_data_products.plugins`: `default_environment_file`, `load_environment_file`, `confirm_action`, `safe_terminal_text`, `mcp_json_envelope` and `guard_mcp_handler`. They provide shared environment-file validation, terminal-safe display and sanitized MCP error responses without requiring plugins to import private SDK modules. Environment loading does not override existing variables. These helpers are development API until this branch is merged and released; they do not yet make Jira Basic-auth profiles selectable through `workspace.connections`.

### LLM configuration and generation

```python
# Development API: requires the accompanying SDK source build.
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

The plugin-facing API has its own version, `PLUGIN_API_VERSION = "1.0"`, independent of the SDK package version. Additions are compatible within a major version; incompatible changes require a new major version and migration guidance. Each plugin declares supported SDK, API and Python versions. It reports incompatibility when its own command or server starts, without preventing SDK or other-plugin operation. Plugin CLI exit codes and presentation are plugin-owned; stable SDK error codes remain available to automation.

### Example workflow

```python
# Development API: requires the accompanying SDK source build.
from open_data_products.plugins import open_workspace

workspace = open_workspace(path=".")
connection = workspace.connections.select(
    name="ontos", expected_platform="databricks"
)
connection.require_write_access()

# Plugin-owned: check entitlement, validate review and digest,
# authenticate, execute the Ontos action and report its outcome.
```

The [plugin compatibility assessment](plugin-compatibility-assessment.md) records the tested components, limits and open design inputs.

## Inputs for defining the reference plugin

This section collects evidence, existing decisions and candidate acceptance criteria for defining the reference model and plugin. The independent command-root and naming conventions above are decisions; other implementation choices require design and verification. A useful reference would be independently installable, use a fictional platform and test service, contain no real credentials, and demonstrate the production plugin pattern without platform-specific SDK branches. The reference implementation has not yet been created.

| Topic | Input for the reference model |
| --- | --- |
| Identity | One unique marketplace ID and matching executable slug derived from the display name. Declare the Python distribution, import package, console script, provider ID, optional MCP server name and license product ID explicitly; they are separate identifiers even where their text is the same. Reserve names after normalization and check command collisions outside the marketplace too. |
| Distribution | A Python distribution with `[project.scripts]` mapping its root command to its own entry point. Declare supported Python and SDK versions, including `open-data-products>=1.0,<2`, and check the separate plugin API major version at startup. Build and install wheels; native wheels, if used, require a supported-platform matrix. |
| Standalone execution | The executable owns its command parser, help, errors and workflows. It imports only public SDK APIs and starts independently of other plugins; the SDK never imports or dispatches to the plugin by name. A plugin may call SDK library services. |
| Shared services | Open an existing workspace through the public API. Use a plugin-owned namespace for local data; reuse named SDK-managed profiles and credential handles when the chosen auth type is supported. A new platform registers a generic connection provider as shown above; no platform-specific SDK dispatch is added. LLM configuration is shared only if the plugin needs it. |
| Review and writes | Demonstrate a local review that binds the proposed operation, target and input to a digest; require an explicit execute decision and matching digest for simulated mutation. Enforce read-only profiles. A simulated destructive action also requires explicit confirmation. Report partial or unknown outcomes without blindly retrying. |
| Licensing | Licensing is optional to the architecture. A commercial example must make the product identifier, activation, online entitlement checks, credential storage and failure behavior explicit, separate from platform credentials. The SDK and other plugins must remain usable when licensing is unavailable. Use a fake service in the reference tests. |
| MCP | If supplied, the plugin owns its server and tool handlers and exposes it through its own root command, for example `example-plugin serve`. Define input schemas, safe/write/destructive classifications, read-only mode, bounded messages and redacted errors. A reviewed digest does not itself establish human approval. |
| Assistant integration | Supply plugin-owned setup and capability skills and any host manifests, with instructions that distinguish installing a skill, installing a Python distribution, configuring MCP, platform authentication and commercial activation. |
| Documentation | Include installation, version compatibility, commands, configuration, representative workflows, expected errors, supported platforms, licensing state and recovery steps. Clearly label mock integrations and development-only behavior. |

### Candidate reference acceptance tests

1. Build the reference wheel and install it with a supported SDK into an empty environment. Invoke its root command from outside the source checkout and check that installed imports resolve to the wheel. Reject an incompatible SDK and plugin API version clearly.
2. Install two independently named plugins together. Verify their executables, workspace namespaces, connection profiles, licenses and MCP tools do not collide. Uninstall one and confirm the SDK and the other plugin still work and the remaining data is preserved. Exercise normalized distribution-name and executable-name collision checks separately.
3. Verify opening a workspace and selecting a profile make no remote calls and resolve no credentials. Test missing, wrong-platform and read-only profiles; credential failures; duplicate providers; provider validation; and secret-free logs and errors.
4. Exercise review, changed input or target, stale and matching digest, explicit execution, deletion confirmation, partial and uncertain outcomes, and recovery against a deterministic fake platform. Verify an SDK-only installation cannot perform the plugin's professional actions.
5. Where provided, exercise MCP initialization, tool discovery and read-only filtering, malformed arguments, output bounds, secret and path redaction, entitlement failures and independent startup. Test packaging and integration with actual installed artifacts rather than only imports from source.
6. Run supported Python and operating-system combinations in CI, including install, upgrade, uninstall and coexistence. Perform a separate opt-in test against an authorized disposable platform; passing fake-service tests does not prove live platform compatibility.

### Evidence from the compatibility check

A temporary fictional `sample-catalog` distribution was built and installed alongside the Databricks, Jira and Semantics development wheels and a simulated SDK 1.0.0 wheel. Its independently installed command selected a named fictional-platform profile through an entry-point provider and resolved a plugin-owned workspace path. After uninstalling it, the SDK and the other three plugins still imported and `pip check` passed. This demonstrates the basic provider and command boundary in that environment; it did not exercise the reference review, MCP, licensing, platform-write, collision-detection or supported-platform acceptance tests. The temporary example is a test fixture, not the reference plugin.

### Current gaps before calling the pattern complete

- Professional Databricks has an independent root command and MCP server and uses the shared SDK workspace API. Its package and SDK compatibility tests use development builds; live Ontos and production licensing remain release work.
- Professional Jira has its own command and MCP server. Its existing Basic-auth profile is not yet selectable through the shared workspace connection service, whose generic provider flow currently supports bearer-token references. The Jira migration and its public helper APIs are under test on a separate development branch.
- Professional Semantics currently routes professional methods and LLM workflows through SDK Semantics-specific hooks. It must move these actions to `professional-semantics` and remove SDK imports of that named plugin. Its migration is not established by existing passing tests.
- A Professional OpenMetadata implementation was not located in the reviewed repositories. The open integration remains in scope; a professional product needs its own defined capabilities and implementation before compatibility can be tested.
- The four reviewed AWS DataZone, Dawiso, GitHub and OpenSpec professional repositories contain skills and plans, not installable plugin runtimes. They cannot yet pass runtime or clean-wheel checks.
- Marketplace name uniqueness and local executable collision detection are requirements; this document does not establish that either is implemented or enforced across marketplaces or machines.


## Implementation sequence and verification

The current development branches implement workspace opening and plugin-owned paths; connection selection, read-only guard and credential handles; LLM selection and text generation; generic metadata-based connection-provider validation; and the Databricks plugin's independent CLI and MCP server. The SDK does not route to the plugin. Agent execution requires a reviewed digest.

Before a commercial release, publish compatible, distinctly versioned SDK and plugin distributions; validate native wheels for each supported Python/OS/architecture; verify authentication and writes against a disposable Ontos deployment; and implement the separate commercial activation policy. Generic interactive setup supports no credential or bearer-token references in environment variables or Keychain; other platform-specific authentication types require a separately designed extension.

Test the SDK without plugins; supported and incompatible SDK/plugin combinations; multiple plugins installed and removed; shared connection and LLM configuration; read-only and credential failures; and CLI/MCP review and write safeguards. Test installed distributions as well as source checkouts. Live platform tests require an authorized disposable environment. Local tests alone do not prove live compatibility or commercial readiness.
