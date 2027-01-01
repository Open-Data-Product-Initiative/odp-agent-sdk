# Open Data Products Python SDK

[![PyPI version](https://img.shields.io/pypi/v/open-data-products.svg)](https://pypi.org/project/open-data-products/)

Turn a data contract into a data product specification, validate the result, and publish its metadata in a catalog. The `open-data-products` package provides a Python API, the `open-data-products` command, and a local MCP server for the [Open Data Products standards](https://opendataproducts.org/).

## Install

To install the published SDK from PyPI, run this in your virtual environment:

```sh
python -m pip install open-data-products
open-data-products --version
```

**Preparing for 1.0?** This README describes the 1.0 development tree, which requires Python 3.12 or newer. To try the examples before release, run `python -m pip install .` from a [source checkout](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk). Use `open-data-products --help` to see the commands available in your installed version.

## Try it with the bundled orders contract

In an empty directory, turn the sample **Confirmed Orders** contract into a private ODPS 4.2 draft. The example runs offline with the base package and writes one file.

```sh
open-data-products product wrap-contract --example orders --output orders-product.yaml
open-data-products validate orders-product.yaml --json
```

Look for `"valid": true` in the validation result. Open `orders-product.yaml` to see the embedded ODCS contract with ID `ORDERS-001`. To try your own contract, replace `--example orders` with `--input path/to/contract.yaml`.

Read the same file from Python:

```python
from open_data_products import validate_document

result = validate_document("orders-product.yaml")
print(result.spec, result.version, result.valid)  # odps 4.2 True
```

## What you can build

| Task | What the SDK produces |
| --- | --- |
| Describe a product and check its contract | An ODPS draft, validation findings, contract references and schema alignment reports |
| Build a portfolio from business documents | Product drafts, an ODPC catalog and an ODPG graph connecting objectives, use cases and products |
| Use a shared vocabulary or repeat a workflow | ODPV term lookups and relationship checks, or ODPR recipes for repeatable portfolio operations |
| Work with existing catalogs | Product and schema discovery, ODPS exports and platform-specific operations on configured connections |
| Give agents access to SDK tools | A machine-readable manifest, searchable skills and a stdio MCP server with a read-only mode |

Catalog interoperability stays deliberately conservative. DCAT conversion creates a private draft from a selected RDF resource. DPROD export reports information lost in the mapping. Neither workflow approves a product. Generated specifications and LLM-assisted handovers need domain review.

## Optional integrations

DataHub discovery is included in the base package. Install an adapter for AWS DataZone, Databricks, Jira or OpenMetadata in the same environment as the SDK. For example:

```sh
python -m pip install "open-data-products[openmetadata]"
```

When testing from source before publication, install the matching adapter from the same checkout, for example `python -m pip install . ./packages/openmetadata`. Run `open-data-products config setup` to configure platform or LLM access and `open-data-products diagnostics` to inspect the local installation.

| Extra | Purpose |
| --- | --- |
| `aws`, `databricks`, `jira`, `openmetadata` | Install the corresponding platform adapter |
| `contracts` | Install Data Contract CLI for external linting and export on Python 3.12 |
| `mcp` | Install the modern MCP transport |
| `email`, `measurements`, `llama-cpp`, `keyring` | Read Outlook MSG files, measure token counts, run embedded generation, or access a credential store |
| `dev` | Install contributor tools for testing and packaging |

[Open Semantics](https://github.com/Open-Data-Product-Initiative/open-semantics) is a separately maintained extension for vocabulary search and field mapping.

## Documentation

- [User guide](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/full-sdk-guide.md) · [CLI reference](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/cli-command-reference.md) · [Python API](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/API.md)
- [Data contracts](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/data-contracts.md) · [DCAT catalog intelligence](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/dcat-catalog-intelligence.md) · [DPROD interoperability](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/dprod-interoperability.md)
- [Agent quickstart](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/autonomous-agent-quickstart.md) · [Skill discovery](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/user/skill-library.md) · [Worked examples](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/tree/main/examples/guides)
- [1.0 compatibility and migration](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/docs/releases/1.0-readiness.md) · [Issue tracker](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/issues) · [Join the community on Slack](https://opendataproducts.org/join/)

## Acknowledgments and license

Thanks to the Open Data Product Initiative community, Chris Howard / Kitard for the original `odps-python` foundation, devlouie for the MCP layer and agent surface, the OpenMetadata platform, and the Data Contract CLI project for the optional contract execution engine.

[Apache License 2.0](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/main/LICENSE)
