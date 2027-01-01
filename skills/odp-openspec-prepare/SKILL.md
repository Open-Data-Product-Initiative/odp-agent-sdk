---
name: odp-openspec-prepare
description: Prepare a local OpenSpec handover from a business brief with the open SDK. Repository automation is
  a proposed licensed commercial capability.
metadata:
  version: 0.1.0
  odps-display-name: Openspec Prepare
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
  odps-effects: '["read","local-write","network"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Openspec Prepare

## Goal

Prepare a local OpenSpec handover from a business brief with the open SDK. Repository automation is a proposed licensed commercial capability.

## Inputs

Business brief or product document, target assistant and new local output directory.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Inspect `open-data-products handover prepare --help`; use the installed SDK to create a local draft OpenSpec workspace and package for the selected input and coding assistant. This is an OpenSpec workflow, not a prerequisite for a Jira issue. Identify generation provider and what content is sent before an external model call. Present proposal, specification, tasks, assumptions and unresolved decisions. The generated artifacts are drafts; preparing them does not change a repository or prove implementation readiness. Deliver an existing package to Jira only when explicitly requested.

When the user requests delivery to Jira and Professional Jira is available, pass the prepared workspace or results JSON to `professional-jira deliver --input WORKSPACE`. Review the destination, issue and exact attachments before execution. If Jira is unavailable, keep the package and report the missing capability.

### Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.

## Decisions and review

Review generated assumptions and model data transfers where applicable.

## Output

Return the generated change workspace, proposed requirements and unresolved questions.

## Example

For an orders product handoff, deliver the prepared local files and list requirements the source leaves unanswered.
