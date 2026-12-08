# MCP catalog and portfolio workflows

Start the SDK MCP server with `open-data-products serve`. The client uses the
existing `connections.yaml` profiles for OpenMetadata and Databricks Ontos.
Use `config` and `connection` to select a profile; `env_file` is optional and
otherwise defaults to `.env` when present. The server loads the file for the
request without returning credential values. Ontos browser OAuth still requires
Databricks authentication to be configured before connecting. Ontos write
reviews and execution require the separately installed professional-databricks
package; it uses the same SDK connection profile and read-only guard.

## Product catalog tools

- `catalog_list` and `catalog_search` return product reference summaries and
  source provenance. Search provenance may describe pagination, index lag and
  permissions, so a search result is not necessarily a complete catalog.
- `catalog_get` returns native product metadata without the preserved document
  body. `catalog_compare` compares a local ODPS file and returns field paths,
  statuses and evidence without the full source or platform field values.
- `catalog_export` writes a new ODPS product or ODPC catalog to a local file and
  requires `approved: true`. Use `format: "odps-draft"` for an Ontos-native
  product that has no ODPS source; choose `odps_version: "4.1"` or `"4.2"`.
  The draft is incomplete and must be reviewed and completed. Ontos ODPS
  exports also write the retrieval baseline needed for a subsequent edit.
- `catalog_review` reviews `create`, `update` or `delete` and returns a digest.
  `catalog_apply` creates or updates only with `approved: true` and the digest
  from the matching review. For Ontos, `with_contract: true` imports and links
  a referenced draft ODCS 3.1 contract when creating a product. The product and
  contract are separate platform writes, so inspect both if execution reports
  a partial or uncertain result. Ontos preserves ODPS 4.1 and 4.2 sources;
  the OpenMetadata create adapter accepts ODPS 4.1.
- `catalog_review_batch` and `catalog_apply_batch` perform the same review and
  approved creation for a directory. The batch stops after an unverified or
  uncertain write; inspect the destination before retrying.
- `catalog_get_contracts` returns linked contract identifiers or metadata.
  For OpenMetadata, `catalog_review_contract` and `catalog_import_contract`
  review and import an ODCS source for an existing product; the import requires
  its review digest and approval. `catalog_export_contract` saves a preserved
  OpenMetadata contract source to a new local file after approval. For Ontos,
  import and linking are available when creating a product with `with_contract`.
- `catalog_delete` is destructive. It requires a matching delete review,
  `approved: true` and `confirm_permanent: true`. Ontos reports that the delete
  request succeeded; it does not claim deletion was verified by read-back.
- `catalog_review_version` and `catalog_create_version` support Ontos native
  product conversion with an ODPS draft and retrieval baseline. Choose an
  explicit `version` or a `bump` of `major`, `minor` or `patch`. Creation or
  resumption requires the review digest and `approved: true`.

For example, a client can call `catalog_review` with
`{"action":"create", "input":"products/orders.yaml"}` against an Ontos
connection, inspect the response, then call `catalog_apply` with those arguments
plus `reviewed_sha256` from the review and `approved: true`. OpenMetadata
creation also requires `domain`. Local paths in requests are resolved on the
MCP server host. Responses use file names or opaque IDs instead of absolute
paths. Export will not overwrite existing files.

## Portfolio and business drafts

`explain_portfolio` returns workspace counts and validation without document
bodies. `build_portfolio`, `refresh_portfolio`, `sync_portfolio`,
`render_portfolio` and `localize_portfolio` change the workspace and require
`approved: true`. Build, refresh and localize can send source content to the
configured model provider and may incur usage costs. Refresh retries pending
sources on an explicit invocation. The result reports `source_generation_complete`
and path-free `pending_sources` separately from structural `valid`.

`preview_business_handover` and `create_business_odps_draft` accept an optional
`odps_version` of `4.1` or `4.2` (default `4.1`). The reviewed digest binds the
version, source and provider settings. Draft creation fails if the returned
ODPS version does not match the version reviewed.

To verify the Ontos MCP linked-contract workflow on a disposable, writable
workspace, run the opt-in live test below from the professional-databricks repository, with the matching SDK installed and `ODPS_ONTOS_CONFIG` pointing to the shared connection file. It creates an ODPS 4.1 and an ODPS
4.2 product with a referenced ODCS contract, verifies the link and preserved
source after an edit, then requests deletion of the test products and contracts.
If an import or creation has an uncertain outcome, inspect the identifiers in
the error before retrying.

```sh
ODPS_ONTOS_LIVE_CONTRACT_TEST=1 \
ODPS_ONTOS_CONFIG=connections.yaml ODPS_ONTOS_CONNECTION=ontos \
  python -m pytest -q tests/test_mcp_ontos_live.py
```
