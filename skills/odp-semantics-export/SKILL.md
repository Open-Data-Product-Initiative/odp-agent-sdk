---
name: odp-semantics-export
description: Prepare a draft semantic document and ODPS profile from an SDK Semantics analysis report; this open
  export does not require a commercial license.
metadata:
  version: 0.1.0
  odps-display-name: Semantics Export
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
  odps-plugins: '[{"id":"open-data-products-semantics","required":true,"license_class":"open","store_plugin_id":"open-data-products-semantics"}]'
  odps-dependencies: '[]'
  odps-environments: '{"claude-code":{"evidence":null,"status":"untested","tested_versions":null},"codex":{"evidence":null,"status":"untested","tested_versions":null}}'
  odps-effects: '["read","local-write","network"]'
  odps-execution-paths: '["cli"]'
  odps-workflow-paths: '[]'
  odps-resources: '[]'
  odps-catalog-url: https://raw.githubusercontent.com/Maysano/Professional-skills-and-workflows/main/catalog/index.json
license: Apache-2.0
---

# Semantics Export

## Goal

Prepare a draft semantic document and ODPS profile from an SDK Semantics analysis report; this open export does not require a commercial license.

## Inputs

Assessment, associated semantic artifact, chosen output format and optional explicit decisions.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Use the project’s Python 3.12 environment. Check `python -m open_data_products_semantics.example wheat` first. If a dependency is missing, install it with permission:

```sh
python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@0fdee7e5fe307248a2114b9d0d8c6e7d34f0022a" "open-data-products-semantics @ git+https://github.com/Open-Data-Product-Initiative/open-semantics.git@629efcc548ec58ca9c2cdaabcd1f03b24946a9bc"
```

Recheck `open-data-products --version`, `python -m pip check`, and `python -m open_data_products_semantics.example wheat` in the same environment before resuming.

Check `python -m pip show open-data-products-semantics`. The store ID is `open-data-products-semantics`.

## Steps

Inspect `open-data-products semantics export --help` for the installed version. Review the report, candidate evidence, provenance, unresolved fields and the user's selection of optional decision input, output format and target paths. Automatic draft mappings are proposals, not human-approved semantics; distinguish them from decisions the user explicitly reviewed. The ODPS 4.3 target is a development draft, not a released 4.2 guarantee. Validate only with supported local schemas and accurately state what was checked. Do not overwrite the source product or files without an explicit choice.

### Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.

## Decisions and review

Keep proposed mappings distinct from mappings explicitly accepted by a reviewer.

## Output

Return the artifact and ODPS snippet with their relative references.

## Example

Export a reviewed field’s selected URI and retain an unresolved field in the detailed document.
