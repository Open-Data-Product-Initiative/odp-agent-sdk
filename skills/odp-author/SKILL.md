---
name: odp-author
description: Author or edit Open Data Products documents (ODPS product specs, ODPC catalogs, ODPG graphs, ODPV vocabularies).
  Knows the v4.1 field names, required vs optional, enum vocabularies, and the conventional file layout.
allowed-tools:
- Bash
- Read
- Edit
- Write
metadata:
  version: 0.1.0
  odps-display-name: 'Open Data Products: Author'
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
  odps-effects: '["read","local-write"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Open Data Products: Author

## Goal

Author or edit Open Data Products documents (ODPS product specs, ODPC catalogs, ODPG graphs, ODPV vocabularies). Knows the v4.1 field names, required vs optional, enum vocabularies, and the conventional file layout.

## Inputs

Document kind, source facts, target version and desired destination.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Activate when the user asks to create, draft, or edit an ODP document.

### Workflow

1. Decide which spec applies:
   - **ODPS** — a single data product description
   - **ODPC** — a catalog grouping many products
   - **ODPG** — a graph of relationships across products/objectives/KPIs
   - **ODPV** — a vocabulary of terms used by the other three
2. Start from a bundled example. Discover paths via:
   ```bash
   open-data-products resources --json
   ```
3. Edit the YAML. Required fields for ODPS: `productID`, `name`, `status`,
   `visibility`, `type`. Use the canonical `schema:` URL.
4. Validate after every meaningful change:
   ```bash
   open-data-products validate path/to/file.yaml
   ```

### Enum vocabularies

These are the legal enum values (full per-value descriptions are in
`open_data_products/odps/enums.py` — render with `ProductStatus.describe()`):

- `status`: announcement, draft, development, testing, acceptance,
  production, sunset, retired
- `visibility`: private, invitation, organisation, dataspace, public
- `type`: raw data, derived data, dataset, reports, analytic view,
  3D visualisation, algorithm, decision support, automated decision-making,
  data-enhanced product, data-driven service, data-enabled performance,
  bi-directional

### Pricing

When a product has a `pricingPlans` block, the `pricing_to_402` helper can
render the corresponding HTTP 402 envelope:

```python
from open_data_products import load_document, pricing_to_402
product = load_document("premium.yaml")
envelope = pricing_to_402(product)  # {"status": 402, "headers": {...}}
```

### Output

Always validate before reporting "done." Show the resulting `valid: true`
line so the user has confirmation, not just an assertion.

For installation and local diagnostics, see [SDK setup](../odp-sdk-setup/SKILL.md).

## Decisions and review

Leave unsupported ownership or policy claims open for the product owner.

## Output

Return the drafted document and its validation results.

## Example

For a draft orders product, start from the matching product example, enter the supplied owner, then return the validation result.
