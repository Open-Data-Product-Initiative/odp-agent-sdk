# Plugin compatibility assessment for the reference model

**Historical assessment:** 17 December 2026. Implementation and branch status may have changed since this assessment. This records development-branch tests and design inputs, not production readiness or a completed reference model. No platform writes were tested. No SDK or plugin package was released.

## Decisions recorded

- Each plugin owns an independent root command. Its marketplace ID and command root use its display name lowercased with spaces replaced by hyphens, subject to the canonical slug rules in the [plugin contract](sdk-plugin-api-boundary.md). For example, `Professional Jira` uses `professional-jira`.
- Marketplace registration must reject duplicate normalized names. Python distribution names are compared after normalization; executable names must be checked separately. Marketplace uniqueness cannot establish that an unrelated command on a customer's `PATH` is available.
- The SDK provides public reusable services; a plugin owns its workflow, platform-specific behavior, command, and any MCP server. Plugins must not require SDK code to import or dispatch to them by name. Commercial licensing and platform authentication are distinct.
- Target SDK 1.x. The SDK plugin API major version is a separate compatibility condition. Existing published SDK 0.9 is not the target.

## Evidence and limits

Tests ran on macOS with Python 3.14. For installation experiments, the matching SDK development source was built in an isolated temporary copy with its package version labeled `1.0.0`. This simulated a release version; the actual SDK checkout still reports `0.9.0`. Dependencies were resolved in fresh virtual environments. A passing test is not evidence of compatibility on other operating systems or Python versions, nor of live platform behavior.

| Component | What was verified | Remaining work |
| --- | --- | --- |
| Professional Databricks | SDK 1.0 simulated clean wheel installation; installed plugin suite 170 passed, 7 skipped; SDK rejects remote Ontos writes; pip rejects SDK 0.9. Source suite with the matching SDK passed 171 tests, 7 skipped. Independent `professional-databricks` CLI and MCP exist. | SDK and plugin changes are draft reviews; publish compatible packages and test live Ontos, production activation and the supported platform matrix. |
| Professional Jira | `professional-jira` owns its CLI and MCP. The compatibility branch removes private SDK-module imports and adds public SDK helpers. The source suite passed 201 tests, 1 skipped; a clean simulated SDK 1.0 wheel installation passed 199 tests, 1 skipped. Pip rejects SDK 0.9. | Jira Basic-auth connection selection still uses the plugin's own loader, because the shared workspace service supports generic bearer-token profiles but not the existing Jira Basic-auth profile. Test live Jira and coordinate the Jira integration distribution version with SDK 1.0. |
| Professional Semantics | Its development wheels installed alongside SDK 1.0, Databricks and Jira; source suite passed 50 tests and the installed suite passed 49, with 1 skipped. Pip rejects SDK 0.9 with the proposed dependency constraint. | `professional-semantics` currently owns setup and license commands only. Professional methods and LLM workflows are invoked through SDK Semantics-specific imports and commands; migrate them to the independent root and remove those SDK-specific dependencies. Decide and implement MCP support separately. |
| OpenMetadata | The open SDK integration's offline tests passed; its wheel installed in the shared test environment. Existing reviewed writes remain open. | No Professional OpenMetadata runtime was found in the reviewed local or Maysano organization repositories. Define its distinct capabilities and build it before claiming or testing professional compatibility. |
| AWS DataZone, Dawiso, GitHub, OpenSpec | The reviewed professional repositories contain assistant skills and plans. | No installable professional runtime was present to build or test. Their proposed operations must not be presented as implemented. |
| Fictional `sample-catalog` test plugin | A temporary wheel with its own root command and generic provider entry point installed alongside the three professional development wheels. It selected a shared named profile and resolved a plugin namespace; after uninstall, the SDK and other plugins still imported and `pip check` passed. | This was a temporary test fixture, not the reference plugin. It did not test shared writes, review/digest, licensing, MCP, collision enforcement, live services or a platform matrix. The three-plugin coexistence run preceded the final Jira public-helper changes; the final Jira wheel was tested separately. |

The SDK regression suite passed against the combined Databricks and Jira development state with optional and live checks skipped. The independent CLI and MCP tests use mocks and do not establish human approval, credentials, entitlement-service deployment or remote-write reliability.

## Inputs still needing design or verification

1. Define the reference model and select the reference plugin scope. Keep committed decisions above distinct from design proposals in the contract.
2. Complete and test an SDK-managed connection contract for Jira Basic authentication, including lazy credential resolution and safe diagnostics. Do not store or log credentials.
3. Migrate Professional Semantics to plugin-owned operations and remove named professional-plugin imports from SDK Semantics. Preserve reviewed workflows and test behavior against installed wheels.
4. Implement and test duplicate-name checks in the marketplace and executable-collision checks during installation or release; establish ownership and recovery when collisions are found.
5. Specify supported SDK/API/Python/platform ranges; publish distinct coordinated versions of SDK and integration distributions; run install, incompatibility, upgrade, uninstall and coexistence checks.
6. Define the reference plugin's optional MCP, licensing, skills and mock-service examples, and test write review, digest binding, read-only enforcement, deletion confirmation, failure redaction and partial-outcome recovery.
7. Define the professional OpenMetadata product separately from the existing open integration. Implement any planned plugin before claiming its capabilities or availability.
