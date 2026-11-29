# Databricks Ontos integration

Ontos manages native data products using BITOL ODPS, which is distinct from
the OpenDataProducts.org ODPS used by this SDK. The adapter maps a limited
set of ODPS 4.1 or 4.2 fields into an Ontos product and preserves the complete
source document as an Ontos custom property. The preserved source enables a
semantic ODPS round trip; it is metadata, not an Ontos-native interpretation
of every ODPS field. YAML comments and formatting are not preserved.

Both versions use the same create, retrieve, edit, update and delete workflow.
Ontos stores their snapshots separately as `odpSourceOdps41` and
`odpSourceOdps42`. On the tested Ontos product page, select **L** (Large View)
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

```sh
open-data-products databricks ontos products create product.yaml
# Import and link the referenced draft ODCS 3.1.0 contract:
open-data-products databricks ontos products create product.yaml --with-contract
# Or recursively review products in a directory:
open-data-products databricks ontos products create ./products
open-data-products databricks ontos products get --id PRODUCT_UUID --format odps --output product-edit.yaml
# Edit product-edit.yaml and keep product-edit.yaml.baseline.json beside it.
open-data-products databricks ontos products compare --id PRODUCT_UUID --source product-edit.yaml
open-data-products databricks ontos products update --id PRODUCT_UUID --input product-edit.yaml
open-data-products databricks ontos products delete --id PRODUCT_UUID
```

The `--format odps` retrieval reconstructs the original OpenDataProducts.org ODPS 4.1 or 4.2 document from
the preserved source, reflecting the current native Ontos name and description.
The SDK validates the result before returning it. An older product without the
preserved source cannot be exported as a complete ODPS document; use the
explicit draft conversion workflow below. Products with a preserved source require a matching
retrieval baseline for ODPS updates. Retrieve a fresh file before editing.
If an Ontos source-property value conflicts with the preserved document, export
is blocked until that conflict is resolved.
For older products without a preserved source, an original ODPS 4.1 or 4.2 input may
be used to update and establish a source snapshot; its review warns when no
retrieval baseline is available.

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

To edit a retrieved Ontos record, save it with `get --id PRODUCT_UUID --output
product.json`, edit its `name` or structured `description`, then run `update
--id PRODUCT_UUID --native-input product.json`. Retrieval also writes
`product.json.baseline.json`; keep it next to the edited file. The SDK checks
the full current Ontos record against that baseline and rejects the update if
the record has changed, including changes to name or description. It rejects
edits to other fields. If the record has changed, retrieve a fresh copy and
reapply the intended changes. The baseline is an accidental-conflict check,
not a signed or server-enforced revision.

Create maps the English product ID, name and description to Ontos, creates a
draft, and retains the source ID in a custom property. Source visibility,
status, type and value proposition are preserved as labeled custom properties;
they are not applied as Ontos visibility, permissions, lifecycle or type.
The review distinguishes source properties preserved for Ontos from fields
that are not mapped to native Ontos fields. The full ODPS source, including
those fields, is stored in the source custom property. This may contain
sensitive metadata and is accessible to identities allowed to read the Ontos
product. The source snapshot is limited to 1 MiB; oversized sources are
rejected instead of being truncated.
Ontos assigns its own UUID. Get returns native Ontos JSON;
`--output` saves a new JSON file. Update takes an edited source ODPS 4.1 or 4.2 file,
requires the retained source ID to match, and updates name, description and
the labeled source properties while preserving unrelated retrieved fields.
The SDK re-reads and checks the reconstructed source after create and update;
if verification fails, inspect the indicated product before retrying.
Updates do not convert a preserved product between ODPS versions; use a new,
explicitly validated product when version migration is required.
Deletion removes the Ontos product and may be subject to Ontos
permissions and relationships.

### Convert a native Ontos product to a new ODPS version

```sh
open-data-products databricks ontos products get --id PRODUCT_UUID \
  --format odps-draft --odps-version 4.2 --output draft.yaml
# Complete the missing required ODPS fields.
# Keep draft.yaml.baseline.json beside draft.yaml.
open-data-products databricks ontos products version create --id PRODUCT_UUID \
  --input draft.yaml --bump minor
```

`odps-draft` maps only the native product ID, name, purpose, version, and draft
status where present. It does not infer visibility, ODPS type, or unmapped
business information; complete and validate the draft before submission. Use
`--odps-version 4.1` when appropriate. Choose `--bump major`, `minor`, or
`patch` for a source version in `MAJOR.MINOR.PATCH` format, or supply an
explicit `--version`. The reviewed ODPS `productVersion` is set to the selected
version. The command creates a draft in the original Ontos version family with
the ODPS snapshot in one product creation request, then checks its parent,
family, copied native fields, and source snapshot. It does not mutate the
original product. The review and source
baseline detect changes but are not atomic server-side revision controls.

On the tested deployment the separate Ontos version endpoint created a readable
version that returned HTTP 404 on update. The single-request path avoids that
endpoint; it does not repair Ontos itself. Previously created incomplete drafts
can be reviewed with `version create --resume-id VERSION_UUID`, but resuming
still requires Ontos to allow an update. Inspect a failed or uncertain version
before retrying.

Directory creation recursively reviews YAML and JSON files, skips invalid files
and duplicate source IDs, and shows a per-file result. It creates eligible
products sequentially and stops after a write or verification failure; earlier
creates are not rolled back. Inspect the report and Ontos before retrying an
uncertain write. A noninteractive directory review returns one batch digest;
use that digest with `--execute --reviewed-sha256` to execute the reviewed
batch. Changes to the file set or reviews require a new review.

`--with-contract` resolves the ODPS contract's `$ref`, `contractURL`, or inline
`spec`, validates basic ODCS 3.1.0 metadata, and imports the contract as a draft.
Relative references resolve from the product file's directory. For ODPS 4.2 it
uses the `default` contract profile; pass `--contract-profile NAME` to choose
another. A referenced local contract in a product directory is identified as a
contract source rather than created as a product. The option requires each
product in the directory to have a resolvable contract. Ontos controls full
ODCS import validation; the SDK does not claim bundled ODCS schema validation.

The import creates an Ontos output port named **ODCS contract association
(metadata only)** and verifies the linked contract ID. It does not provision a
delivery endpoint or apply the contract. Ontos may normalize imported fields;
the complete parsed source ODCS is preserved in the product's
`odpSourceOdcs31` custom property. Import and product creation are separate
writes: a partial failure may leave a contract or product behind, and the error
includes known IDs so you can inspect them before retrying. Contract references
on linked products cannot be changed by a normal product update; changing the
contract association requires a separate workflow.

Writes require a read-write connection. Human mode is the default: interactive
commands show a review and request confirmation. In a noninteractive terminal
or with `--json`, human mode returns a review without writing; repeat with
`--execute --reviewed-sha256 DIGEST` to execute that specific review.

Use `--mode agent` to execute without prompts and receive JSON, including for
directory creation and version creation. Selecting agent mode authorizes the
requested write. For example:

```sh
open-data-products databricks ontos products create ./products --mode agent
open-data-products databricks ontos products get --id PRODUCT_UUID --format odps --output product.yaml --mode agent
open-data-products databricks ontos products update --id PRODUCT_UUID --input product.yaml --mode agent
open-data-products databricks ontos products version create --id PRODUCT_UUID --input draft.yaml --bump minor --mode agent
open-data-products databricks ontos products delete --id PRODUCT_UUID --mode agent --confirm-permanent
```

Agent mode also works for read-only product commands and returns JSON. Delete
requires `--confirm-permanent` in noninteractive use. A supplied digest is checked
when `--execute` is used, including in agent mode. Inputs and targets are rechecked,
but server-side atomic conflict protection has not been established. Duplicate
checks are limited to products visible to the caller, and concurrent creates
may still race. Do not automatically retry an uncertain write; inspect Ontos.

The integration has been exercised against a particular Ontos deployment, not
all versions or permission configurations. Databricks app and Ontos permissions
are both required; the tested Ontos delete API requires product administration
access. Product creation does not establish business approval or production
readiness.
