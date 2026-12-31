---
name: assess-dcat-catalog
description: Inventory a supplied DCAT catalogue and identify evidence gaps before onboarding its datasets.
license: Apache-2.0
metadata:
  version: 0.1.1
  odps-display-name: Assess a DCAT catalogue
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

# Assess a DCAT catalogue

## Goal

Inventory a supplied DCAT catalogue and identify evidence gaps before onboarding its datasets.

## Inputs

Local DCAT RDF file or directory. An HTML report destination is optional.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Verify `open-data-products --version` and `open-data-products portfolio discover-dcat --help` in the selected project environment. The tested SDK is 0.9.0. If missing, install with `python -m pip install open-data-products==0.9.0` in that environment and recheck. No plugins or account are needed.

## Steps

Use the supplied path. Add `--output REPORT.html` only when a report is wanted. Read resource IDs and types, catalogue membership and distributions. Summarise findings with their evidence level and affected resource IRI. Use the command in the example with the caller's paths and values. Check the exit status before interpreting JSON.

## Decisions and review

Keep absent metadata and suggested opportunities separate from declarations in the RDF. A publisher field alone does not identify an approved product owner.

## Output

Return resource counts by type, dataset IRIs suitable for selection, recorded relationships, gaps and the requested report location.

## Example

Set `SKILL_DIR` to this installed skill folder's absolute path. Run from a scratch working directory.

```sh
open-data-products portfolio discover-dcat "$SKILL_DIR/examples/air-quality.ttl" --output inventory.html --json
```

Expect one catalogue and one dataset. The catalogue lists the air-quality dataset. Its CSV distribution has no declared licence. Use its dataset IRI as the input to the companion drafting skill.

Sample inputs: [air-quality.ttl](examples/air-quality.ttl).
