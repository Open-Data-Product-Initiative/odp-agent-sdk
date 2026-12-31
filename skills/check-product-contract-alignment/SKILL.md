---
name: check-product-contract-alignment
description: Do these two documents describe a compatible product contract? Identify the alignment checks and discrepancies from the report.
license: Apache-2.0
metadata:
  version: 0.1.1
  odps-display-name: Check product and contract alignment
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
  odps-resources: '["examples/orders.yaml", "examples/product.yaml"]'
---

# Check product and contract alignment

## Goal

Do these two documents describe a compatible product contract?

## Inputs

Supply the corresponding local inputs shown below. Example inputs: [orders.yaml](examples/orders.yaml), [product.yaml](examples/product.yaml).

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` in the project environment. The example uses SDK 0.9.0. Use Python 3.12 and install the contract validator with `python -m pip install "open-data-products[contracts]==0.9.0"`. Confirm `datacontract --version` in that environment.

## Steps

Run the example with the caller’s inputs.

## Decisions and review

Keep live data tests disabled. Use the named contract even if the product includes additional profiles.

## Output

Identify the alignment checks and discrepancies from the report.

## Example

Run from a scratch directory with `SKILL_DIR` set to this installed skill folder’s absolute path.

```sh
open-data-products product align-contract "$SKILL_DIR/examples/product.yaml" "$SKILL_DIR/examples/orders.yaml" --json
```

The sample exits with status 1. Both documents validate, but the product omits dataset fields. Report the ODPS_SCHEMA_NOT_FOUND finding and request those fields before drawing an alignment conclusion.
