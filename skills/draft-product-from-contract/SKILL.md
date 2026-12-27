---
name: draft-product-from-contract
description: Give this contract a private product definition for review. Deliver the ODPS draft and identify its
  reference to the input contract.
license: Apache-2.0
metadata:
  version: 0.2.1
  odps-display-name: Draft an ODPS product from an ODCS contract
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
  odps-sdk: '{"package":"open-data-products","version_scheme":"pep440","constraint":">=1.0.0.dev1","evidence":null}'
  odps-plugins: '[{"id":"odp-data-contract","store_plugin_id":"data-contract","required":true,"license_class":"open","installation_url":"https://github.com/Open-Data-Product-Initiative/data-contract-integration","details_url":"https://plugins.maysano.com/plugins/data-contract/"}]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"status":"untested","tested_versions":null,"evidence":null},"codex":{"status":"untested","tested_versions":null,"evidence":null}}'
  odps-effects: '["read", "local-write"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '["examples/orders.yaml"]'
---

# Draft an ODPS product from an ODCS contract

## Goal

Give this contract a private product definition for review.

## Inputs

Supply the corresponding local inputs shown below. Example inputs: [orders.yaml](examples/orders.yaml).

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license. If not, guide them to purchase or obtain access through the verified product page. Do not purchase automatically or ask for license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano store plugin, read https://plugins.maysano.com/api/plugin-index, match its `store_plugin_id` exactly, and show its `details_url`. If the index, ID or URL is unavailable, report the blocker; do not guess a link. A store listing does not establish installation compatibility or entitlement.

### Task-specific checks

Verify the installed odp-data-contract distribution in the SDK environment (store ID data-contract). Use the installation steps below if missing.

Use Python 3.12 and SDK 1.0. Check the installed plugin with `open-data-products data-contract setup --json`. If it is missing, install the free ODPI integration in the same environment:

```sh
python -m pip install "https://github.com/Open-Data-Product-Initiative/data-contract-integration/archive/refs/tags/v0.1.1.tar.gz"
```

## Steps

Use the supplied ODCS file or the bundled orders example. Lint the contract and check the report before proceeding. Export JSON Schema when requested. Wrap the contract with the plugin and validate the resulting ODPS draft with the SDK. Use a fresh output path to preserve earlier drafts.

## Decisions and review

Retain the contract identity. Treat missing ownership, access terms and business purpose as open questions. If linting, export or product validation fails, report the finding before accepting the draft.

## Output

Deliver the private product draft, its contract ID and the validation result. For a schema export, return the schema to the customer.

## Example

Run from a fresh project directory with `SKILL_DIR` set to this installed skill folder’s absolute path.

```sh
open-data-products data-contract lint "$SKILL_DIR/examples/orders.yaml" --json
open-data-products data-contract export "$SKILL_DIR/examples/orders.yaml" --format jsonschema --json
open-data-products data-contract wrap-contract --input "$SKILL_DIR/examples/orders.yaml" --inline-contract --output orders-product.yaml --json
open-data-products validate orders-product.yaml --json
```

The sample produces a valid private Confirmed Orders draft with the embedded contract ORDERS-001. The exported schema requires order_id.
