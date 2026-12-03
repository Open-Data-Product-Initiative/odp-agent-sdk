# DataHub integration

DataHub connections use the OpenAPI endpoints exposed by the DataHub frontend or
GMS. Set `base_url` to that service's base URL (including any deployment-specific
proxy prefix), without `/openapi`.

```yaml
version: 1
default_connection: datahub
connections:
  datahub:
    platform: datahub
    base_url: https://datahub.example.org
    read_only: true
    auth:
      type: bearer_token
      token:
        source: env
        name: DATAHUB_TOKEN
```

Set `DATAHUB_TOKEN` outside the configuration file. The same Keychain and HTTP
settings used by OpenMetadata connections are supported. Use the named
connection with `open-data-products handover prepare --input brief.md --discovery
datahub --connections connections.yaml`, or use the Python adapter:

```python
from open_data_products import load_integration_config, open_integration

profile = load_integration_config("connections.yaml").select("datahub")
with open_integration(profile) as catalog:
    catalog.check_connection()
    evidence = catalog.discover_context(query="customer", limit=20)
    product = catalog.discover_context(product_id="urn:li:dataProduct:example")
```

Discovery reads one bounded page of datasets and data products and can retrieve
product properties, linked asset URNs, and integrity-checked SDK-preserved ODCS
source when present. For linked datasets it also reads a bounded page of direct
upstream and downstream lineage. It does not read sample rows. Results are
candidates for review and may be incomplete; errors
for individual operations are included in the evidence. Read operations use GET. Reviewed product creation, title and description updates, and permanent deletion use OpenAPI writes. Search uses the deployment's OpenAPI v3 query
semantics and requires an accessible v3 endpoint and suitable permissions.

Shared catalog commands use the selected DataHub connection for product reads and comparison:

```sh
open-data-products connect datahub
open-data-products connect status
open-data-products catalog list --json
open-data-products catalog search customer --json
open-data-products catalog get --id 'urn:li:dataProduct:example' --json
open-data-products catalog compare --id 'urn:li:dataProduct:example' --source product.yaml --json
```

Comparison requires an SDK-preserved ODPS source. DataHub-specific operations, including domain inspection and reviewed writes, are also available:

```sh
open-data-products datahub check --config connections.yaml --connection datahub
open-data-products datahub domains --config connections.yaml --json
open-data-products datahub products list --config connections.yaml --json
open-data-products datahub products search --query 'customer' --config connections.yaml --json
open-data-products datahub get --id 'urn:li:dataProduct:example' --config connections.yaml --json
open-data-products datahub discover --id 'urn:li:dataProduct:example' --config connections.yaml --json
```

Listing and search return one page by default. Add `--page` for the opaque
continuation cursor, and `--cursor CURSOR` for the next page. Product get
returns selected native aspects; dataset get also returns schema metadata.
`products list --odpc` follows all pages, bounded by a page limit, and fails if
pagination cannot be completed. `products search --odpc` returns one explicitly
incomplete page. Product references are native DataHub records, and their
unknown release version is marked as a placeholder.

`products export --id` restores an SDK-preserved ODPS 4.1 or 4.2 source,
validates its integrity, and reflects the current native title and description.
`products compare --id ... --input product.yaml` compares that restored source
with a local document and returns differing JSON pointer paths. Neither command
reconstructs ODPS for a product without an SDK-preserved source.

## Reviewed product writes

Set `read_only: false` in a dedicated DataHub profile. The commands first return
a review and its digest. Execution requires the same inputs and that digest:

```sh
open-data-products datahub products create --input product.yaml --domain urn:li:domain:banking --json
open-data-products datahub products create --input product.yaml --domain urn:li:domain:banking --execute --reviewed-sha256 REVIEW_SHA256 --json
open-data-products datahub products update --id urn:li:dataProduct:example --title 'New title' --json
open-data-products datahub products update --id urn:li:dataProduct:example --title 'New title' --execute --reviewed-sha256 REVIEW_SHA256 --json
open-data-products datahub products delete --id urn:li:dataProduct:example --json
open-data-products datahub products delete --id urn:li:dataProduct:example --execute --reviewed-sha256 REVIEW_SHA256 --confirm-permanent --json
```

Creation retains the ODPS source in DataHub custom properties and maps name and
description to native fields. The domain is assigned in a second request. If
that request fails or times out, the product can remain and must be inspected
before retrying. Update submits DataHub's aspect-level version precondition in
the request body; support must be established on the destination deployment.
Delete is permanent and is rechecked before the request, but the recheck and
delete are not atomic. DataHub controls relationship and child handling; this is
not equivalent to OpenMetadata's recursive delete. Uncertain writes are never
retried automatically. Successful responses and read-back do not establish
business approval or native ODCS contract enforcement.

A product domain can be replaced with `products assign --domain DOMAIN_URN`;
that removes prior domain-association metadata and does not revalidate linked
assets. Owners and tags can be added with `datahub products assign --id URN --owner
urn:li:corpuser:USER --tag urn:li:tag:TAG`. Repeat `--owner` or `--tag` for
multiple assignments. Existing assignments are retained. The SDK verifies the
references, reviews the affected aspect versions, and writes each aspect
separately. A later failure can leave an earlier assignment in place.

Domains can be reviewed and created with `datahub domain-create --name NAME
--domain-id ID --description TEXT`, optionally with `--parent` and the same
review-digest execution flags. DataHub does not have OpenMetadata's domain-type
mapping.

## ODCS import

Install DataHub's ODCS ingestion plugin and the SDK's contract validator in a
compatible Python environment:

```sh
pip install 'acryl-datahub[odcs]' 'open-data-products[contracts]'
open-data-products datahub products contract-import --id urn:li:dataProduct:example --input contract.yaml --json
open-data-products datahub products contract-import --id urn:li:dataProduct:example --input contract.yaml --execute --reviewed-sha256 REVIEW_SHA256 --json
open-data-products datahub products contract-get --id urn:li:dataProduct:example --json
```

The SDK validates ODCS 3.1 with datacontract-cli and requires safe unique IDs and
schema names. DataHub's ODCS source creates logical datasets and assertions;
the SDK verifies their metadata and associates those datasets with the reviewed
product. They are linked as assets, not automatically marked as output ports.
The complete YAML and its digest are stored in product custom properties.
`contract-get` reads that SDK-preserved source, not a DataHub-native ODCS export.
DataHub's ODCS mapping and feature availability vary by version; the import
cannot guarantee native contract enforcement or representation of every field.

The CLI runs with a temporary recipe, an environment-only token, synchronous
writes, no configured HTTP retries, and strict source validation. Planned
logical datasets must not already exist. That check is not atomic with ingestion.
If ingestion, dataset verification, or product linking fails, inspect the
platform before retrying: datasets, assertions, and links can be partially
created. The temporary source-file path may be recorded in DataHub. The SDK
never automatically rolls back these writes.

The integration's DataHub APIs and ingestion workflow have offline tests but
have not been verified against a live deployment. DataHub's API version,
permissions, CLI plugin availability, and concurrency behavior must be checked
against the target instance.

## Opt-in live test suite

The tests in `tests/test_datahub_live.py` are skipped unless explicitly
configured. They do not install dependencies or deploy a DataHub service.
Point them only at a disposable environment and profile. The connection uses
the credential reference in that profile; do not put tokens into the command
or commit them to the repository.

```sh
# Read-only connectivity, domain and product browsing:
ODPS_DATAHUB_LIVE_CONFIG=/path/to/connections.yaml \
ODPS_DATAHUB_LIVE_CONNECTION=datahub \
python -m pytest -q tests/test_datahub_live.py
```

To enable product write tests, additionally set `ODPS_DATAHUB_LIVE_WRITE=1`,
`ODPS_DATAHUB_LIVE_DELETE=1`, and `ODPS_DATAHUB_LIVE_DOMAIN` to an existing
**disposable** DataHub domain URN. A write-enabled profile is required. Tests
create randomly named products, exercise ODPS 4.1/4.2, inspect stored custom
properties, test a stale aspect-version write, and delete the products in
teardown only after confirming their preserved source identifies the fixture.
They read back deletion; a 404 means not found or not visible to that identity,
not independently proven absence. A failed or uncertain create is never
retried or automatically deleted: inspect the printed test URN.

Optional variables enable additional coverage:

- `ODPS_DATAHUB_LIVE_PRODUCT` and `ODPS_DATAHUB_LIVE_DATASET`: inspect known
  products and direct dataset lineage. Add `ODPS_DATAHUB_LIVE_STRUCTURED_PROPERTY`
  to read an existing Structured Property; this does not create or publish one.
- `ODPS_DATAHUB_LIVE_CATALOG=1`: enumerate an ODPC product catalog with a
  bounded page count.
- `ODPS_DATAHUB_LIVE_DENIED_CONNECTION`: a deliberately unauthorized DataHub
  profile in the same config, used only to verify a 401 or 403 read response.
- `ODPS_DATAHUB_LIVE_OWNER` and `ODPS_DATAHUB_LIVE_TAG`: existing DataHub URNs
  for additive assignment to a disposable product.
- `ODPS_DATAHUB_LIVE_SECOND_DOMAIN`: an existing disposable domain URN for
  domain-replacement testing.
- `ODPS_DATAHUB_LIVE_DOMAIN_CREATE=1`: create a uniquely named **persistent**
  domain. The SDK does not implement domain deletion; its URN is printed for
  manual cleanup.
- `ODPS_DATAHUB_LIVE_ODCS=1`: permit ODCS ingestion when its CLI and validator
  are already available. Logical datasets and assertions can remain after the
  disposable product is deleted; their URNs are printed for manual inspection
  and cleanup. No dependency is installed by the tests.

Run with `-s` if the printed URNs are needed immediately. Write and delete
requests can have uncertain or partial outcomes, so inspect the recorded URNs
before retrying or performing cleanup. A live pass establishes behavior only for
that deployment and identity.
