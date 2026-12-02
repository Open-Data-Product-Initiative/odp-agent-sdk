# AWS integration: phase 0 assessment

Date: 2026-12-02. Repository commit: `0743beb9d5ef17c553a3c512c9d0790437ad4b54`.

Status: assessment based on repository inspection, documented AWS APIs and locally inspected botocore models. No designated AWS domain, project, product, region or principal was supplied. No live AWS call was made; every domain configuration and permission set below remains unverified. No AWS implementation or commercial extension was added.

## Repository and architecture

- `pyproject.toml` requires Python >=3.8.1 and declares extras for Databricks and Jira, but no AWS extra. CI exercises 3.8–3.14; the coverage job runs on 3.14 (`.github/workflows/ci.yml`). Existing Databricks and Jira packages are separate distributions in `packages/`.
- `open_data_products/integrations/adapter.py` defines `PlatformAdapter` and a hard-coded `open_integration` registry. `config.py` models existing profiles; these are not established as suitable for AWS credential-chain semantics. `integrations/datahub.py` and `openmetadata.py` show existing adapter, paging and comparison patterns. `cli.py` explicitly registers DataHub and conditionally registers Databricks. `mcp/tools.py` builds a static registry extended by catalog, handover and portfolio definitions; `mcp/server.py` dispatches it and can filter non-safe tools in read-only mode. No general third-party registration contract was established in this assessment.
- The installed MCP registry contains 79 tools: 58 marked safe, 20 state-changing and one destructive. State-changing local examples include artifact creation and portfolio operations; `catalog_apply`, `catalog_apply_batch`, `catalog_import_contract`, `create_jira_issue` and `deliver_jira_handover` can write to remote systems; `catalog_delete` is destructive. Some generation and localization operations may also call a configured model. These counts and examples reflect declarations and selected handlers, not a full behavioral audit of every safe handler.
- `mcp/_catalog.py` checks an `approved` boolean and reviewed digest for existing OpenMetadata actions. This is an existing reviewed-action pattern, not independently verifiable proof of human approval. Do not reuse it as the AWS commercial authorization design. Ontos OSS writes are blocked in `tests/test_ontos.py::test_ontos_write_commands_are_not_registered` and `tests/test_ontos_transport.py::test_ontos_writes_are_blocked_even_when_profile_is_writable`.
- CLI activity logging writes `.open-data-products/activity.log` by default; `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0` disables it (`_activity.py`). AWS commands should inherit this. Provider-specific caches are separate; AWS documents an IAM Identity Center token cache at `~/.aws/sso/cache` ([AWS documentation](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso-tutorial.html)). Check the actual selected credential path before asserting filesystem behavior.
- `generation/prompts.py::source_document_paths` already selects supported files in sorted, nonrecursive directory order, and `load_source_documents` combines them into prompt context. This does not prove the requested per-claim traceability, conflict handling, safe path policy or separate-product batch workflow. `tests/test_business_document_integration.py` and `tests/test_openmetadata_banking_poc.py` contain relevant patterns, not AWS evidence.

## Coverage baseline

The local baseline on Python 3.14.3 / pytest 9.0.3 / coverage 7.14.0 passed (exit 0). The coverage JSON reports **20,775 / 23,947 lines = 86.75408193093081%**, **7,279 / 9,688 branches = 75.13418662262593%**, and a coverage.py combined line-and-branch metric of **83.40716515534413%**. The greater-than-80% target is a new gate, not currently an enforced CI threshold. Branch percentage is reported separately; the roadmap explicitly imposes a line gate on new AWS code, not an 80% branch gate. An optional 80% branch target would require at least 472 additional covered branch outcomes at the current denominator, before accounting for code changes. Estimate and prioritize any remediation separately; no effort estimate for that remediation is established here.

Command (activity logging disabled to keep this assessment from creating a workspace log):

```sh
OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-phase0-coverage python3 -m pytest -q --cov=open_data_products --cov-branch --cov-report=term --cov-report=json:/tmp/odps-aws-phase0-coverage.json
```

Configuration: `pyproject.toml` scopes coverage to `open_data_products`, enables branch coverage, omits test files, and excludes the listed standard `pragma`, assertion, not-implemented, main and type-checking lines (41 excluded lines in this run). CI invokes `pytest -q --cov=open_data_products --cov-branch --cov-report=term --cov-report=xml:coverage.xml` and uploads XML, with no `--cov-fail-under` in that command. Results do not separately measure Databricks or Jira distributions. The JSON and detailed terminal report remain at `/tmp/odps-aws-phase0-coverage.json` and `/tmp/odps-aws-phase0-pytest.log` respectively. Live integration tests and modern MCP tests requiring SDK 2 were skipped by their environment conditions; see the detailed log for exact reasons. Coverage is not proof of live behavior or safety of unexercised paths.

## Python and boto3 compatibility

Installed locally under Python 3.14: boto3 1.43.67 and botocore 1.43.67. Their local DataZone model includes the operations in the matrix below. Offline wheel inspection of boto3 1.35.99 and botocore 1.35.99 found `Requires-Python: >=3.8`; that botocore model contains Search, SearchListings, GetDataProduct, ListDataProductRevisions, CreateDataProduct, CreateDataProductRevision and DeleteDataProduct. See [boto3 1.35.99](https://pypi.org/project/boto3/1.35.99/). This is a candidate tested model floor, not proof of the earliest version, runtime compatibility, paginator behavior, full schema parity or support for every newer API feature. The wheel was inspected, not executed on Python 3.8.

Proposal: optional `aws` extra with `boto3>=1.35.99` as an initial candidate, conditional on testing resolution and the required model members for Python 3.8–3.14. Allow pip to select versions compatible with each interpreter; do not silently assume older models support newer features. Add a clear missing-extra/unsupported-model error, injected session/client and minimum/latest compatible model tests. Decide whether the security and maintenance implications of the older Python-compatible dependency are acceptable.

## AWS API and permissions matrix

Documented IAM action names are candidates, not a minimal working policy. AWS permissions, domain authorization, project membership, identity type, account and region must be verified in a designated sandbox. No permission was observed in a live environment. See [DataZone authorization](https://docs.aws.amazon.com/service-authorization/latest/reference/list_datazone.html).

| Operation | API / documented input | Candidate IAM action | Evidence and open issue |
| --- | --- | --- | --- |
| Inventory discovery | `Search`: domain, `searchScope=DATA_PRODUCT`, optional owning project and `nextToken` | `datazone:Search` | [Search](https://docs.aws.amazon.com/datazone/latest/APIReference/API_Search.html). Search visibility, blank-query enumeration and consistency need tests; pagination alone does not guarantee a complete snapshot. |
| Published discovery | `SearchListings`: domain, optional query/filter and `nextToken` | `datazone:SearchListings` | [SearchListings](https://docs.aws.amazon.com/datazone/latest/APIReference/API_SearchListings.html). Listing and inventory identifiers/states must remain distinct; filtering and blank query semantics unverified. |
| Product and revisions | `GetDataProduct`: domain, product ID, optional revision; `ListDataProductRevisions`: domain, ID, `nextToken` | `datazone:GetDataProduct`, `datazone:ListDataProductRevisions` | [GetDataProduct](https://docs.aws.amazon.com/datazone/latest/APIReference/API_GetDataProduct.html), [ListDataProductRevisions](https://docs.aws.amazon.com/datazone/latest/APIReference/API_ListDataProductRevisions.html). Access and revision behavior unverified. |
| Asset / listing | `GetAsset`, `GetListing`: domain and identifier, optional revision | `datazone:GetAsset`, `datazone:GetListing` | [GetAsset](https://docs.aws.amazon.com/datazone/latest/APIReference/API_GetAsset.html), [GetListing](https://docs.aws.amazon.com/datazone/latest/APIReference/API_GetListing.html). Asset types, authorization and link resolution unverified. |
| Identity / Glue | STS `GetCallerIdentity`; explicitly requested Glue metadata retrieval | STS identity and appropriate `glue:GetTable`/catalog permissions | Target account versus caller account, cross-account access, Glue identifiers and Lake Formation effects need live verification. Do not read data rows. |
| Create | `CreateDataProduct`: domain, name, owning project; optional items/forms/terms and `clientToken` | `datazone:CreateDataProduct` | [CreateDataProduct](https://docs.aws.amazon.com/datazone/latest/APIReference/API_CreateDataProduct.html). Token provides idempotency, not concurrency protection. Name uniqueness and ambiguous outcomes require live evaluation. |
| Revise | `CreateDataProductRevision`: domain, product ID, name; optional items/forms/terms and `clientToken` | `datazone:CreateDataProductRevision` | [CreateDataProductRevision](https://docs.aws.amazon.com/datazone/latest/APIReference/API_CreateDataProductRevision.html). Published request/model has no expected-revision field; a preflight read cannot close the race. Investigate other documented controls and accept residual risk per operation before release. |
| Delete | `DeleteDataProduct`: domain and product ID | `datazone:DeleteDataProduct` | [DeleteDataProduct](https://docs.aws.amazon.com/datazone/latest/APIReference/API_DeleteDataProduct.html). No token or expected revision in published request. Published-state restrictions, side effects and race need verification and product risk decision. |

All write semantics above are feasibility findings only. Separate verifiable approval design and licensing are prerequisites; no write is authorized by this assessment.

## Initial ODPS mapping candidates

These are schema-level hypotheses, not a complete or validated conversion. ODPS 4.2 uses language-keyed `product.details` (`open_data_products/odps/data/schema/odps-v4.2.json`). Preserve provenance in a separate report unless a suitable schema mechanism is proven.

| AWS product evidence | Proposed destination | Classification / unresolved decision |
| --- | --- | --- |
| `name`, `description` | language-keyed `product.details.<language>.name` and `.description` | Direct text after explicitly choosing a language; AWS does not establish it. Preserve the original and report the choice. |
| `id`, `domainId`, region, account, `owningProjectId` | source provenance | Preserve only; do not equate AWS ID or project with a portable ODPS product ID or business owner without a policy and evidence. |
| `revision` | source provenance | Preserve only; do not equate an AWS revision with ODPS `productVersion`. |
| `status` | source provenance | Preserve only; AWS creation status is not ODPS lifecycle status. |
| `items` identifier, type, revision | asset reference report | Preserve only until asset-to-ODPS component mapping and permissions are verified; multiple assets need separate traceability. |
| `glossaryTerms`, `formsOutput` | source evidence | Preserve or map only after form definitions and meaning are verified; no assumed equivalence or enforcement. |
| Glue table schema | optional technical evidence | Derived only for documented supported schema/contract mappings, with explicit source and authorization; no assumption of a complete business contract. |
| Business purpose, owner, visibility, ODPS lifecycle, policy, access, pricing | ODPS fields | Missing or unresolved without evidence or explicit input; never invent. AWS published state alone does not establish ODPS visibility or approval. |

Validation should use `agent.py::validate_document` and bundled version-specific schemas. Schema validation alone does not prove factual correctness, completeness for business use, or approval.

## Domain and account support matrix

| Configuration | Documentation | SDK live status | Required evidence |
| --- | --- | --- | --- |
| SageMaker Unified Studio IAM-based domain | AWS [documents data products](https://docs.aws.amazon.com/sagemaker-unified-studio/latest/userguide/catalog-iam-data-products.html) | Untested | Region, domain/project setup, principal, account, read call and permissions. |
| SageMaker Unified Studio Identity Center domain | AWS documents catalog workflows | Untested | Same, including actual Identity Center credential and project authorization path. |
| Standalone DataZone | [DataZone APIs](https://docs.aws.amazon.com/datazone/latest/APIReference/API_GetDataProduct.html) documented | Untested | Same; establish how it relates to Unified Studio APIs in the chosen configuration. |

No region, identity, cross-account configuration or least-privilege policy is supported until its relevant live gate passes. A 403 or 404 must not be interpreted as proof a product does not exist.

## Phase 1 proposal and test traceability

1. **Contract and dependency:** introduce an optional AWS extra and an AWS-specific read service, tentatively `open_data_products/integrations/aws.py`; do not force the HTTP-oriented `ConnectionProfile` onto boto3 without resolving its assumptions. Inject a client/session; preserve account/region/domain context and explicit scope. Acceptance: no boto3 required for base import; deterministic unsupported-model and missing-dependency errors; tests for both installed and missing extra.
2. **Read adapter:** implement explicit DataZone inventory search, listing search and product retrieval; add revisions and linked-asset reads only when their shape and permission handling are tested. Use bounded pagination, repeated-token protection, and a completeness/truncation indicator; report AWS throttling, denied access, expired credentials and partial asset access separately. Acceptance: no mutating calls in any read path, no credentials or full metadata in logs, and distinct inventory/listing response types. `tests/test_datahub.py::test_datahub_product_pages_and_complete_catalog` and `::test_datahub_catalog_fails_on_repeated_cursor` provide patterns for new `tests/test_aws.py` offline integration tests.
3. **CLI and MCP:** add explicit read commands in `cli.py` and an AWS CLI module following `_datahub_cli.py` conventions. Decide MCP read-tool scope after checking summary/response limits and agent-surface conformance. Update `tests/test_agentic_patterns.py` first when changing MCP, as required. Test default activity log and disable option using `tmp_path`. No commercial registration or writes in this phase.
4. **Evidence and release:** run isolated stubber fixtures for empty and multiple pages, incomplete permissions, malformed responses, throttling, unsupported shapes and missing credentials; test JSON and stable exit codes. `tests/test_ontos_transport.py::test_ontos_network_failure_does_not_retry_or_expose_secrets`, `tests/test_datahub.py::test_product_read_and_error_reporting`, and `tests/test_mcp_catalog.py` are patterns, not AWS verification. Run the mandatory read-only live smoke test against a designated domain and product. Capture SDK/boto3 version, commit, redacted account, region, domain type, principal type and observed operations, without customer content.
5. **Phase 2 planning only:** add deterministic, separately tested mapping and comparison modules and provenance reports after documented/live fixtures establish fields and ODPS language policy. Use `tests/test_ontos.py::test_ontos_compare_reports_full_source_and_native_changes` and `tests/test_business_document_integration.py::test_ambiguous_descriptions_are_not_selected` as design patterns. Mapping tests cannot establish live platform support. Commercial approval, CRUD, document-to-AWS and both folder modes retain independent release gates.

Test layers: unit tests for model/error/field handling; offline integration tests with botocore Stubber or injected clients for pagination and CLI/MCP behavior; live AWS read tests for real permissions and semantics. Future commercial failure/approval tests and lifecycle live tests are separately required. Do not enable writes through installing an extension; Python, CLI and MCP registration must enforce licensing, authorization and independently verifiable exact-plan approval.

**Order-of-magnitude estimate:** after environment access and dependency compatibility are confirmed, approximately 1–3 engineer-weeks for a narrow read-only phase 1 including offline tests and one live smoke test. This is a planning range, not a commitment; domain setup, cross-account IAM, discovered API behavior, support matrix breadth, and remediation of existing SDK coverage are excluded. Phase 2 and commercial workflows require separate estimates after mapping and approval/concurrency decisions.
