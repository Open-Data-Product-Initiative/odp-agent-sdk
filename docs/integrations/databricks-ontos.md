# Databricks Ontos integration

The open-source SDK provides read-only access to native Ontos data products.
Ontos uses BITOL ODPS, distinct from the OpenDataProducts.org ODPS used by this
SDK. Where an Ontos product contains a preserved OpenDataProducts.org ODPS 4.1
or 4.2 source document, the SDK can retrieve and validate that document. Source
preservation does not mean that Ontos natively interprets every ODPS field.

Install the optional Databricks integration and add a connection:

```sh
pip install 'open-data-products[databricks]'
open-data-products config connections add
open-data-products connect ontos
```

Choose Databricks Ontos and provide the workspace and Ontos app URLs. The SDK
uses Databricks browser OAuth; do not put credentials in `connections.yaml`.
The connection check lists visible products and does not establish write access.

```sh
open-data-products databricks ontos products list --connection ontos --json
open-data-products databricks ontos products list --connection ontos --format native --json
open-data-products databricks ontos products search 'customer' --connection ontos --json
open-data-products databricks ontos products get --connection ontos --id PRODUCT_UUID --json
open-data-products databricks ontos products compare --connection ontos --id PRODUCT_UUID --source product.yaml --json
open-data-products databricks ontos products export --connection ontos --output catalog.yaml --json
```

Listing and search return ODPC product references by default. Search results can
be incomplete because of index lag, candidate limits or permissions. Export saves
visible product references, not an atomic snapshot or proof that all products are
visible. `get --format odps` retrieves a validated preserved ODPS source when one
is available; `get --format odps-draft` creates an incomplete local draft from
native metadata, which must be reviewed and completed. A saved product has a
local retrieval baseline; neither file changes Ontos. Comparison reports source
and platform metadata differences, not business approval or actual access controls.

Ontos create, update, delete, contract import, and version creation are not part
of the open-source SDK. Reviewed Databricks write workflows are planned for a
future commercial extension, which is not yet available. Previously published
source code remains available under its Apache 2.0 license.
