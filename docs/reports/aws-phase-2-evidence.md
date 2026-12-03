# AWS-to-ODPS draft and comparison evidence

Date: 2026-12-03. The implementation is being developed on the AWS read branch based on commit `67127cfe943a28faddc6b4813f8806229ceed506`. It is not a released capability.

## Mapping and boundaries

The mapper creates a partial ODPS 4.2 document from the inventory product name and description, using a language explicitly selected by the caller. It does not infer a portable product ID, owner, visibility, lifecycle status or product type. Validation findings and the missing required detail fields accompany the draft. Provenance reports the requested and returned IDs, domain, region, owning project, revision and up to 100 linked asset references; an absent, malformed or truncated asset-reference list is not marked complete. The account ID is not resolved by this product read. Forms, glossary terms, AWS state and all other unmapped source fields are named without returning their values. Asset details and Glue schemas are not fetched automatically.

Comparison validates an ODPS 4.2 source and reports matches or differences for only the selected-language name and description. It lists other ODPS leaf paths as unverified and other AWS fields as unmapped; comparison does not establish lossless preservation, policy enforcement or business approval. Invalid sources are reported with a nonzero CLI result. Source inputs are bounded and duplicate YAML keys and aliases are rejected. The mapping does not perform AWS mutations.

The shared `catalog draft` and `catalog compare` CLI commands use the configured connection. MCP `catalog_compare` returns a summary without compared values or validation messages. Existing `catalog_export` can write a new local draft and evidence sidecar after local-file approval; it is state-changing and unavailable in read-only MCP mode. No AWS product write is added to OSS, and existing shared MCP apply tools reject an AWS connection.

## Verification

Offline fixtures cover explicit language, absent business fields, source and AWS provenance, multiple and truncated assets, invalid and oversized sources, source conflicts, comparison statuses, local overwrite and read-only protection, sanitized errors and attempts to route AWS through an MCP write tool. AWS session fakes assert that mapping and comparison call only `get_data_product`.

A live draft-and-comparison test passed against the three designated `us-east-1` domain configurations: IAM-based V2, Identity Center-connected V2 and standalone DataZone V1. Each used the existing IAM Identity Center permission-set role session and synthetic products in the same account. The test exercised Python, shared CLI, MCP dispatcher and modern read-only MCP stdio. It verified a partial draft, provenance, a name match, invalid-draft validation reporting, and MCP value redaction. Live tests were run from the uncommitted working tree, not a published wheel; other roles, regions, languages and product shapes are not established. No AWS resources were created or modified by these tests.

The first independently installed wheel test exposed an undeclared `pycountry` dependency that happened to be present in the development environment. The mapping now uses the SDK's bundled ISO language codes. A rebuilt development wheel passed `twine check` and the standalone live draft-and-comparison test in an isolated environment without `pycountry`; it is a local test artifact, not a release. CI now also exercises the AWS mapping import from an installed wheel.

The full offline suite passed with AWS live checks disabled in that separate run. The command was `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-map-final.coverage python -m pytest -q --cov=open_data_products --cov-branch --cov-report=json:/tmp/odps-aws-map-final.json` with Python 3.14.3. The AWS CI group including `_aws_mapping.py` covered 472/509 lines (92.731%) and 192/212 branches (90.566%); the mapping module itself covered 118/119 lines and 53/54 branches. The common catalog group covered 219/237 lines (92.405%) and 126/142 branches (88.732%). Shared MCP code is not isolated in the AWS-specific group. The local coverage report is temporary; remote CI remains a separate check.

This evidence does not cover reviewed AWS writes, business-document-to-AWS, multi-document evidence or batch creation; each retains its own design and release gate.
