---
name: odp-datahub-contract
description: Review ODCS ingestion into DataHub through the open SDK integration; no commercial license is required,
  but additional ingestion dependencies are needed.
metadata:
  version: 0.1.0
  odps-display-name: Datahub Contract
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

# Datahub Contract

## Goal

Review ODCS ingestion into DataHub through the open SDK integration; no commercial license is required, but additional ingestion dependencies are needed.

## Inputs

Named connection, target product identifier, contract source and requested read or import operation.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Inspect `open-data-products datahub products contract-import --help` and the installed integration documentation. Verify required ODCS ingestion dependencies and select the product URN and contract. Present the reviewed contract mapping and possible persistent datasets and assertions before execution using the matching digest. Readback is SDK-preserved source, not a native ODCS export. Do not promise automatic rollback; inspect DataHub before retrying an uncertain or partial ingestion.

### Setup and diagnostics

Read the bundled [product setup skill](../odp-datahub/SKILL.md) for the selected environment, compatible SDK and extension versions, secure configuration, offline diagnosis, and activation guidance for an existing license. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed product's documented setup; do not invent a package or version.

## Decisions and review

For import, review the target and the proposed metadata writes before execution.

## Output

Return the contract ID, affected DataHub entities, proposed or completed import status and any readback limitations.

## Example

For an ODCS import, show the contract ID and target product in the review before applying it.
