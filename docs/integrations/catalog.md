# Common catalog discovery

The common catalog façade provides the same read-only commands for OpenMetadata, DataHub, Databricks Ontos and the AWS preview. It uses existing platform adapters and does not change write behavior. AWS live verification covers specific configurations and synthetic resources; DataHub has not been verified live. See the platform guides for details.

Select an existing connection:

```sh
open-data-products connect CONNECTION
open-data-products connect status
open-data-products catalog list --json
open-data-products catalog search "customer" --json
open-data-products catalog get --id PRODUCT_ID --json
```

A selected workspace connection is reused. `connect status` shows the local workspace selection or configuration default, including the platform and available endpoint or AWS region and domain. It does not contact the platform or verify that credentials or connectivity still work. Use `connect` to check access again. A connection literally named `status` can be selected with `connect status --config connections.yaml`. `--connection` overrides the name for catalog operations; `--config` selects another connection file and uses that file's default unless `--connection` is also given. Run `catalog COMMAND --help` for options. Product IDs are native to the chosen platform, not portable ODPS identifiers.

For AWS, specify the scope for every list or search:

```sh
open-data-products connect aws
open-data-products catalog list --scope inventory --json
open-data-products catalog search "customer" --scope listings --json
open-data-products catalog get --id PRODUCT_ID --json
```

Inventory products and published listings are different entities. A listing result's `id` is the associated product ID when AWS provides it, and `listing_id` identifies the listing. A missing product ID is reported; inventory retrieval may require permissions beyond listing visibility. The product summary includes linked AWS asset references, glossary terms and metadata forms when available.

List and search responses use a shared envelope with `platform`, `connection`, `scope`, `items`, `next_cursor`, `complete` and `warnings`. Pass a returned cursor to the same command and query using `--cursor`. Results reflect caller permissions and may change while paging; `complete` only describes the traversal of the current query, not a consistent snapshot. A null `complete` means completeness is unknown. Ontos returns no continuation cursor through this façade, and truncation is reported. `get` returns the same ID, name and description fields for every platform, without inventing missing values. For AWS, `catalog get --id PRODUCT_ID --revision REVISION` selects a product revision.

AWS also supports these shared commands:

```sh
open-data-products catalog revisions --id PRODUCT_ID --json
open-data-products catalog asset --id ASSET_ID --json
open-data-products catalog schema --database DATABASE --table TABLE --json
```

`asset` accepts `--revision`; `schema` accepts `--catalog-id` when needed. These operations currently report unsupported for other platforms; they do not imply cross-platform capability or schema equivalence.

`catalog draft --id PRODUCT_ID --language en --json` creates an AWS ODPS 4.2 draft in the response without modifying AWS. AWS requires an explicit language; the draft is incomplete and includes validation and mapping evidence. Ontos also supports its existing native draft mapping, with English as an explicit mapping assumption; OpenMetadata and DataHub draft generation are not supported by this command. `catalog compare --id PRODUCT_ID --source product.yaml --json` compares against the selected connection. OpenMetadata requires `--domain`; AWS requires `--language` and compares only name and description, reporting other fields as unverified. DataHub compares an SDK-preserved ODPS source and the current native name and description; it cannot reconstruct a source that was not preserved. See the platform guides for details.

Python callers can reuse the same façade:

```python
from open_data_products import CatalogFacade, load_integration_config, open_integration

profile = load_integration_config("connections.yaml").select("aws")
with open_integration(profile) as adapter:
    catalog = CatalogFacade(adapter)
    page = catalog.products(scope="inventory")
    product = catalog.get("PRODUCT_ID")
```

The common layer exposes reads only. It does not infer equivalent permissions, ownership, business approval or write capabilities across platforms. Existing MCP tools remain platform-specific and are not routed through this façade.
