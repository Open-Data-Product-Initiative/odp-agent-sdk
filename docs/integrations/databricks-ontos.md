# Databricks Ontos integration

Ontos manages native data products using BITOL ODPS, which is distinct from
the OpenDataProducts.org ODPS used by this SDK. The adapter maps a limited
set of ODPS 4.1, 4.2 or 4.3 development fields into an Ontos product and preserves the complete
source document as an Ontos custom property. The preserved source enables a
semantic ODPS round trip; it is metadata, not an Ontos-native interpretation
of every ODPS field. YAML comments and formatting are not preserved.

All three versions can be retrieved with the same read workflow.
Ontos stores their snapshots separately as `odpSourceOdps41`, `odpSourceOdps42`
and `odpSourceOdps43`. On the tested Ontos product page, select **L** (Large View)
and scroll to **Custom Properties** to view the source JSON. This is the full
source metadata, not separate native Ontos fields.

Install the optional Databricks dependency:

```sh
pip install 'open-data-products[databricks]'
# Choose Databricks Ontos in the main setup menu:
open-data-products config setup
# Or add it directly:
open-data-products config connections add
# Choose Databricks Ontos and provide the workspace and Ontos app URLs.
open-data-products connect ontos
open-data-products databricks ontos products list
open-data-products databricks ontos products list --format native --json
open-data-products databricks ontos products search "customer" --limit 20
open-data-products databricks ontos products export --output catalog.yaml
```

The connection check opens a browser for Databricks OAuth login when needed.
The Databricks Python SDK handles authentication; the Databricks CLI is not
required. Do not put secrets in `connections.yaml`. Authentication caching and refresh behavior depend on
the installed Databricks SDK and the workspace's authentication policy.

Python callers can use `load_integration_config("connections.yaml").select("ontos")`
even when the file also contains OpenMetadata and Jira profiles. Jira profiles
use `load_jira_connection`; they are not validated or returned by the product
integration loader. Select the Ontos profile by name if Jira is the default.

`products search` returns an ODPC 1.0 catalog of Ontos product references, like
the OpenMetadata search command. It queries the shared Ontos index, filters to
products, and retrieves native product metadata. Ontos may limit candidates
before the SDK filters them, and indexing, visibility, or access can omit
products. `--offset` and `--limit` paginate the index candidates returned by
Ontos, not the complete platform catalog. A candidate that returns HTTP 404 is
omitted and its UUID is listed in `catalog.metadata.x-source.unavailableCandidateIds`;
other retrieval failures stop the search.

`products export` writes a new ODPC YAML or JSON catalog from the visible
Ontos product listing. Ontos may collapse multiple versions in that listing;
the result is not an atomic snapshot or a guarantee of all workspace products.
The ODPC reference points to the native Ontos API record, not an ODPS source
document. If the native product version is missing, the catalog uses a version
declared in a validated preserved ODPS source when available, otherwise an
explicitly marked `unknown` placeholder. A source product ID, native status, native API version, and ODPS
versions indicated by snapshot property names are labeled with provenance extensions.
The existence of a snapshot property does not establish that its content is
valid. `products list` returns the same ODPC catalog format as OpenMetadata by
default; use `--format native --json` for the full original Ontos records.
Without `--json`, native listing prints product names and IDs. This changes the
default CLI output for existing scripts. The Python adapter's `list_products()`
still returns native records, and `list_products_odpc()` returns the catalog.

## Read and compare products

```sh
open-data-products databricks ontos products get --id PRODUCT_UUID --format odps --output product.yaml
open-data-products databricks ontos products compare --id PRODUCT_UUID --source product.yaml
```

`--format odps` reconstructs and validates a preserved OpenDataProducts.org ODPS source. Products without a preserved source can be retrieved as an incomplete `odps-draft`, which must be reviewed and completed. Retrieval to a file also saves a baseline alongside it.

`products compare` is read-only and reports validated source metadata against
the current reconstructed ODPS snapshot, using JSON Pointer paths and
`preserved`, `changed`, `added`, and `removed` statuses. Added and removed
describe the proposed source relative to the current Ontos snapshot. Arrays are compared by
position. Added or removed structured sections are reported at the section
path as present; their full bodies are not reproduced. Separate `native_fields`
show the Ontos name, description purpose, and retained source ID. Source
visibility and lifecycle status are not native Ontos controls. When a snapshot
is missing, corrupt, or conflicts with source metadata, its fields are marked
unverified instead of being treated as absent. The report warns when a source
identity, ODPS version, or linked-contract change would block a normal update.
The ODPS field list is limited to 5,000 entries (prioritizing differences), and large
strings are represented by length and digest; summary counts cover all fields.
The report can contain metadata values and should be protected accordingly.
Comparison does not replace the retrieval baseline or the update review, and
does not verify business approval or actual controls.


## Professional write workflows

Ontos product creation, updates, versioning, deletion and contract import are provided by the separately installed [professional Databricks plugin](https://github.com/Maysano/professional-databricks). It uses the independent `professional-databricks` command and MCP server with the same named SDK connection and Databricks OAuth configuration; there is no separate connection file or setup wizard. A profile configured as `read_only: true` blocks remote writes even when the plugin is installed. The plugin's availability and licensing are separate from the platform connection and its permissions.

## ODPS 4.3 annotations

The SDK validates the original mapping against the [development schema used by
Open Semantics](https://github.com/Open-Data-Product-Initiative/open-semantics/blob/28feec8683fe7dee3c63264da6f5fe3bfae342fb/src/open_data_products_semantics/data/odps-4.3-development.json).
Ontos preserves the complete product, including named payload profiles, embedded
semantic artifacts and report references, in `odpSourceOdps43`. References retain
their original values. Use embedded mappings or durable URLs for artifacts that
consumers should read outside the producer's workspace.

Retrieve the product with `products get --format odps` and compare the reviewed
file with `products compare`. A semantic annotation in the preserved product
does not create a native Ontos glossary link. Source writes use the matching
Professional Databricks plugin and its reviewed update workflow.
