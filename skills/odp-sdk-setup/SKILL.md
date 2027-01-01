---
name: odp-sdk-setup
description: Install, configure and diagnose the open Open Data Products SDK and its open integrations for coding-assistant
  workflows; no commercial license is required.
metadata:
  version: 0.1.0
  odps-display-name: Open Data Products SDK setup
  odps-status: experimental
  odps-kind: skill
  odps-scope: sdk
  odps-source-type: external
  odps-release-history: RELEASE-HISTORY.md
  odps-domains: '[]'
  odps-license: '"Apache-2.0"'
  odps-owner: '"Open Data Product Initiative"'
  odps-creators: '[]'
  odps-maintainers: '[]'
  odps-sdk: '{"package":"open-data-products","constraint":null,"version_scheme":"pep440","evidence":null}'
  odps-plugins: '[]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"evidence":null,"status":"untested","tested_versions":null},"codex":{"evidence":null,"status":"untested","tested_versions":null}}'
  odps-effects: '["read","local-write"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Open Data Products SDK setup

## Goal

Install, configure and diagnose the open Open Data Products SDK and its open integrations for coding-assistant workflows; no commercial license is required.

## Inputs

Selected Python interpreter, workspace and requested SDK capability.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Use this skill when an open SDK skill needs installation, a compatible Python
environment, configuration or diagnostics. Installing a skill does not install
the SDK, its optional integration packages or configure an MCP server.

### Install and check locally

Identify the Python environment the user intends to run. Inspect `python --version`,
`python -m pip show open-data-products`, `python -m pip check`, and
`open-data-products --version` if available; check the command and Python
interpreter resolve to the same environment. Report missing or incompatible
packages and unknown versions distinctly. Consult the actual distribution's
compatibility requirements; a source checkout is not a published release.

Use the SDK installation command under **Task-specific checks**. DataHub is included. For an optional adapter, run only the command for the requested integration in the same Python environment. Each source below is pinned to a compatible revision.

- aws: `python -m pip install "open-data-products-aws @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249#subdirectory=packages/aws"`
- jira: `python -m pip install "open-data-products-jira @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249#subdirectory=packages/jira"`
- databricks: `python -m pip install "open-data-products-databricks @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249#subdirectory=packages/databricks"`
- openmetadata: `python -m pip install "open-data-products-openmetadata @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249#subdirectory=packages/openmetadata"`
- Open Semantics: `python -m pip install "open-data-products-semantics>=0.1.4,<0.2"`

Check `python -m pip check` and the selected integration’s SDK command with `--help` before continuing.

### Configuration and diagnostics

Inspect named connection profiles and non-secret settings locally; use SDK
configuration help and the relevant integration guide. Verify required fields,
credential references and read-only mode without exposing tokens or asking for
secrets in chat. Local checks cannot establish credential validity, remote
permissions or service availability. Preview configuration changes for user
review. Explain a connection or provider check before accessing a network, and
run optional checks only with the user's permission. Do not automatically upload
diagnostics; show and obtain consent for any redacted information shared.

MCP configuration is optional and separate. Only configure a server at the
user's request, showing the actual command and permissions first; use supported
CLI or Python interfaces without MCP. For external writes, use the relevant
open integration's preview, review and explicit execution guards; do not assume
that installing the SDK grants platform permissions.

## Decisions and review

Inspect package versions before changing the environment.

## Output

Return the interpreter, SDK version, working entry points and any remaining configuration errors.

## Example

If pip reports the SDK in a different interpreter, point the assistant at that environment and recheck the CLI.
