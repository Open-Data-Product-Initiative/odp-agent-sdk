# Databricks Unity Catalog and Marketplace

The SDK provides read-only access to Databricks Unity Catalog metadata and
Marketplace listings. It does not create, update, delete, or publish objects.
A potential commercial write extension is a future plan, not an available product.

Install the optional integration with `pip install 'open-data-products[databricks]'`.
The integrations use the existing browser-based Databricks OAuth login. An Ontos
connection can be used for reads, or add workspace-only profiles:

```yaml
version: 1
default_connection: unity
connections:
  unity:
    platform: databricks
    service: unity-catalog
    workspace_url: https://workspace.example.com
    read_only: true
    auth: {type: oauth_browser}
  marketplace:
    platform: databricks
    service: marketplace
    workspace_url: https://workspace.example.com
    read_only: true
    auth: {type: oauth_browser}
```

`open-data-products config connections add` can create these profiles.
`open-data-products connect unity` checks catalog listing; `connect marketplace`
checks consumer listing. These checks establish only that the respective read
succeeded, not permissions to write or access underlying data.

## Unity Catalog

```sh
open-data-products databricks unity-catalog catalogs list --connection unity --json
open-data-products databricks unity-catalog catalogs get --connection unity --name main --json
open-data-products databricks unity-catalog schemas list --connection unity --catalog main --json
open-data-products databricks unity-catalog schemas get --connection unity --name main.sales --json
open-data-products databricks unity-catalog tables list --connection unity --catalog main --schema sales --json
open-data-products databricks unity-catalog tables get --connection unity --name main.sales.orders --json
open-data-products databricks unity-catalog tables compare --connection unity \
  --name main.sales.orders --contract contract.yaml --model orders --json
```

Lists return one bounded page; supply `next_page_token` as `--page-token` to
continue, including after an empty page. Results are filtered by Databricks
permissions. Table reads return available column metadata, not rows or storage
locations. Contract comparison checks field names and declared metadata; it does
not execute the contract, inspect data, establish semantic equivalence or prove
business or production readiness.

## Marketplace

```sh
open-data-products databricks marketplace listings list --connection marketplace --scope consumer --json
open-data-products databricks marketplace listings list --connection marketplace --scope provider --json
open-data-products databricks marketplace listings get --connection marketplace --scope consumer --id LISTING_ID --json
```

The default scope is `consumer`. Provider listings and individual provider
listing reads require provider access; consumer access does not establish it.
Visibility of a listing does not establish data access. Databricks Free Edition
cannot become a Marketplace provider.

## Opt-in live tests

The normal test suite skips live Databricks tests. Run the read-only checks with:

```sh
ODPS_DATABRICKS_LIVE_CONFIG=connections.yaml \
ODPS_DATABRICKS_LIVE_READ_CONNECTION=unity \
python -m pytest -q tests/test_databricks_live.py
```

Set `ODPS_DATABRICKS_LIVE_PROVIDER_TEST=1` to also check provider listing access.
Live checks do not verify access to underlying data or any write operation.
