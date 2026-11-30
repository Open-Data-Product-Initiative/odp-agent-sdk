# MCP catalog and portfolio workflows

Start the SDK MCP server with `open-data-products serve`. The client uses the
existing `connections.yaml` profiles for OpenMetadata and Databricks Ontos.
Use `config` and `connection` to select a profile; `env_file` is optional and
otherwise defaults to `.env` when present. The server loads the file for the
request without returning credential values. Ontos browser OAuth still requires
Databricks authentication to be configured before connecting.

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
- `catalog_review`, `catalog_apply`, `catalog_review_batch`, `catalog_apply_batch`,
  and `catalog_delete` support reviewed OpenMetadata writes. Ontos is read-only.
- `catalog_get_contracts` returns linked contract identifiers or metadata.
  The contract review, import, and export tools support OpenMetadata.

Local paths in requests are resolved on the MCP server host. Responses use file
names or opaque IDs instead of absolute paths. Export does not overwrite files.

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
