# CLI command reference

Command names and descriptions are extracted from the SDK CLI. Run `open-data-products COMMAND --help` for required arguments, options, and examples; replace `COMMAND` with a full command path. `-h` / `--help` shows help and `-V` / `--version` shows the SDK version. Many commands support `--json`; check each command’s help.

Platform commands require an appropriate configured connection. Databricks commands below require the optional Databricks distribution; without it, the CLI shows an installation hint. The `products` top-level name is a compatibility alias for `openmetadata`.

Some commands write files, call LLM providers, or modify remote services; check their help before execution. For detailed workflows, see [Command Guide](commands.md).

## Installed tool extensions

Installed extensions can register a tool as a top-level SDK command. The free
[DuckDB integration](https://github.com/Open-Data-Product-Initiative/duckdb-integration)
provides `open-data-products duckdb inspect FILE --date-column COLUMN --json`
to report the Parquet schema, row count and observed date coverage.

## General and configuration

| Command | What it does |
| --- | --- |
| `open-data-products diagnostics` | Inspect the local SDK installation offline. |
| `open-data-products validate` | Validate a document. |
| `open-data-products explain` | Explain a document. |
| `open-data-products refs` | List document references. |
| `open-data-products resources` | List SDK resources. |
| `open-data-products summary` | Lightweight artifact reference for a document. |
| `open-data-products config` | Set up, inspect or copy SDK configuration. |
| `open-data-products generate` | Generate selected YAML artifacts with configured LLMs. |
| `open-data-products manifest` | Emit the ARWS agent manifest. |
| `open-data-products serve` | Run the MCP server over stdio. |
| `open-data-products jira` | Review or create a Jira Cloud issue. |
| `open-data-products connect` | Select a platform connection for this workspace. |
| `open-data-products jira deliver` | Review and deliver a prepared handover to Jira. |
| `open-data-products config setup` | Run interactive configuration setup. |
| `open-data-products config status` | Inspect configuration status; `--test` also checks platform connections. |
| `open-data-products config show` | Show configuration. |
| `open-data-products config test` | Test configured connections or providers. |
| `open-data-products config llm` | Manage LLM providers with supported operations such as `add`, `list`, `edit`, and `use`. |
| `open-data-products config connections` | Manage platform connections with supported operations such as `add`, `list`, and `edit`. |
| `open-data-products config extensions` | Inspect and manage extensions. |
| `open-data-products config credentials` | Manage credential references. |
| `open-data-products config organization` | Configure organization settings. |
| `open-data-products config pretty` | Inspect or set human-readable output formatting. |
| `open-data-products config generation` | Inspect, validate, or copy the generation configuration template. |
| `open-data-products config recipes` | Inspect, validate, or copy the recipe configuration template. |
| `open-data-products config integrations` | Inspect, validate, or copy the integration configuration template. |

## Open Knowledge Foundation

| Command | What it does |
| --- | --- |
| `open-data-products okf-validate` | Validate an OKF bundle. |
| `open-data-products okf-summary` | Summarize an OKF bundle without concept bodies. |
| `open-data-products okf-import` | Write OKF concepts as generation source documents. |
| `open-data-products okf-export` | Export ODPC catalog or portfolio artifacts as OKF. |

## Recipes

| Command | What it does |
| --- | --- |
| `open-data-products recipe` | List, validate, and dry-run workflow recipes. |
| `open-data-products recipe list` | List packaged starters or recipe metadata from recipes.config.yaml. |
| `open-data-products recipe validate` | Validate one ODPR Recipe, Provider, or RecipeCatalog. |
| `open-data-products recipe catalog` | Build a metadata-only ODPR RecipeCatalog. |
| `open-data-products recipe starter-catalog-check` | Validate the packaged starter RecipeCatalog and referenced recipes. |
| `open-data-products recipe init` | Create a workspace from a packaged starter recipe. |
| `open-data-products recipe explain` | Explain a starter or local recipe without executing it. |
| `open-data-products recipe search` | Search bundled ODPR recipe guidance. |
| `open-data-products recipe run` | Plan or execute one workflow recipe. |
| `open-data-products recipe plan` | Alias for recipe run --dry-run. |
| `open-data-products recipe dry-run` | Alias for recipe run --dry-run. |

## Catalogs (ODPC)

| Command | What it does |
| --- | --- |
| `open-data-products odpc-summary` | Summarize an ODPC catalog. |
| `open-data-products odpc-build` | Build an ODPC catalog from fragments. |
| `open-data-products odpc-search` | Search ODPC catalog object guidance. |
| `open-data-products odpc-artifacts` | Generate or check derived ODPC catalog artifacts. |

## Vocabulary (ODPV)

| Command | What it does |
| --- | --- |
| `open-data-products odpv-summary` | Summarize an ODPV vocabulary. |
| `open-data-products odpv-search` | Search ODPV vocabulary terms. |
| `open-data-products odpv-resolve` | Resolve text or aliases to a canonical ODPV term. |
| `open-data-products odpv-explain` | Return one canonical ODPV term packet. |
| `open-data-products odpv-relationship` | Check ODPV relationship domain/range compatibility. |
| `open-data-products odpv-context` | Return an agent-ready ODPV term context packet. |
| `open-data-products odpv-profile-validate` | Validate an exact ODPV 1.1 profile. |
| `open-data-products odpv-profile-resolve` | Resolve mappings in an exact ODPV 1.1 profile. |
| `open-data-products odpv-profile-transform` | Transform a bounded document through an exact ODPV 1.1 profile. |

## Graphs (ODPG)

| Command | What it does |
| --- | --- |
| `open-data-products odpg-summary` | Summarize an ODPG graph. |
| `open-data-products odpg-build` | Build an ODPG graph from ODPC fragments. |
| `open-data-products odpg-traverse` | Discover ODPG relationship paths from a node. |
| `open-data-products odpg-analyze` | Run ODPG strategic and governance checks. |
| `open-data-products odpg-agent-context` | Extract ODPG context around a focus node. |
| `open-data-products odpg-generate` | Generate a standalone ODPG graph explorer. |
| `open-data-products odpg-convert` | Convert external graph formats to ODPG YAML. |

## Portfolio and interoperability

| Command | What it does |
| --- | --- |
| `open-data-products portfolio` | Portfolio workspace workflows. |
| `open-data-products portfolio build` | Build a portfolio workspace from source lanes. |
| `open-data-products portfolio discover-contracts` | Discover review-only candidates from ODCS contracts. |
| `open-data-products portfolio refresh` | Refresh a portfolio workspace from saved source lanes. |
| `open-data-products portfolio intake` | Inspect portfolio source intake without calling an LLM. |
| `open-data-products portfolio discover-dcat` | Analyze a local or bounded remote DCAT catalog. |
| `open-data-products portfolio discover-dprod` | Analyze explicit DPROD 1.0 Beta 2 products. |
| `open-data-products portfolio sync` | Sync edited YAML artifacts without calling an LLM. |
| `open-data-products portfolio localize` | Localize portfolio HTML pages without changing YAML artifacts. |
| `open-data-products portfolio render` | Render one static browser-viewable portfolio page. |
| `open-data-products portfolio explain` | Summarize a portfolio workspace. |
| `open-data-products dprod-validate` | Validate RDF against pinned DPROD 1.0 Beta 2 shapes. |

## Handover and products

| Command | What it does |
| --- | --- |
| `open-data-products handover` | Prepare and validate coding-assistant handovers. |
| `open-data-products handover prepare` | Prepare a draft handoff for each business document. |
| `open-data-products handover validate` | Validate a generated handover with the OpenSpec CLI. |
| `open-data-products product` | Product-level orchestration workflows. |
| `open-data-products product check-contract` | Validate an ODPS product and an external Data Contract. |
| `open-data-products product resolve-contracts` | Resolve Data Contract references from an ODPS product. |
| `open-data-products product contract-report` | Generate a static product-level Data Contract report. |
| `open-data-products product align-contract` | Check static ODPS-to-Data Contract alignment. |
| `open-data-products product contract-schema` | Extract a normalized schema summary from a Data Contract. |
| `open-data-products product export-contract` | Export a Data Contract through datacontract-cli. |
| `open-data-products product audit` | Run static product checks, including Data Contracts when referenced. |
| `open-data-products product wrap-contract` | Generate an ODPS 4.2 draft from an ODCS contract. |
| `open-data-products product wrap-dcat` | Generate an ODPS 4.2 draft from a selected DCAT resource. |
| `open-data-products product wrap-dprod` | Generate an ODPS 4.2 draft from a DPROD DataProduct. |
| `open-data-products product export-dprod` | Write deterministic DPROD Turtle and JSON-LD from ODPS. |

## Platform catalog

| Command | What it does |
| --- | --- |
| `open-data-products catalog` | Browse products in the selected platform. |
| `open-data-products catalog list` | List product references. |
| `open-data-products catalog search` | Search product references. |
| `open-data-products catalog get` | Retrieve a product summary. |
| `open-data-products catalog revisions` | List product revisions when supported. |
| `open-data-products catalog asset` | Inspect an asset when supported. |
| `open-data-products catalog schema` | Inspect a table schema when supported. |

### AWS DataZone and Glue

AWS also provides a dedicated command group backed by the shared catalog
operations. Install `open-data-products[aws]` and configure an AWS connection
first. For example, with a connection named `aws`:

```sh
open-data-products connect aws
open-data-products aws products list --scope inventory --json
open-data-products aws products search "sales" --scope listings --json
open-data-products aws products get --id PRODUCT_ID --json
open-data-products aws products revisions --id PRODUCT_ID --json
open-data-products aws assets get --id ASSET_ID --json
open-data-products aws schema get --database DATABASE --table TABLE --json
```

AWS list and search require `--scope`: `inventory` searches products in the
configured project, while `listings` searches published products. Inventory
requires a project in the connection. Revision, asset, and Glue schema
inspection currently support AWS only. The equivalent `catalog` paths remain
available. See the [AWS integration guide](../integrations/aws.md) for
configuration, permissions, and further options.

## AWS commands

| Command | What it does |
| --- | --- |
| `open-data-products aws` | Inspect AWS DataZone and Glue. |
| `open-data-products aws products` | Inspect AWS products and published listings. |
| `open-data-products aws products list` | List inventory products or published listings. |
| `open-data-products aws products search` | Search inventory products or published listings. |
| `open-data-products aws products get` | Retrieve a product summary, optionally at a revision. |
| `open-data-products aws products revisions` | List product revisions. |
| `open-data-products aws assets` | Inspect DataZone assets. |
| `open-data-products aws assets get` | Retrieve an asset, optionally at a revision. |
| `open-data-products aws schema` | Inspect Glue table schemas. |
| `open-data-products aws schema get` | Retrieve a Glue table schema. |

## OpenMetadata

| Command | What it does |
| --- | --- |
| `open-data-products openmetadata` | Work with products in OpenMetadata (products is a compatibility alias). |
| `open-data-products openmetadata api` | Advanced reviewed OpenMetadata operations. |
| `open-data-products openmetadata api list` | List configured connection names. |
| `open-data-products openmetadata api check` | Check read connectivity. |
| `open-data-products openmetadata api discover` | Discover bounded read-only context. |
| `open-data-products openmetadata api domains` | List available OpenMetadata domains. |
| `open-data-products openmetadata api domain-create` | Review or create an OpenMetadata domain. |
| `open-data-products openmetadata api products` | Read, create, update or delete platform products. |
| `open-data-products openmetadata api products list` | List one page of products. |
| `open-data-products openmetadata api products search` | Search platform data products. |
| `open-data-products openmetadata api products compare` | Compare source ODPS with a retrieved product. |
| `open-data-products openmetadata api products get` | Retrieve a product. |
| `open-data-products openmetadata api products create` | Review or explicitly create an ODPS product. |
| `open-data-products openmetadata api products publish-fields` | Review or publish selected ODPS fields as custom properties. |
| `open-data-products openmetadata api products recover-create` | Find possible outcomes of an uncertain create (read-only). |
| `open-data-products openmetadata api products contract-import` | Review or import an ODCS contract for a data product. |
| `open-data-products openmetadata api products contract-get` | Retrieve a data product's effective contract. |
| `open-data-products openmetadata api products contract-source` | Save the original SDK-preserved ODCS contract. |
| `open-data-products openmetadata api products delete` | Review or permanently delete a product. |
| `open-data-products openmetadata api products update` | Review or update a product's title, description or domain. |
| `open-data-products openmetadata list` | List products. |
| `open-data-products openmetadata search` | Search products. |
| `open-data-products openmetadata get` | Retrieve a product. |
| `open-data-products openmetadata compare` | Compare source with a product. |
| `open-data-products openmetadata create` | Review and create products in OpenMetadata interactively. |
| `open-data-products openmetadata export` | Export OpenMetadata products as an ODPC catalog. |
| `open-data-products openmetadata discover` | Discover read-only catalog evidence. |
| `open-data-products openmetadata products` | Manage OpenMetadata data products. |
| `open-data-products openmetadata products list` | List products. |
| `open-data-products openmetadata products search` | Search products. |
| `open-data-products openmetadata products get` | Retrieve a product. |
| `open-data-products openmetadata products compare` | Compare source with a product. |
| `open-data-products openmetadata products create` | Review and create products in OpenMetadata interactively. |
| `open-data-products openmetadata products export` | Export OpenMetadata products as an ODPC catalog. |
| `open-data-products openmetadata products update` | Review and update a product by UUID. |
| `open-data-products openmetadata products delete` | Review and permanently delete a product by UUID. |

## DataHub

| Command | What it does |
| --- | --- |
| `open-data-products datahub` | Inspect and manage DataHub catalog metadata. |
| `open-data-products datahub check` | Check the DataHub connection. |
| `open-data-products datahub discover` | Discover DataHub catalog context. |
| `open-data-products datahub domains` | List DataHub domains. |
| `open-data-products datahub domain-create` | Review or create a DataHub domain. |
| `open-data-products datahub products` | Manage DataHub products. |
| `open-data-products datahub products list` | List DataHub products. |
| `open-data-products datahub products search` | Search DataHub products. |
| `open-data-products datahub products create` | Review or create a DataHub product. |
| `open-data-products datahub products update` | Review or update a DataHub product. |
| `open-data-products datahub products delete` | Review or delete a DataHub product. |
| `open-data-products datahub products export` | Export one DataHub product as ODPS. |
| `open-data-products datahub products compare` | Compare an ODPS source with a DataHub product. |
| `open-data-products datahub products assign` | Review or assign owners, tags, or a domain to a DataHub product. |
| `open-data-products datahub products contract-import` | Review or import a product contract. |
| `open-data-products datahub products contract-get` | Retrieve a product contract. |
| `open-data-products datahub get` | Retrieve DataHub entity metadata. |
| `open-data-products datahub lineage` | Inspect DataHub lineage. |

## Databricks

| Command | What it does |
| --- | --- |
| `open-data-products databricks` | Work with Databricks services. |
| `open-data-products databricks unity-catalog` | Inspect governed Databricks assets. |
| `open-data-products databricks unity-catalog catalogs` | Inspect catalogs. |
| `open-data-products databricks unity-catalog catalogs list` | List one page of visible catalogs. |
| `open-data-products databricks unity-catalog catalogs get` | Inspect one catalog. |
| `open-data-products databricks unity-catalog schemas` | Inspect schemas. |
| `open-data-products databricks unity-catalog schemas list` | List one page of visible schemas. |
| `open-data-products databricks unity-catalog schemas get` | Inspect one schema. |
| `open-data-products databricks unity-catalog tables` | Inspect tables. |
| `open-data-products databricks unity-catalog tables list` | List one page of visible tables. |
| `open-data-products databricks unity-catalog tables get` | Inspect one table and its columns. |
| `open-data-products databricks unity-catalog tables compare` | Compare a local contract model with table metadata. |
| `open-data-products databricks unity-catalog statements` | Inspect a submitted SQL statement. |
| `open-data-products databricks unity-catalog statements get` | Get a SQL statement state. |
| `open-data-products databricks marketplace` | Inspect Databricks Marketplace listings. |
| `open-data-products databricks marketplace listings` | Inspect Marketplace listings. |
| `open-data-products databricks marketplace listings list` | List one page of Marketplace listings. |
| `open-data-products databricks marketplace listings get` | Inspect one Marketplace listing. |
| `open-data-products databricks ontos` | Work with Ontos. |
| `open-data-products databricks ontos products` | Inspect Ontos products. |
| `open-data-products databricks ontos products list` | List products as an ODPC catalog or native records. |
| `open-data-products databricks ontos products search` | Search products and return an ODPC catalog. |
| `open-data-products databricks ontos products compare` | Compare an ODPS source with an Ontos product. |
| `open-data-products databricks ontos products export` | Export visible products as an ODPC catalog. |
| `open-data-products databricks ontos products get` | Retrieve a product or prepare an ODPS draft. |
