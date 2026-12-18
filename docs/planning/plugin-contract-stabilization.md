# SDK and plugin contract stabilization

Status: implementation proposal and current-state audit; the contract and offline licensing described below are not yet implemented end to end. The 30-day offline policy applies to commercial plugins only. Existing open integrations remain license-free.

## Purpose and scope

A user or agent can discover installed plugins and their capabilities, set up an eligible commercial plugin, and invoke a supported operation through a documented interface. A plugin is independently distributed and cannot prevent the SDK or other plugins from working. Installation, activation, authorization, platform authentication, and permission to execute a remote write are distinct states.

The contract covers open SDK extensions and commercial plugins. The same discovery, compatibility, diagnostics, naming, and result patterns apply to both; only commercial operations use the entitlement protocol. Product-specific workflows, remote platform access, and MCP servers remain plugin-owned. Merely installing a package or listing a capability never means it is licensed, compatible, connected, authorized, or safe to execute.

## Historical starting point

The observations in this section describe the earlier development snapshot, not current main. The SDK branch has since been merged, and the cross-platform run for cd09e56 passed Linux and Windows while macOS jobs were cancelled. Independent commercial plugins were not covered by that matrix.

- The SDK has a versioned workspace API (`PLUGIN_API_VERSION = "1.0"`), a setup-entry-point group, a connection-provider-entry-point group and a static optional-extension list. A local discovery prototype reads registered capability descriptors without importing plugins and adds declarations to extensions output and the agent manifest. It does not register commands, enforce SDK version compatibility or verify license state.
- Databricks, Jira and Semantics professional repositories still have separate copies of an Ed25519 challenge-response license client. The service checks an activation and its Paddle subscription; `authorize` returns an online allow/deny result, not a signed offline entitlement. The reference plugin contains a reusable client and a proposed signed-lease verifier, but the existing plugins have not migrated and the service does not issue those leases.
- Professional Semantics previously cached authorization for the lifetime of a process. A local interim change rechecks at five-minute intervals on protected similarity and LLM operation paths, including reused functions; it is online-only and has not yet been migrated to the shared licensing client or offline grace.
- The setup command reports the license check as not performed. `pip install` itself cannot safely request a license key or guarantee activation. Installation must be followed by an explicit activation and online verification step before paid use.
- The SDK Semantics extension in the current checkout implements exact and normalized Levenshtein matching; it does not register or call the professional Semantics scorer. The professional plugin's tests expecting those integrations therefore do not establish compatibility with this SDK checkout.
- The SDK test-and-package workflow retained a smoke test for an open Databricks `create` command, although the current open CLI exposes reads and the professional plugin owns remote writes. A local workflow fix changes the smoke test to the open list command; the updated hosted workflow has not yet run.
- The cross-platform run for commit `48242f4` passed on Linux for Python 3.12–3.15. All four Windows jobs failed; examples include locked temporary configuration files, Windows path/URI handling, newline-dependent fixture hashes and ZIP path handling. Four macOS jobs were cancelled before starting. The matrix builds SDK-local packages, not the independently distributed professional plugin repositories.

These observations describe local development branches and that specific CI run, not released or deployed products. See `sdk-plugin-api-boundary.md`, the licensing service `docs/client-api.md`, and `store/PLUGIN_REFERENCE_MODEL.md` for existing interfaces.

## Contract v1: discovery and execution

Each distribution MUST provide a versioned, machine-readable descriptor without requiring a network call or execution of the plugin when listing installed metadata. The descriptor identifies:

- A globally unique stable plugin/product ID, distribution name and version, contract version, and compatible SDK version range.
- Capabilities with stable IDs, concise descriptions, interfaces (`python`, `cli`, `mcp`, or `skill`), and the plugin-owned entry point or documented invocation for each supported interface.
- Access class for each capability: `open` or `commercial`. A plugin may expose both. The descriptor contains no license keys, activation tokens, credentials, endpoints with secrets, or private customer data.
- Setup and diagnostics entry points, and required optional platform connection types where applicable. A declared capability is not a registration of an SDK-owned command or MCP tool.

The SDK MUST list installed descriptors and their capabilities in both human-readable and JSON output and expose them to agent discovery. Listing is metadata only: no plugin import, network request, activation or credential lookup. It reports `discovered`, not `available` or `authorized`. Descriptor validation must reject malformed metadata, duplicate plugin IDs, unsupported contract versions, and ambiguous capabilities in a way that isolates the failing plugin. Preserve distribution identity for diagnostics; never silently select a duplicate. Version checks use explicit published compatibility ranges and distinguish unsupported from unknown.

Execution is an explicit selection of a plugin and capability. The selected plugin is loaded lazily and owns its workflows, errors and any MCP server. A plugin cannot add or replace SDK core capabilities merely by declaring a name. The SDK must work without any plugin installed. Native CLI/MCP interfaces not actually registered in the SDK must be labelled as plugin-owned; do not advertise them as SDK MCP tools. A single descriptor may link to those interfaces without inventing a universal adapter for incompatible operations.

## Commercial setup and licensing

1. Package installation checks Python, SDK and dependency metadata in the normal installer. It does not prompt, contact the license service as an install hook, or imply an entitlement. Setup must give a clear missing/incompatible dependency diagnosis and an explicit license activation action.
2. Activation requires an online product-specific license check. The plugin sends a generated public key with the license key; the service verifies the product and subscription and issues an activation token. The private key and token are kept in a platform credential store, with documented secure automation support. Never print them or include them in SDK configuration, logs, descriptors or agent responses. A successful setup verifies authorization after activation rather than equating token storage with entitlement.
3. Before commercial use, the client checks a product- and activation-bound entitlement. Online checks are periodic, including in long-running Python, CLI, MCP and agent sessions and when a previously returned callable or workflow object is reused. Open capabilities remain usable if licensing fails.
4. After a successful online authorization, the service issues a cryptographically signed offline entitlement valid for at most **30 days**. The signed payload binds a contract/version, product ID, activation public-key fingerprint, issue time and expiry, and issuer/key ID; the client verifies a trusted service public key and all bindings before use. The service signing private key is operator-managed and never shipped to clients. Plan rotation and key revocation before deployment. The token must not outlive any known shorter entitlement or subscription validity.
5. If a check is due and the service is unreachable or reports a temporary server failure, the client may use an existing, valid signed entitlement until its original expiry. Temporary failure must not extend the expiry. An explicit denial, revoked activation, wrong product or invalid signature must not fall back to grace. No previous successful check, expiry, malformed response, an untrusted key, or an invalid local activation blocks commercial operations with an actionable reason. Treat HTTP denial separately from network/service unavailability; the present clients combine them and must change before enabling grace.
6. Store the signed entitlement separately from activation credentials and bind it to the same activation and service. Prevent accidental rollback where practical; document that a user controlling the machine and clock can tamper with local code/time, and that a copied private key plus entitlement can impersonate an activation. Fully reliable revocation while offline is impossible: revocation may take up to the entitlement's remaining validity. Display when the next check is due and when offline access expires without exposing credentials.
7. Use one reviewed, versioned licensing client/contract for commercial products rather than maintaining divergent copies. The service and clients must retain a coordinated migration path for existing challenge-response activations. Do not deploy a new issuer key or make licenses depend on an unreleased client without staging and rollback.

A 30-day offline period is a maximum, not a promise to renew revoked or expired subscriptions for 30 days. Choose and document an online recheck interval shorter than 30 days; run a check when an operation starts after that interval, and during long-running operations at appropriate safe boundaries. Keep the current online-only behavior until signed offline entitlements are actually available and verified.

## Acceptance and rollout gates

1. **SDK contract:** test descriptor validity, metadata-only discovery, duplicates, absent/incompatible/broken plugins, lazy loading, capability IDs, JSON/agent output and coexistence. No plugin-specific branch in SDK discovery. Existing open operations and SDK-only install continue to work.
2. **One representative plugin:** implement the contract on one commercial plugin, including the Python, CLI and MCP entry points it actually exposes. Prove that a valid descriptor does not itself authorize operations. Exercise license activation, online authorization and safe behavior with an absent plugin.
3. **Licensing service and shared client:** test valid issuance and signature verification, wrong product/key/activation, tampering, expiry, time boundaries, server outage versus 403, revocation, credential storage failure, renewal and rotation, repeated requests, replay resistance and no secret leakage. Test across process restarts. Exercise a reused callable and long-lived service past the recheck boundary. Ensure the 30-day grace never renews on an outage.
4. **Conformance for every plugin:** each open and commercial runtime declares its own supported capabilities and passes the same reusable suite. Verify every commercial operation's actual lower-level execution path, including direct Python calls, CLI, MCP, skill-triggered flows and reuse in long-lived processes. A CLI-only guard is insufficient. Existing open OpenMetadata and DataHub functionality stays license-free.
5. **Cross-repository integration:** build real SDK and plugin wheels, install them into clean environments, test each plugin against every SDK release it claims to support and against another plugin, and verify dependencies. Do not equate the local Semantics package with the separate professional Semantics distribution. Skill-only/planned repositories must not be listed as working runtimes.
6. **Platform gate:** resolve the current Windows failures and rerun all Linux, Windows and macOS jobs on Python 3.12–3.15, including independently distributed commercial wheels and native build architectures where supported. Record unsupported combinations explicitly; add newly supported Python versions deliberately.
7. **Deployment:** run a sandbox purchase → fulfillment → activation → authorization → temporary outage → signed grace → expiry/revocation scenario using real built artifacts. Verify service key storage, delivery, rotation, monitoring and recovery. Simulation is not evidence of production activation or entitlement.

No migration, cross-plugin authorization, offline grace, full platform support or release readiness is established until the corresponding gate passes.

## Reference plugin and common implementation

The reference model must be an executable repository template plus a reusable conformance suite, not only this document. Initial code and documentation live in the separate Maysano/reference-plugin repository; the reusable licensing library is part of that reference plugin package, not a separately named distribution. Its current conformance coverage is incomplete. It should be installed and tested like an actual distribution, and use neutral example identifiers rather than containing customer credentials or pretending to be a sellable product. Its common layout is:

```text
reference-plugin/
  pyproject.toml                  # distribution, dependency ranges and entry points
  src/reference_plugin/
    plugin.json               # versioned, package-installed capability metadata
    setup.py                      # common setup/diagnostic result contract
    commands.py                   # plugin-owned command adapter
    operations.py                 # public operation boundary and typed results
    mcp.py                        # only if this plugin offers MCP
  skills/setup/SKILL.md           # setup and links to capability skills
  skills/<capability>/SKILL.md    # one focused, documented capability
  tests/test_conformance.py       # invokes the shared contract suite
  tests/test_operations.py        # product-specific behavior and safety
```

The exact shared package and descriptor encoding must be implemented and validated with real wheels before this layout is considered stable. The reference must demonstrate both an open capability and a mock commercial capability: activation, test-signed entitlements, due checks, offline grace and denial use a local fake service and test keys only. It must not contact a production license service or need a payment. A licensed plugin adopts the common licensing client; it must not fork an authorization implementation. An open-only plugin implements the same discovery and setup contract without a license dependency. Plugin-specific adapters, business logic, skill content and MCP safety classes remain in that plugin.

A shared conformance suite exercises the built wheel through its public interfaces: descriptor discovery without code execution; setup diagnostics and structured errors; SDK and Python compatibility; operation routing and coexistence; credential and workspace isolation; license activation and product binding where commercial; periodic rechecks on reused objects; grace and explicit-denial behavior; and the plugin's declared CLI/MCP/skill surface. Contract assertions must use public boundaries and fake services, not inspect internal implementation details. Separate product tests prove that each declared operation actually does its advertised job and honors write-review safeguards. A release matrix runs the same suite against every applicable plugin and supported SDK, Python and OS combination.

Migration is complete only when each existing runtime is inventoried, moved or adapted to the shared structure, passes the same conformance suite, and retains its explicitly approved open/commercial boundary. A repository containing skills without a Python runtime follows the skill and descriptor portions appropriate to that product; it must not be presented as a runtime or forced to install an unrelated licensing client. Future plugins start from the template, declare their supported interfaces and capability access classes, implement their own work, and pass the same gate before release.
