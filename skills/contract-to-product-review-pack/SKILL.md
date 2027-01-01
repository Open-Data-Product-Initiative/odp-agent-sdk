---
name: contract-to-product-review-pack
description: Turn the orders contract into a private draft and show a reviewer what was carried across. Deliver the product YAML, source contract identifier, extracted field inventory, reference-resolution result and validation outcome.
license: Apache-2.0
metadata:
  version: 0.1.1
  odps-display-name: Prepare an ODCS-to-ODPS review pack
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
  odps-effects: '["read", "local-write"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '["examples/orders.yaml"]'
---

# Prepare an ODCS-to-ODPS review pack

## Goal

Turn the orders contract into a private draft and show a reviewer what was carried across.

## Inputs

Supply the corresponding local inputs shown below. Example inputs: [orders.yaml](examples/orders.yaml).

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` in the project environment. The example uses SDK 0.9.0. Install it with `python -m pip install open-data-products==0.9.0` if needed.

## Steps

Choose an unused output directory. Run the example with the caller’s inputs. Check each command’s exit status and output before using it in the next step.

## Decisions and review

Compare the generated contract profile with ORDERS-001 and the original schema. Keep proposed commercial terms and unverified ownership out of the handover.

## Output

Deliver the product YAML, source contract identifier, extracted field inventory, reference-resolution result and validation outcome.

## Example

Run from a scratch directory with `SKILL_DIR` set to this installed skill folder’s absolute path.

```sh
open-data-products product contract-schema "$SKILL_DIR/examples/orders.yaml" --json
open-data-products product wrap-contract --input "$SKILL_DIR/examples/orders.yaml" --output orders-product.yaml --json
open-data-products validate orders-product.yaml --json
open-data-products product resolve-contracts orders-product.yaml --json
```
