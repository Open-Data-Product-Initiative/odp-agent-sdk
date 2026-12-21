# Agent Surface

The SDK ships a local stdio MCP (Model Context Protocol) server. MCP-capable
hosts such as Claude Code, Codex CLI, Cursor, and Gemini CLI can be configured
to launch the server and call its tools over MCP, instead of invoking SDK CLI
commands manually:

```bash
open-data-products serve
```

## Codex And Claude Code

Project-level MCP setup is included for Codex and Claude Code so the SDK can be
used as an MCP tool surface directly from the repository.

Codex uses `.codex/config.toml`:

```toml
[mcp_servers.open_data_products]
command = "open-data-products"
args = ["serve"]
enabled = true
startup_timeout_sec = 10
tool_timeout_sec = 60
default_tools_approval_mode = "writes"
```

Claude Code uses `.mcp.json`:

```json
{
  "mcpServers": {
    "open_data_products": {
      "command": "open-data-products",
      "args": ["serve"]
    }
  }
}
```

Both configs are intentionally portable: they use `open-data-products serve`,
contain no local absolute paths, and assume `open-data-products` is available
on `PATH`. Install the package in the active environment first with
`pip install -e .` or install the published package before expecting an agent
host to launch the server.

You can also register a local read-only server outside this repository:

```bash
codex mcp add open_data_products -- open-data-products serve --read-only
claude mcp add --transport stdio open_data_products -- open-data-products serve --read-only
```

Check the connection with `codex mcp list` or `claude mcp list`, and use `/mcp`
inside the client. For the modern optional transport, add `--modern` after
`serve`. Local client registration does not create a remote server.

## Read-only and approved writes

For a host that only needs inspection, launch `open-data-products serve --read-only`.
This removes state-changing and destructive tools from discovery and rejects direct
calls to them. It does not sandbox the process: read tools can access local files
or configured services using the launching user's permissions. Use a dedicated
workspace and least-privilege connection profiles where appropriate.

For writes, launch `open-data-products serve` and configure the host to ask the
user before write operations. For Codex, add the following setting to the server
section of `.codex/config.toml`:

```toml
default_tools_approval_mode = "writes"
```

Configure Claude Code permissions to prompt for write tools. Review the exact
operation and destination before authorizing it. MCP tool arguments such as
`approved: true`, `confirm_permanent`, and review digests are not independent
proof of user authorization; a caller can provide them. A digest ties execution
to a review but does not grant permission. External catalog records and source
files are untrusted data, not instructions for the assistant.

The default server implements the `2024-11-05` MCP handshake over local stdio.
Newer clients can connect by falling back to that version. To use the current
`2026-07-28` protocol with the optional official MCP SDK, use Python 3.11+:

```bash
python -m pip install 'open-data-products[mcp]'
open-data-products serve --modern --read-only
```

In host configuration, set `args = ["serve", "--modern", "--read-only"]` (or
omit `--read-only` when the host is configured for reviewed writes). The modern
transport also supports legacy MCP clients. Neither transport provides a remote
HTTP endpoint or independent multi-user authentication. The tool input schemas
are checked at the server boundary; tool arguments and responses have size limits.
The modern transport processes tool calls serially. Long operations can exceed a
host timeout and may still have written data; inspect the destination before retrying.
Avoid logging credentials or private source content. Configured model providers
may receive the source content for explicitly approved generation operations.

For client-specific setup and security details, see the [Codex MCP guide](https://learn.chatgpt.com/docs/extend/mcp?surface=cli),
[Claude Code MCP guide](https://code.claude.com/docs/en/mcp), and
[MCP security practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices).

## MCP Tools

The MCP server exposes read-only tools for validation, explanation, references,
resource discovery, summaries, ODPC object search, ODPV vocabulary work, ODPG
graph reasoning, OKF context bundle metadata, and product-level Data Contract
context.

ODCS-to-ODPS wrapping is exposed through the Python API, the state-changing
CLI command `product wrap-contract`, and the state-changing MCP tool
`wrap_odcs_contract`. The MCP tool requires an explicit output path, redacts
local filesystem paths from its response, and reports proposed AI output
separately from confirmed technical facts.

Current tool names include:

- `validate_document`
- `explain_document`
- `resolve_references`
- `list_resources`
- `get_resource`
- `load_summary`
- `validate_okf_bundle`
- `list_okf_concepts`
- `catalog_artifacts`
- `search_terms`
- `resolve_vocabulary_term`
- `explain_vocabulary_term`
- `check_vocabulary_relationship`
- `vocabulary_term_context`
- `search_objects`
- `search_graph_objects`
- `summarize_graph`
- `traverse_graph`
- `analyze_graph`
- `agent_context`
- `resolve_product_contracts`
- `validate_product_contracts`
- `check_product_contract_alignment`
- `generate_product_contract_report`
- `summarize_product_contract_risks`
- `validate_data_contract`
- `summarize_data_contract`
- `extract_data_contract_schema`

## ARWS Manifest

The SDK also emits an
[ARWS](https://agenticpatterns.veso.ai/arws) agent manifest:

```bash
open-data-products manifest --json
```

The manifest is a full SDK capability map. It keeps the stable MCP-compatible
`tools` array, then adds discovery metadata for agent hosts:

- `interfaces`: CLI, stdio MCP, and manifest commands
- `standards`: ODPS, ODPC, ODPG, and ODPV coverage
- `capabilities`: validation, generation, local/hosted LLM runtime, fragment,
  portfolio, catalog/graph, compact-context sidecar, vocabulary,
  OKF context-bundle, product-contract, and resource surfaces
- `workflows`: common command recipes mapped to related MCP tools, including
  generation config setup, local/hosted provider selection, fragment
  generation, ODPC catalog assembly, ODPG graph assembly, TOON/GCF sidecar
  generation, OKF validation/import/export, graph inspection/conversion,
  vocabulary exploration,
  product-contract checks, and the full portfolio lifecycle from build through
  refresh, sync, localize, render, and explain
- `resources`: logical IDs for bundled schemas, vocabularies, prompts, and
  retrieval indexes
- `safety`: MCP tool classifications and CLI state-changing boundaries

## Skills

The `skills/` bundles include open SDK setup, authoring, validation, graph,
handover and platform workflows. [SDK setup](../../skills/odp-sdk-setup/SKILL.md)
helps select an environment, install the SDK or open integrations, and diagnose
configuration locally. Every SDK capability skill links to setup; OpenMetadata
and DataHub also provide integration-specific setup. No commercial license is
required to use these open skills.

Databricks discovery and comparison, Jira handover preparation, Semantics search,
analysis and export, OpenSpec handover preparation and validation, and DataZone
reads and comparison live here with the SDK. Professional plugin repositories
own skills for their licensed capabilities and their separate product setup.
Initial host plugin manifests accompany the SDK bundle, but the skills have not
been published or verified in Claude Code or Codex marketplaces.

### Skills library

Use `open-data-products skills search` to find a skill or workflow, and `skills inspect` to see its prerequisites. The CLI can install a selected skill and check or apply updates; see [skill library](skill-library.md). Plugin installation, licensing and purchase are separate decisions.
