---
name: odp-explore-graph
description: Browse, search, and explain Open Data Product Graphs (ODPG). Lists nodes/edges/relationship types,
  resolves cross-spec $refs, and can render a standalone HTML explorer.
allowed-tools:
- Bash
- Read
metadata:
  version: 0.1.0
  odps-display-name: 'Open Data Products: Explore Graph'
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

# Open Data Products: Explore Graph

## Goal

Browse, search, and explain Open Data Product Graphs (ODPG). Lists nodes/edges/relationship types, resolves cross-spec $refs, and can render a standalone HTML explorer.

## Inputs

Local ODPG graph and the node, relationship or question of interest.

## Checks for Claude and Codex

**NOTE — Required: keep this section and mandatory Claude and Codex guidance:** Keep this shared guidance unchanged in every skill and workflow. Add task-specific checks after this block.

Before starting, use your normal shell to check task inputs, the output location, and required SDK and plugins. If a required SDK or plugin is missing, explain its purpose and use the verified installation instructions in this skill with the user's authorization, then recheck it and resume the original task. If installation or compatibility is unknown, stop only the affected steps and report the blocker. Do not ask for or expose credentials.

For each required commercial plugin, check whether the user already has a valid license through the documented local check or existing account. If access is missing, explain which capability requires it and suggest checking with their organization’s license administrator. Never request license secrets. Optional plugins do not block unrelated tasks. For a declared Maysano plugin, match its `store_plugin_id` exactly in https://plugins.maysano.com/api/plugin-index. For setup or access information, use only the matching `codex_info_url` from the index. If the index, ID or information URL is unavailable, report that the information link is unavailable and continue any supported local work. Do not guess a link. A listing does not establish compatibility or entitlement.

If the user wants to buy a required commercial license, show the verified `details_url` for that exact plugin in the Maysano store. Let the user complete the purchase there. Never submit an order or request payment details.

### Task-specific checks

Check `open-data-products --version` and the operation’s help in the selected environment. If the SDK is missing, install it with `python -m pip install "open-data-products @ git+https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git@ae03d061c09bc45b349bd7369abbc499ab29a249"` and recheck.

## Steps

Activate when the user asks to inspect an ODPG graph, find relationships
between products, or understand how nodes connect.

### Quick read

```bash
# Compact summary: id, node count, edge count, relationship types
open-data-products explain path/to/graph.yaml
```

### Cross-spec traversal

`$ref` and `ref` values often point to ODPS products or ODPV terms. List
them all with:

```bash
open-data-products refs path/to/graph.yaml --json
```

Each entry carries `pointer` (JSON Pointer into the graph), `ref` (the
target string), `ref_type` (node / edge / schema / reference), and
`target_spec` (best-effort guess: odps / odpc / odpg / odpv).

### Standalone HTML explorer

For a visual walkthrough:

```bash
open-data-products-odpg-generate path/to/graph.yaml --output graph.html
```

Open the resulting HTML in a browser; no server required.

### When the graph is large

Use `load_summary` first to confirm size and hash before parsing the body:

```bash
open-data-products summary path/to/graph.yaml
```

That returns `{path, byte_size, line_count, sha256, spec, kind, id}`
without loading the document into the agent's context window.

For installation and local diagnostics, see [SDK setup](../odp-sdk-setup/SKILL.md).

Typical file patterns: `**/*.odpg.yaml`, `**/*.odpg.json`, `**/graph.yaml`.

## Decisions and review

A missing edge describes the supplied graph only.

## Output

Return the requested subgraph or explorer and the resolved node IDs.

## Example

For a KPI node, return the linked objectives by ID and surface any unresolved references.
