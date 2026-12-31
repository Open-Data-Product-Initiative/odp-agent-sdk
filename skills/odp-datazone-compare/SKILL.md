---
name: odp-datazone-compare
description: Compare a DataZone product with an ODPS definition or prepare a local draft with the open SDK AWS integration;
  commercial changes are not implemented.
metadata:
  version: 0.1.0
  odps-display-name: Datazone Compare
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
  odps-plugins: '[{"id":"open-data-products-aws","required":true,"license_class":"open"}]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"evidence":null,"status":"untested","tested_versions":null},"codex":{"evidence":null,"status":"untested","tested_versions":null}}'
  odps-effects: '["read","local-write","network"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Datazone Compare

## Goal

Compare a DataZone product with an ODPS definition or prepare a local draft with the open SDK AWS integration; commercial changes are not implemented.

## Inputs

Product definition, native product ID, named connection and comparison scope.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Use the project’s Python 3.12 environment. Check `open-data-products aws --help` first. If a dependency is missing, install it with permission:

```sh
python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249" "open-data-products-aws @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249#subdirectory=packages/aws"
```

Recheck `open-data-products --version`, `python -m pip check`, and `open-data-products aws --help` in the same environment before resuming.

Check `python -m pip show open-data-products-aws`. [SDK installation guide](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk#installation).

## Steps

Choose the named AWS connection, product ID and explicit language. Inspect `open-data-products catalog draft --help` or `open-data-products catalog compare --help` before running. Distinguish native information from draft assumptions; comparison covers only supported fields and other fields remain unverified. Review any local output path and evidence file. Neither draft nor comparison publishes, changes AWS, or grants access.

### Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.

## Decisions and review

An unmapped field remains unknown. Retain the provider’s native identifier.

## Output

Return the selected revision, matching fields, differences and assumptions in any generated draft.

## Example

For differing product descriptions, show the native and ODPS values and the compared product ID.
