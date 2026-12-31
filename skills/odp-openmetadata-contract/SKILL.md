---
name: odp-openmetadata-contract
description: Review an ODCS contract import or retrieve the preserved contract source through the open SDK OpenMetadata
  integration; no commercial license is required.
metadata:
  version: 0.1.0
  odps-display-name: Openmetadata Contract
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
  odps-plugins: '[{"id":"open-data-products-openmetadata","required":true,"license_class":"open"}]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"evidence":null,"status":"untested","tested_versions":null},"codex":{"evidence":null,"status":"untested","tested_versions":null}}'
  odps-effects: '["read","external-write","network"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Openmetadata Contract

## Goal

Review an ODCS contract import or retrieve the preserved contract source through the open SDK OpenMetadata integration; no commercial license is required.

## Inputs

Named connection, target product identifier, contract source and requested read or import operation.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Use the project’s Python 3.12 environment. Check `open-data-products openmetadata --help` first. If a dependency is missing, install it with permission:

```sh
python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@f9b921adb5fe1c4293b01dd2503ce3a05c1a4a33" "open-data-products-openmetadata @ git+https://github.com/Open-Data-Product-Initiative/openmetadata-integration.git@340a306513adb49faf6dd4f39fe0c75a27cb1dc2"
```

Recheck `open-data-products --version`, `python -m pip check`, and `open-data-products openmetadata --help` in the same environment before resuming.

Check `python -m pip show open-data-products-openmetadata`. [SDK installation guide](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk#installation).

## Steps

Inspect `open-data-products openmetadata api products contract-import --help` and `contract-get --help` for the installed version. Identify the product, contract source and selected profile, and report validation or mapping limitations. Review the proposed objects and use the matching review digest before any import. Contract import is a metadata workflow and does not prove platform enforcement or data conformance. Inspect partial or uncertain outcomes before retry.

### Setup and diagnostics

Read the bundled [product setup skill](../odp-openmetadata/SKILL.md) for the selected environment, compatible SDK and extension versions, secure configuration, offline diagnosis, and activation guidance for an existing license. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed product's documented setup; do not invent a package or version.

## Decisions and review

For import, review the target and the proposed metadata writes before execution.

## Output

Return the product identifier, contract source, mapping findings and the state of the reviewed import or read.

## Example

For an ODCS import, show the contract ID and target product in the review before applying it.
