---
name: odp-validate
description: Validate any Open Data Products document (ODPS, ODPC, ODPG, ODPV) — auto-detects spec, runs the matching
  schema + business-rule checks, and returns a structured pass/fail with errors and warnings.
allowed-tools:
- Bash
- Read
metadata:
  version: 0.1.0
  odps-display-name: 'Open Data Products: Validate'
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
  odps-effects: '["read"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Open Data Products: Validate

## Goal

Validate any Open Data Products document (ODPS, ODPC, ODPG, ODPV) — auto-detects spec, runs the matching schema + business-rule checks, and returns a structured pass/fail with errors and warnings.

## Inputs

ODP document or directory and, if supplied, its expected specification version.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Activate when the user asks to validate, lint, or check an Open Data Products
document, or when an ODP file appears in the diff.

### How

Prefer the CLI; fall back to the Python API when scripting.

```bash
# JSON output for parsing
open-data-products validate path/to/product.yaml --json

# Human output
open-data-products validate path/to/product.yaml
```

Programmatic:

```python
from open_data_products import validate_document
result = validate_document("path/to/product.yaml")
result.valid, result.spec, result.kind, result.errors, result.warnings
```

### When detection is ambiguous

Heuristics use the document's `schema` URL, `kind` field, and structural
shape. If detection misfires, the file likely lacks a `schema:` declaration
— add the canonical URL from opendataproducts.org.

### Reporting

Lead with `valid`, then list errors before warnings. Quote each error
verbatim from the result so the user can grep for the field name.

For installation and local diagnostics, see [SDK setup](../odp-sdk-setup/SKILL.md).

Typical file patterns: `**/*.odps.yaml`, `**/*.odps.json`, `**/*.odpc.yaml`, `**/*.odpc.json`, `**/*.odpg.yaml`, `**/*.odpg.json`, `**/*.odpv.yaml`, `**/*.odpv.json`.

## Decisions and review

Report the validator’s diagnostics before making edits.

## Output

Return the pass/fail result with errors, warnings and affected paths.

## Example

For a malformed product.yaml, name the failing path and rule so the author can correct the source.
