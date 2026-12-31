---
name: draft-odps-from-dcat
description: Convert an explicitly selected DCAT dataset into a private ODPS 4.2 product draft and identify decisions for its owner.
license: Apache-2.0
metadata:
  version: 0.1.1
  odps-display-name: Draft an ODPS product from one DCAT dataset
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
  odps-effects: '["read","local-write"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '["examples/air-quality.ttl"]'
---

# Draft an ODPS product from one DCAT dataset

## Goal

Convert an explicitly selected DCAT dataset into a private ODPS 4.2 product draft and identify decisions for its owner.

## Inputs

Local DCAT file, exact dataset IRI and desired YAML destination. The assessment skill is optional.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Verify `open-data-products --version` and `open-data-products product wrap-dcat --help` in the selected project environment. The tested SDK is 0.9.0. If missing, install with `python -m pip install open-data-products==0.9.0` in that environment and recheck. No plugins or account are needed.

## Steps

Pass the three inputs as `--input`, `--resource` and `--output`. Inspect the selected resource ID, validation and mapping report in the result. Use the command in the example with the caller's paths and values. Check the exit status before interpreting JSON.

## Decisions and review

When the IRI is absent or ambiguous, return the available choices or the error. Never substitute the first dataset. Leave missing business facts for the owner. Write into a fresh destination unless replacement is requested.

## Output

Return the draft location, validation version and status, defaults introduced, source information omitted and missing business information.

## Example

Set `SKILL_DIR` to this installed skill folder's absolute path. Run from a scratch working directory.

```sh
open-data-products product wrap-dcat --input "$SKILL_DIR/examples/air-quality.ttl" --resource https://fixtures.example.test/datasets/air-quality --output air-quality.yaml --json
```

Expect a valid private ODPS 4.2 draft in air-quality.yaml. The source publisher is Environment Office. Approved product ownership is still an open decision.

Sample inputs: [air-quality.ttl](examples/air-quality.ttl).
