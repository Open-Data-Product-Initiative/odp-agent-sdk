---
name: preview-odpr-recipe
description: Inspect an ODPR execution plan, required inputs, planned writes and approvals without executing the recipe.
license: Apache-2.0
metadata:
  version: 0.1.1
  odps-display-name: Preview a recipe before allowing it to run
  odps-status: experimental
  odps-kind: skill
  odps-scope: sdk
  odps-source-type: external
  odps-release-history: RELEASE-HISTORY.md
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
  odps-domains: '[]'
  odps-license: '"Apache-2.0"'
  odps-owner: '"Open Data Product Initiative"'
  odps-creators: '[]'
  odps-maintainers: '[]'
  odps-sdk: '{"package":"open-data-products","version_scheme":"pep440","constraint":"==0.9.0","evidence":null}'
  odps-plugins: '[]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"status":"untested","tested_versions":null,"evidence":null},"codex":{"status":"untested","tested_versions":null,"evidence":null}}'
  odps-effects: '["read"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '["examples/recipe.yaml","examples/runner.yaml","examples/workspace/odpc/catalog.yaml"]'
---

# Preview a recipe before allowing it to run

## Goal

Inspect an ODPR execution plan, required inputs, planned writes and approvals without executing the recipe.

## Inputs

Local ODPR recipe and runner configuration. Use the project root selected by that configuration.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Verify `open-data-products --version` and `open-data-products recipe plan --help` in the selected project environment. The tested SDK is 0.9.0. If missing, install with `python -m pip install open-data-products==0.9.0` in that environment and recheck. No plugins or account are needed.

## Steps

Read canRun, blockingReasons, review, requiredEnv, plannedReads, plannedWrites and the per-step classification. Report any missing input even if the overall plan is returned successfully. Use the command in the example with the caller's paths and values. Check the exit status before interpreting JSON.

## Decisions and review

Stop after planning. A plan does not authorise execution, creation of missing inputs, provider calls or approval.

## Output

Return ordered steps, unresolved inputs and review decisions. Distinguish planned writes from actual writes and report dryRun.writes and dryRun.providerCalls.

## Example

Set `SKILL_DIR` to this installed skill folder's absolute path. Run from a scratch working directory.

```sh
open-data-products recipe plan "$SKILL_DIR/examples/recipe.yaml" --config "$SKILL_DIR/examples/runner.yaml" --json
```

Expect one deterministic validation step with an existing catalogue input and no writes or provider calls.

Sample inputs: [recipe.yaml](examples/recipe.yaml), [runner.yaml](examples/runner.yaml), [catalog.yaml](examples/workspace/odpc/catalog.yaml).
