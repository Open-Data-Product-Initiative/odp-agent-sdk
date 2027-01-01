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

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Use the project’s Python 3.12 environment. Check `open-data-products data-contract setup --json` first. If a dependency is missing, install it with permission:

```sh
python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ad07ef51cc6985e9c09bcee70838ccb333ecef8d" "odp-data-contract @ git+https://github.com/Open-Data-Product-Initiative/data-contract-integration.git@79ba73f8d77a7d39e10dc76ff4f3f6e80dc3d412"
```

Recheck `open-data-products --version`, `python -m pip check`, and `open-data-products data-contract setup --json` in the same environment before resuming.

Verify the installed odp-data-contract distribution in the SDK environment (store ID data-contract).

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
