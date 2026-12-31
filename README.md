# Open Data Products Python SDK

[![PyPI version](https://img.shields.io/pypi/v/open-data-products.svg)](https://pypi.org/project/open-data-products/)
[![Python Support](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://github.com/Open-Data-Product-Initiative/odps-python)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/open-data-products?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/open-data-products)

`open-data-products` is a Python SDK and CLI for the
[OpenDataProducts.org](https://opendataproducts.org/) standards family:
ODPS, ODPC, ODPG, ODPV, and ODPR.

Use it to create and validate data product specifications from business needs,
build catalogs and graphs, and explore portfolio inputs. Connect to OpenMetadata
to discover evidence and manage product metadata, or prepare a coding-assistant
handover. Jira issue creation and optional handover delivery are separate workflows.
The SDK also supports LLM-assisted generation,
a local MCP server, and a standards-aware API for AI agents.

[Join the community on Slack](https://opendataproducts.org/join/) to ask SDK questions and share what you’re building.

## Install

```bash
pip install open-data-products
```

After installation, run setup in your project directory before using LLM or
platform commands:

```bash
open-data-products config setup
open-data-products config show
open-data-products config extensions list
```

Offline validation and inspection commands do not require setup.
For autonomous, non-interactive installation and validation, see the
[agent quickstart](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/autonomous-agent-quickstart.md)
and the [machine-readable discovery document](https://raw.githubusercontent.com/Open-Data-Product-Initiative/odp-agent-sdk/main/agent-discovery.json).
These describe the development branch; inspect the installed release's manifest
and command help for its actual capabilities.
Use `open-data-products config test` to test configured services; it sends a
short LLM prompt and may incur provider costs.
The setup menu can add a Databricks Ontos connection and show optional
extensions. Extension status is local dependency detection, not proof that an
integration can connect. Setup provides installation commands but does not
install packages; use the same Python environment as the SDK.

The separately maintained [Open Semantics extension](https://github.com/Open-Data-Product-Initiative/open-semantics) ([SDK usage guide](docs/user/semantics.md)) searches
vocabularies, analyzes sample JSON attributes, and prepares reviewed ODPS 4.3
development semantics artifacts.

Installed plugins can add their own interactive setup options by registering a
configuration entry point. Setup discovers them from installed package metadata
and runs plugin code only when selected. See the [plugin setup guide](docs/user/plugin-setup.md).

Optional extras:

```bash
# Jira Cloud integration
pip install "open-data-products[jira]"

# Outlook .msg intake support
pip install "open-data-products[email]"

# Data Contract CLI integration
pip install "open-data-products[contracts]"

# Data Contract CLI with optional connectors, when needed
pip install "datacontract-cli[all]"

# Databricks integrations
pip install "open-data-products[databricks]"

# Token-count measurement
pip install "open-data-products[measurements]"

# Embedded llama.cpp generation support
pip install "open-data-products[llama-cpp]"

# Development tools
pip install "open-data-products[dev]"
```

Python 3.12 or newer is required.
The Jira and Databricks extras install their separately distributed adapters.
DataHub is included in the base SDK; OpenMetadata is installed with
`pip install "open-data-products[openmetadata]"`. DataHub ODCS
ingestion requires additional dependencies described in its integration guide.
The packaged contract extras install `datacontract-cli` only on Python below
3.13; the measurements extra installs `tiktoken`.

The experimental [OpenMetadata integration](docs/integrations/openmetadata.md)
supports product discovery, ODPS export, reviewed creation and updates, domain
management, and contract attachment. It was tested against one OpenMetadata
2.1.0 deployment. Other versions and their export behavior require verification.

The preview [AWS integration](docs/integrations/aws.md) offers read-only
DataZone discovery through named connections. Live verification covers specific
domain configurations and synthetic resources; see the linked evidence.

The [common catalog interface](docs/integrations/catalog.md) provides consistent
read-only discovery commands across supported catalog connections.
The experimental [DataHub integration](docs/integrations/datahub.md) supports
catalog discovery, reviewed product and domain changes, and optional ODCS
ingestion. Its DataHub-specific behavior has not yet been verified live.

The experimental [Databricks Ontos integration](docs/integrations/databricks-ontos.md)
supports reviewed native product operations using the optional
`open-data-products[databricks]` dependency.

The proposed stable core, experimental surfaces, and release-candidate gates are
described in the [1.0 readiness plan](docs/releases/1.0-readiness.md).

## What It Provides

| Area | Capabilities |
|------|--------------|
| Cross-spec API | Detect, load, validate, explain, summarize, and resolve references across ODPS, ODPC, ODPG, and ODPV documents |
| CLI | Run validation, generation, catalog, graph, vocabulary, portfolio, OKF, contract, resource, manifest, and MCP workflows through `open-data-products` |
| Portfolio workflows | Build, refresh, sync, render, localize, explain, and inspect portfolio workspaces from objectives, use cases, signals, and product source lanes |
| Document intake | Read Markdown, text, YAML, JSON, EML, MSG with the `email` extra, DOCX, PPTX, PDF, CSV, and XLSX source files for portfolio workflows |
| Agent surfaces | Run a stdio MCP server with reviewed handover and Jira tools, and generate an ARWS-compatible agent manifest |
| LLM generation | Generate ODPC fragments, ODPG graphs, and ODPS product YAML from source notes using local or hosted providers |
| OpenMetadata | Connect, review and create products, manage domains, compare retrieved metadata, and attach ODCS contracts |
| Coding-assistant handover | Prepare OpenSpec planning drafts, enriched ODPS and a separate ODCS draft from business documents, with optional metadata discovery |
| Jira Cloud | Review and create issues with selected attachments; optionally deliver a prepared handover |
| Data Contracts | Wrap ODCS 3.0/3.1/3.2 contracts into conservative ODPS 4.2 drafts, resolve ODPS contract references, validate external contracts through optional `datacontract-cli`, extract schemas, check alignment, and generate reports |
| DCAT Catalog Intelligence | Inspect supplied DCAT RDF with evidence-bounded findings, render an offline report, and convert explicitly selected resources to private ODPS 4.2 drafts |
| DPROD interoperability | Validate explicit OMG DPROD 1.0 Beta 2 products offline, create ODPS 4.2 drafts, and export deterministic DPROD RDF with loss reports |

For read-only Unity Catalog and Databricks Marketplace metadata, see the
[Databricks workspace guide](docs/integrations/databricks-workspace.md).


## Offline diagnostics

```bash
open-data-products diagnostics
open-data-products diagnostics --json
```

Diagnostics checks local SDK, Python and dependency metadata, optional
extensions, and local generation and integration configuration. It does not
contact services, execute workflows, resolve Keychain credentials, or write an
activity log. A configured connection does not establish connectivity, credentials
or permissions. Missing optional configuration and extensions do not fail the
command. Each optional extension is listed separately; JSON includes individual
statuses and aggregate counts. Metadata and extension detection cannot prove
imports or compatibility. If a required import prevents the CLI from starting,
diagnostics cannot run; Python may show its own startup error.

Python itself may create bytecode caches while importing modules. Use
`python -B -m open_data_products.cli diagnostics` or `PYTHONDONTWRITEBYTECODE=1`
when the whole process must avoid those writes.

Human-readable CLI statuses use green for success, yellow for warnings and skipped
checks, and red for errors on interactive terminals. Control color per workspace:

```bash
open-data-products config pretty         # Show the current setting
open-data-products config pretty false   # Disable color
open-data-products config pretty true    # Enable color
```

The setting defaults to `true` and is saved in `.open-data-products/settings.yaml`.
`config show` and `config status --json` include it. `NO_COLOR=1`, a dumb terminal,
or non-interactive output suppresses color even when `pretty` is true. JSON and
redirected output stay plain.

JSON results have `schema_version: 1`, an ordered `checks` array and a `summary`
containing counts by status. Each check has `id`, `category`, `status`, `summary`,
`details`, and `suggested_action` (null or an object with `reason` and `command`;
the command can be null). The stable IDs are `sdk.version`, `runtime.python`,
`dependencies.required`, `dependencies.optional`, `config.generation`,
`config.integrations`, and `network.connectivity`. Status is `passed`, `warning`,
`failed`, or `skipped`. The command exits 0 when no checks fail, 1 for a failed
check or execution error, and 2 for invalid arguments. Structured command errors
use the normal CLI error envelope. Suggested commands are advice and are not run.
Diagnostics excludes credentials, environment variable names, connection names,
endpoint origins, configuration contents and raw exception messages from results.


Catalog interoperability stays deliberately conservative: DCAT inspection and
conversion use only caller-selected resources and produce private drafts;
DPROD validation is pinned to the normative Beta 2 namespace and exports
mapping-loss records. Neither workflow approves a product, invents missing
contract or business evidence, or claims ODPS/DPROD semantic equivalence.

## Quick CLI Examples

Most commands print human-readable output by default. Add `--json` for CI,
scripts, MCP clients, and agents.

For MCP product catalog and portfolio tools, reviewed writes, and usage
examples, see the [MCP catalog guide](docs/user/mcp-catalog.md).

Execution and argument errors in JSON mode are printed to stdout as an object
with `spec`, `kind: "Error"`, `valid: false`, and an `error` message. Argument
errors exit with code 2; execution errors normally exit with code 1. Human-mode
errors are printed to stderr. Validation, review, and partial-operation results
retain their own detailed report format, even when their exit status is nonzero;
check both the exit status and the report before retrying a platform write.

Run the SDK through Python:

```bash
# Validate and inspect standards documents
python3 -m open_data_products.cli validate examples/product.yaml
python3 -m open_data_products.cli explain examples/product.yaml --json
python3 -m open_data_products.cli refs examples/product.yaml --json
python3 -m open_data_products.cli summary examples/product.yaml

# Discover bundled schemas, prompts, vocabulary records, and guidance
python3 -m open_data_products.cli resources --json
python3 -m open_data_products.cli resources --id generation.prompt.system --json

# Agent surfaces
python3 -m open_data_products.cli manifest --json
python3 -m open_data_products.cli serve
```

After installation, the console script provides the same commands:

```bash
open-data-products validate examples/product.yaml
open-data-products explain examples/product.yaml --json
```

Create an ODPS draft from a business document using the configured LLM:

```bash
open-data-products generate --input business-brief.md --kind odps-product --output products/
```

Or create a draft product from an existing data contract without configuring
an LLM or metadata platform:

```bash
open-data-products product wrap-contract --input contract.yaml --output product.yaml
```

Prepare a coding-assistant handover from one business document or a folder:

The handover and Jira commands require SDK 0.9.0 or later. Check the installed
version with `open-data-products --version`.

```bash
open-data-products handover prepare --input business-briefs/ --json > results.json
# Add --discovery CONNECTION_NAME for optional metadata discovery.
```

If Jira delivery is explicitly requested, use the workspace returned in
`results.json` with `open-data-products jira deliver --input WORKSPACE`. Ordinary
Jira issues do not require an OpenSpec package. In the development split, use the
Professional Jira plugin's `professional-jira deliver --input WORKSPACE` instead.
Preparation and Jira delivery support
interactive reviews by default or non-interactive operation with `--mode agent`.
Agent mode sends business content to the selected provider and creates Jira issues
without confirmation. The resulting artifacts are unapproved drafts. See the
[handover guide](docs/integrations/handoff.md) for setup, evidence limits and
review requirements.

Create OpenMetadata products from reviewed ODPS 4.1 documents:

```bash
# Copy the bundled example into your project, then edit its endpoint.
open-data-products config integrations --copy-to connections.yaml
# Set OPENMETADATA_TOKEN in the environment, then select the connection.
open-data-products connect openmetadata --config connections.yaml

# Create new 4.1 drafts from business documents using a configured provider.
open-data-products generate --input business-brief.md --kind odps-product \
  --odps-version 4.1 --output products/

# Review the folder and confirm creation in OpenMetadata.
open-data-products openmetadata products create ./products --domain "Retail Banking"
open-data-products openmetadata products list
open-data-products openmetadata products search "campaign"
open-data-products openmetadata products export --output catalog.yaml

# Review changes to an existing product by UUID.
open-data-products openmetadata products update --id PRODUCT_UUID \
  --input product.yaml
```

The connection file references environment variables such as `OPENMETADATA_TOKEN`.
Generation, OpenMetadata, handover and Jira CLI commands load `.env` from the
working directory when present; existing process environment values take precedence. The platform command requires a
write-enabled profile and appropriate platform permissions. It checks for
possible duplicates and reports fields that might not be imported; generated
metadata is not evidence of approval. See the [integration guide](docs/integrations/openmetadata.md)
for setup, comparison, update and deletion, contract limitations, and JSON
automation.

Replace `Retail Banking` with the domain's exact OpenMetadata fully qualified
name (FQN); quote values with spaces. The FQN may differ from the display name.
For updates, the input product ID must match the OpenMetadata product name.
The review shows which source fields are applied; currently the file supplies
the title and description, while other ODPS fields are not applied.

OpenMetadata list, search and catalog export produce validated ODPC 1.0
catalogs. The catalog's `productVersion` records the OpenMetadata metadata
revision and labels its origin; it is not an independently verified product
release version.

Wrap an ODCS contract without changing its source:

```bash
open-data-products product wrap-contract --input contracts/orders.yaml \
  --output products/orders.yaml --json
```

The resulting ODPS document is a private draft with reported defaults and
missing business evidence. It uses the original contract as an external
reference unless `--inline-contract` is selected.

Choose the draft depth with optional enrichment:

```bash
# Minimal technical wrapper
open-data-products product wrap-contract --input contracts/orders.yaml --output products/orders.yaml

# Business description and discovery tags
open-data-products product wrap-contract --input contracts/orders.yaml --output products/orders.yaml --enrich

# Rich ODPS draft
open-data-products product wrap-contract --input contracts/orders.yaml --output products/orders.yaml --enrich --full-draft
```

See [Data Contract workflows](docs/user/data-contracts.md) for the generated
fields and provider configuration.

Inspect a DCAT catalog, then convert only a selected resource:

```bash
open-data-products portfolio discover-dcat ./catalogs --output catalog-intelligence.html
open-data-products product wrap-dcat --input catalog.ttl \
  --resource https://catalog.example/datasets/air-quality --output air-quality.yaml
```

See [DCAT Catalog Intelligence](docs/user/dcat-catalog-intelligence.md) for
format support, evidence boundaries, conversion mapping, and optional AI proposals.

Validate an explicit DPROD Beta 2 product, create an ODPS draft, or export an
ODPS definition as DPROD Turtle and JSON-LD:

```bash
open-data-products dprod-validate product.ttl --json
open-data-products product wrap-dprod --input product.ttl --resource https://example.test/products/air --output air.yaml
open-data-products product export-dprod --input air.yaml --output air
```

See [DPROD interoperability](docs/user/dprod-interoperability.md) for the
normative namespace, offline SHACL profile, mapping constraints, and loss
boundaries.

Discover technical portfolio evidence from a contract repository without
declaring any contract to be an approved data product:

    open-data-products portfolio discover-contracts contracts/ \
      --output portfolio-discovery/ --json

The command writes a normalized contract inventory, a source-linked Data
Contract Intelligence artifact, review-only typed opportunities, and a static
HTML report. The report separates standalone product candidates, multi-contract
boundary proposals, and rationalisation opportunities; it also lists contracts
without a current opportunity signal. Duplicate and schema-overlap findings are
technical evidence, not approved product boundaries.

Without `--json`, the command prints the same inventory, interface analysis,
priority evidence, typed opportunities, and no-current-signal contracts as the
HTML report. Use `--json` for the same information in structured form.

Portfolio source intake can be inspected without calling an LLM:

```bash
python3 -m open_data_products.cli portfolio intake \
  --objectives sources/objectives/ \
  --use-cases sources/use-cases/ \
  --signals sources/signals/ \
  --products sources/products/ \
  --config generation.config.yaml \
  --json
```

Portfolio build uses the same source lanes and prompt budget controls:

```bash
python3 -m open_data_products.cli portfolio build \
  --objectives sources/objectives/ \
  --use-cases sources/use-cases/ \
  --signals sources/signals/ \
  --products sources/products/ \
  --output generated/portfolio/
```

## LLM Generation

Generation defaults to local Ollama-compatible settings, and can also use
embedded llama.cpp, OpenAI-compatible local servers, NVIDIA NIM, Claude, and
hosted providers configured in `generation.config.yaml`.

```bash
open-data-products config generation --copy-to generation.config.yaml
open-data-products config generation --config generation.config.yaml --check

open-data-products generate \
  --config generation.config.yaml \
  --input source_docs/products/ \
  --kind product-reference \
  --output generated/
```

## Documentation

The full SDK guide that used to live in this README is now here:

- [Full SDK guide](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/full-sdk-guide.md)

Focused user guides:

- [Command guide](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/commands.md)
- [Portfolio intake guide](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/portfolio-intake.md)
- [LLM generation](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/generation.md)
- [Agent surface](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/agent-surface.md)
- [Recipe workflows](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/recipe-workflows.md)
- [Data Contract workflows](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/data-contracts.md)
- [DCAT Catalog Intelligence](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/dcat-catalog-intelligence.md)
- [DPROD interoperability](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/dprod-interoperability.md)
- [API reference](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/user/API.md)

Project references:

- [Documentation index](https://github.com/Open-Data-Product-Initiative/odps-python/blob/v0.7.0/docs/README.md)
- [Examples](https://github.com/Open-Data-Product-Initiative/odps-python/tree/v0.7.0/examples)
- [Agent handoff](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/llms.txt)

## Development

```bash
git clone https://github.com/Open-Data-Product-Initiative/odps-python
cd odps-python
pip install -e ".[dev]" -e packages/aws -e packages/openmetadata -e packages/jira -e packages/databricks
pytest -q
```

Before publishing a package, verify the PyPI description renders:

```bash
python3 -m build
python3 -m twine check dist/*
```

### Organization defaults for ODPS

Configure the organization used as the default data holder in generated ODPS drafts:

```sh
open-data-products config organization edit
open-data-products config organization show
open-data-products config show
```

You can also select **Organization** in `config setup`. The editor supports all
data holder fields in ODPS 4.1 and 4.2, including optional contact and address
details. It reviews the values before saving them in
`.open-data-products/organization.yaml`; this project-local file is ignored by
Git in this SDK checkout. Treat contact details as potentially personal data.

The configured details are added locally to generated ODPS drafts, including
products wrapped from ODCS, DCAT and DPROD. ODPS 4.1 uses `product.dataHolder`; ODPS 4.2
uses a language-keyed holder. Existing conflicting holder values are preserved
and reported for review. These defaults are proposals, not proof of ownership.
Organization details in a generated ODPS may be sent to an LLM during subsequent
handover preparation, subject to that workflow's provider review.

## Acknowledgments

Thanks to the Open Data Product Initiative community, Chris Howard / Kitard for
the original `odps-python` foundation, devlouie for the MCP layer and agent
surface, the OpenMetadata platform, and the Data Contract CLI project for the
optional contract execution engine.

## License

Apache License 2.0. See `LICENSE` for details.
