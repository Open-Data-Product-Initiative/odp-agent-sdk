---
name: odp-datahub
description: Discover, compare and review DataHub product changes with the Open Data Products SDK DataHub integration.
  This open workflow does not require a commercial plugin or license. Includes guided setup and local diagnostics.
metadata:
  version: 0.1.0
  odps-display-name: DataHub product workflows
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
  odps-effects: '["read","external-write","network"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# DataHub product workflows

## Goal

Discover, compare and review DataHub product changes with the Open Data Products SDK DataHub integration. This open workflow does not require a commercial plugin or license. Includes guided setup and local diagnostics.

## Inputs

Selected SDK environment, named platform connection and intended operation.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

This is the open integration setup skill. Use it when a capability skill needs installation, compatibility checks or configuration. See also [SDK setup](../odp-sdk-setup/SKILL.md).

Inspect `open-data-products datahub --help` and the installed DataHub guide. The open integration provides reads, comparison and reviewed product operations and ODCS ingestion; live compatibility depends on the deployment and is not established by local tests. Select the named connection and inspect operation help, including the review digest and deletion confirmation. ODCS ingestion can create datasets and assertions: review side effects before execution. Never blindly retry an uncertain write.

### Setup and offline diagnosis

Use the same Python environment as the SDK command. Inspect Python and installed package versions locally with `python -m pip show open-data-products` and `python -m pip check`; use `open-data-products --version` and command `--help` when present. Report missing distributions, interpreter mismatch and dependency conflicts. Compare versions with the product's actual published compatibility information; if unavailable, report compatibility as unknown. Installing this skill installs neither Python packages nor an MCP server. If the SDK or integration is missing, identify the selected environment and trusted package source, then run the documented install when authorized or provide the exact command. Explain that installation uses the network. Avoid assuming a development build is published.

Inspect the named connection's non-secret configuration, required settings, read-only mode and credential *references* without revealing values. A local check cannot establish platform access. Do not ask for credentials in chat or put them in commands, logs or repository files. Preview configuration changes and obtain approval before writing. Network connection tests are optional and require the user's permission.

If MCP is desired, check whether the actual installed version offers the required tool and guide explicit host configuration; show the server command and permissions for review. Do not assume the skill installed or configured MCP. Use a supported CLI or Python interface when MCP is unavailable. For optional online assistance or support, show the destination and redacted data first and obtain consent; never upload diagnostics automatically.

### Review and execution

Before changing an external system, show the target, exact proposed change, inputs, attachments, warnings, permissions and any destructive effects. Obtain the user's explicit execution decision and use the installed operation's review, freshness and confirmation guards. If the outcome is partial or uncertain, report it and inspect the destination before retrying. Do not bypass a read-only profile or represent configuration, installation or a license as platform authorization. For local writes, identify the output and overwrite behavior before approval.

## Decisions and review

Use the named profile and distinguish configuration from platform authorization.

## Output

Return the selected environment, connection, supported operations and unmet prerequisites.

## Example

For read-only discovery, list products on the selected profile and report partial or inaccessible results.
