# AWS read-only implementation: verification evidence

Date: 2026-12-02. Base commit: `0743beb9d5ef17c553a3c512c9d0790437ad4b54`; implementation was uncommitted in the working tree. This is an offline test snapshot taken before the subsequent common catalog façade changes, not a release approval or a claim of live AWS support.

## Coverage and tests

On Python 3.14.3, the full suite passed: 1,955 passed and 44 skipped, including the opt-in AWS smoke test. The exact command was:

```sh
OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-final-coverage \
  python3 -m pytest -q --cov=open_data_products --cov-branch \
  --cov-report=term --cov-report=json:/tmp/odps-aws-final-coverage.json
```

The SDK's measured line coverage was 86.78616946922666%, branch coverage 75.22366815778771%, and coverage.py combined coverage 83.46%. See `aws-phase-0-assessment.md` for the baseline and scope. For the new AWS service, CLI and MCP modules combined, line coverage was **263/295 = 89.15254237288136%**, and branch coverage **91/114 = 79.82456140350878%**. The CI gate checks that those modules' line coverage is strictly greater than 80%; it uses unrounded counts. It does not impose a branch percentage threshold. Coverage does not establish correctness, live support or authorization safety.

The detailed offline log and machine-readable coverage report are `/tmp/odps-aws-final-pytest.log` and `/tmp/odps-aws-final-coverage.json`; `/tmp` is temporary and not release evidence retention. The test log records exact skip reasons. Live AWS, DataHub, Ontos and other opt-in integration scenarios were not exercised; modern MCP transport tests were skipped because MCP SDK 2 was not available locally. The AWS fixture tests exercise the shared MCP dispatcher and read-only filtering, not the optional modern transport. Package import and CLI manifest JSON checks passed; no `docs/superpowers/` files were added. Black and flake8 checks passed for the new AWS modules and tests.

The `boto3>=1.35.99` dependency resolved to Python-compatible wheels for Python 3.8 and 3.14, and CI has been configured to install the AWS extra across the existing Python matrix. This was a resolution check, not execution across those interpreters or evidence that the modified remote CI has passed. The local botocore Stubber test exercises inventory search and product request/response shapes on the installed SDK; other AWS operations are exercised with injected offline fakes.

## Unverified gates and limitations

- At the time of the offline snapshot above, no designated AWS sandbox or product was supplied and the live smoke test was skipped. The later live attempt below did not pass the release gate.
- Search completeness is bounded and limited to the caller's visible and matching results; paging is not a consistent snapshot. Product inventory and published listings are distinct. Blank-query enumeration, domain permissions, account configurations, service quotas and API behavior remain live-unverified.
- AWS-to-ODPS drafts and comparison, document-to-AWS workflows, reviewed AWS writes and commercial licensing are not implemented. They have separate gates. No policy, access grant or business approval follows from reading metadata.
- AWS model versions selected by pip on older Python versions may lack newer capabilities. Minimum model and compatible wheel resolution have been checked; runtime and feature differences across versions require CI and live verification.
- Read-only metadata operations use the AWS credential chain; the SDK activity log and provider-specific caches can write locally. See `docs/integrations/aws.md` for setup, commands and the opt-in live smoke-test instructions.

## Live attempt: IAM-based domain

On 2026-12-02, a designated IAM-based domain in `us-east-1` was accessed with an IAM Identity Center role. The SDK device authorization and connection check succeeded, and AWS reported the domain as `AVAILABLE`. A metadata-only unpublished product was created in the default admin project. The opt-in `tests/test_aws_live.py` product retrieval failed with `AccessDeniedException`; the SDK role was not a project member, but the precise denial cause was not established. This is a failed live gate, not evidence of product-read support.

An inventory search without a project identifier returned `ValidationException`: AWS reported that `owningProjectId` is mandatory for `DATA_PRODUCT`. A direct boto3 search with the owning project supplied reached AWS but returned `AccessDeniedException`; neither search path passed. The common SDK inventory search does not currently provide an owning project identifier, so it needs design and implementation work before this configuration can pass. The project member selector did not offer the SDK role during this attempt; the cause was not established. Project membership may expose resources through the project's execution role and must be assessed before granting it.

The non-secret connection configuration used for the attempt is under `/tmp/odps-aws-live/`; it is temporary and is not release evidence. Identity Center tokens are cached under the standard AWS SSO cache. No claims are made for other domain types, publication, asset or schema inspection, or environments.

## Live retry: product retrieval and inventory search

On 2026-12-02, the SDK SSO flow and connection check succeeded against a single IAM-based V2 domain in `us-east-1`, with Python 3.14.3 and boto3/botocore 1.43.67. After the user approved project access, the IAM Identity Center permission-set role's existing DataZone group profile was added to the product's project. AWS rejected `PROJECT_CATALOG_VIEWER` for this V2 domain; `PROJECT_CONTRIBUTOR` succeeded and membership was verified. This designation is broader than catalog viewer, and project membership may expose data and compute through the project's broad execution role. The role's IAM policy itself grants selected DataZone and Glue reads; this does not prove all effective project permissions are read-only.

The opt-in live test retrieved the unpublished metadata-only product and found it in a project-scoped inventory search. The shared CLI `catalog list` and `catalog search` also returned the product. The configured project is passed as `owningProjectIdentifier`; the result is scoped to that project, not a domain-wide inventory. The tested source was an uncommitted working tree based on `0743beb9d5ef17c553a3c512c9d0790437ad4b54`. Live command:

```sh
ODPS_AWS_LIVE_READ=1 ODPS_AWS_LIVE_CONFIG=/tmp/odps-aws-live/connections.yaml \
  ODPS_AWS_LIVE_CONNECTION=aws ODPS_AWS_LIVE_PRODUCT_ID=PRODUCT_ID \
  OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 python3 -m pytest -q tests/test_aws_live.py
```

This evidence covers only this IAM-based domain, role, single product, retrieval and inventory search. It does not establish a full release gate, published listings, assets, Glue schemas, Identity Center-based domains, standalone DataZone, or other environments.

## Read-gate verification update, 2026-12-02

The designated test product was exercised in one IAM-based V2 domain in `us-east-1`, in an existing account ending in `9077`, using an IAM Identity Center permission-set role and its project membership. The account itself was not established as a disposable sandbox. The SDK reports version `0.9.0`; Python was 3.14.3, boto3 and botocore were 1.43.67. The source was an uncommitted working tree based on `0743beb9d5ef17c553a3c512c9d0790437ad4b54`; it is not a released commit. A wheel built from that working tree had SHA-256 `62e7b3bdbeb195ae6f46d78768f322f18a62017e9f2761da9c31b8ed7923098b`.

| Read capability | Observed live result | Limitations |
| --- | --- | --- |
| Identity and domain diagnostics | Passed: caller, account, region and available domain returned | One SSO role and region; not a general least-privilege proof |
| Inventory and product | Passed: CLI list/search, direct product read, explicit revision read | One unpublished metadata-only product, one project; no live multi-page dataset |
| Product revisions | Passed: listed the product's inventory revision | One revision only |
| Published listings | Passed: search call returned an empty page | No designated published test listing, so no positive listing or ID mapping verification |
| MCP | Passed: read-only dispatcher product retrieval and inventory search | Modern optional MCP transport was not live-tested |
| Linked asset / metadata form | Blocked: no designated test asset or populated metadata form | Synthetic fixture tests only; product does not resolve linked assets automatically |
| Glue schema | Blocked: no designated test table | Synthetic fixture tests only; no data rows read |
| Errors | Passed: unknown product, asset and Glue table returned sanitized `not_found` errors | Earlier live product access was denied before project membership; throttling and expired credentials exercised offline only |
| IAM-based V2 domain | Only the operations identified above passed | Contributor membership grants broader project access than a catalog viewer; role IAM policy allows selected read operations, but effective project access is not proven read-only |
| Identity Center domain / standalone DataZone | Unverified | No designated live environment |

The updated opt-in live test passed eight checks covering product, inventory, revisions, empty listing search, MCP reads, CLI reads, CLI activity logging and disabled logging, and missing-resource errors; positive listing, asset and Glue checks skip explicitly unless their test resource identifiers are provided. No resource creation, publication, deletion, or access changes were performed in this verification update. The account's existing resources were not inspected as test fixtures. The test product created earlier remains in place.

The full offline coverage run completed successfully from the same production-code snapshot after the Glue error-classification fix. Command: `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-read-final.coverage python3 -m pytest -q --cov=open_data_products --cov-branch --cov-report=json:/tmp/odps-aws-read-final.json`. The raw report and log are temporary and should be archived for release evidence. All SDK production modules in the coverage source are measured under the existing coverage configuration; `tests` and test files are omitted, and the report configuration excludes the listed pragma, representation, assertion, not-implemented, main and type-checking lines. SDK lines: 21,415/24,671 (86.802%); branches: 7,558/10,022 (75.414%). The pre-existing SDK branch gap has a separate gate: at least 460 more covered branch outcomes are needed at the present denominator to reach 80%, before any denominator changes. A reliable time estimate requires identifying and sizing those branches; it has not been established.

The CI AWS-specific group includes `integrations/aws.py`, `integrations/_aws_sso.py`, and `mcp/_aws.py`: 305/351 lines (86.895%) and 101/128 branches (78.906%). The separate common catalog group is 185/197 lines (93.909%) and 105/114 branches (92.105%). The shared configuration and guided CLI modules, which also contain AWS paths, measure 1,374/1,566 lines and 589/744 branches as whole shared modules; the AWS-specific CI threshold does not isolate those shared paths. The AWS-specific line threshold exceeds 80% using unrounded counts; coverage is not live proof. CI specifies the AWS extra for the Python 3.8–3.14 matrix, but this working-tree CI has not been observed remotely. Uncovered AWS-specific lines include unexpected response handling, some credential/session construction and timeout/selection branches; review the JSON `missing_lines` and `missing_branches` before release.

A source distribution and wheel built successfully in an isolated build environment and passed `twine check`. An independently installed wheel with the AWS extra successfully listed the designated product. That package test does not establish other Python versions or the skipped live capabilities. The first attempt to build without isolation failed because `wheel` was not installed in the host environment; the subsequent isolated build passed.

The initial missing-Glue-table check returned a generic AWS error. AWS reported `EntityNotFoundException`; the SDK now maps it to the sanitized `not_found` category, covered by an offline regression test and the repeated live negative test. An initial live test fixture used an identifier exceeding the API length constraint; after shortening the identifier the negative checks passed.

## Synthetic resource and positive listing checks, 2026-12-02

In the same existing account and IAM-based V2 domain, the user authorized synthetic test resources. The following remain in place; the account has not been established as a disposable sandbox:

- Glue database `odps_sdk_read_test_20261202_1`, with metadata-only table `synthetic_orders`. Its columns are `order_id` (`string`) and `total` (`decimal(10,2)`); its partition key is `order_date` (`date`). No data rows or S3 location were created for this table.
- DataZone custom asset type `ODPSSDKReadTestAsset20261202` and metadata-only asset `d38f2fg1lysq3r`, revision `1`.
- Data product `6hfht6n5b5kb6v`, revision `1`, links that asset. The user separately authorized publishing this synthetic product. Listing `c9gltk7yg47bjb`, revision `1`, is visible through the SDK's listing search. Publication makes its synthetic metadata discoverable to eligible domain catalog users; the listing remains published.

The shared CLI retrieved the product with its asset reference, retrieved the asset, read the exact Glue columns and partition key, and listed the published product with both its product and listing identifiers. These observations cover only this identity, project, region and synthetic resource shape. The asset and product have no populated custom metadata forms; multi-page listings, Identity Center domains, standalone DataZone and other credential configurations remain unverified. Product listing visibility is subject to the caller's permissions. No AWS access permissions were changed during this update, and no test resources were deleted or unpublished.

The expanded opt-in tests assert the asset link, CLI asset and schema paths, and optionally an exact schema using `ODPS_AWS_LIVE_GLUE_EXPECTED_SCHEMA` (JSON with `columns` and `partition_keys`). Positive listing verification uses `ODPS_AWS_LIVE_LISTING_ID`. Keep actual credentials out of the test settings and evidence.

The expanded `tests/test_aws_live.py` suite passed all 11 checks with the synthetic product, asset, listing and Glue identifiers and the exact expected schema supplied. This is evidence for these live reads, not approval of a release or evidence for reviewed writes.

## Populated forms, pagination and coverage update, 2026-12-02

In the same domain and project, a synthetic form type `ODPSSDKSyntheticForm20261202` revision `1` and an unpublished synthetic product `al2zb9q2kuojs7` were created. The product links the existing synthetic asset and contains the form value `{"label":"synthetic-value"}`. The SDK product read and shared CLI returned the populated form; the MCP product summary omitted both the form and its value. Live project inventory search was also verified across continuation pages using page size one and multiple synthetic products. The complete opt-in live suite passed all 13 checks, including the earlier listing and Glue checks. The form product and form type remain in place. No additional publication, permission change or deletion was performed. An initial create request was rejected by AWS validation due to a hyphen in the qualified form identifier; retrying with the form type name succeeded.

Coverage was remeasured on the uncommitted working tree with Python 3.14.3 using:

```sh
OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-form-gate.coverage \
  python3 -m pytest -q --cov=open_data_products --cov-branch \
  --cov-report=json:/tmp/odps-aws-form-gate.json
```

The full suite passed; its opt-in live tests were skipped in this separate offline coverage run and exercised in the live run above. AWS-specific modules defined by the CI group covered 313/351 lines (89.174%) and 107/128 branches (83.594%). The common catalog group covered 185/197 lines (93.909%) and 105/114 branches (92.105%). SDK-wide coverage was 21,423/24,671 lines (86.835%) and 7,564/10,022 branches (75.474%). At the current denominator, 454 additional covered SDK-wide branch outcomes would be needed to reach 80%; effort remains unestimated. The CI configuration now requires both line and branch coverage to exceed 80% for the AWS and common catalog groups, using unrounded counts. Modified remote CI has not been observed running. These group metrics do not isolate AWS paths inside shared configuration modules, and the `/tmp` coverage report is temporary rather than durable release evidence.

The populated test covers a data product form with one string field, not asset forms, other field types or custom form schema combinations. Paging evidence covers inventory in one project; published-listing multi-page behavior remains live-unverified. Identity Center-based domains, standalone DataZone, other AWS environments and the optional modern MCP transport remain unverified. Claims for these configurations require their own relevant gates.

## Populated asset form and published listing pagination, 2026-12-02

In the same IAM-based V2 domain and project, synthetic asset type `ODPSSDKFormAssetType20261202` revision `1` and synthetic asset `5na3zlz2jqjj1j` revision `1` were created. The asset contains a required `ODPSSDKSyntheticForm20261202` form with synthetic content `{"label":"synthetic-asset-value"}`. The SDK's asset read and the shared `catalog asset` CLI both returned that content. This fixture is metadata only and remains in place.

The user separately authorized publication of the existing synthetic form product `al2zb9q2kuojs7`; listing `6904durd30r2uf` revision `1` is visible alongside previously published synthetic listing `c9gltk7yg47bjb`. SDK listing search and the shared `catalog list --scope listings` command each traversed continuation pages with page size one, and returned both designated listing IDs. The synthetic product metadata and form may be discoverable by eligible catalog users. Both listings remain published; no permissions were changed and no test resources were deleted or unpublished.

The expanded opt-in live suite passed all 15 checks against this connection, including the populated asset form and multi-page listing checks. The full offline suite also passed with live tests skipped; package import, manifest JSON, formatting, lint and whitespace checks passed. This update changes tests and documentation rather than SDK production code; the previous coverage measurements remain the most recent. Results cover one IAM-based V2 domain, one role, one region, a single string-valued asset form and two synthetic published listings. Other domain configurations, other form field types, optional modern MCP transport and remote CI remain unverified. Pagination reflects the caller's permissions and is not a consistent snapshot.

## Modern MCP and domain availability, 2026-12-02

Using Python 3.14.3 and MCP SDK 2.3.0 in an isolated virtual environment, the existing modern stdio protocol tests passed, including read-only tool filtering, validation and a local-write transport check. The legacy-client compatibility test skipped because it requires MCP SDK 1. A new opt-in test started the modern read-only stdio server and used an MCP SDK 2 client to retrieve a real synthetic AWS product and search project inventory in the existing IAM-based V2 domain. It verified that product forms are omitted and a destructive catalog tool is unavailable. This is a live transport check for that one connection, not evidence for other AWS domain types or HTTP transports.

CI now includes a separate Python 3.14 job that installs the MCP 2 extra and runs the protocol security tests, so the modern tests are not silently skipped due to an older MCP package. The new job has not been observed on remote CI and does not run the credential-dependent live AWS test.

The full offline suite also passed in the same MCP 2 environment with the AWS live tests disabled. The live modern test was repeated with the populated-form synthetic product and confirmed the form's synthetic value was absent from the MCP summary.

The SDK role was denied `ListDomains`; an administrative console inventory of the current account in `us-east-1` returned one available V2 domain, the existing IAM-based test domain. The console showed no Identity Center-based domains in that region. No existing standalone DataZone V1 or Identity Center-based V2 test domain was identified there; no claim is made about other regions or accounts. A manually configured Identity Center-based V2 domain was prepared for review with AWS-managed execution and service roles, but not submitted as of this evidence entry. Those roles permit service operations on behalf of authorized users, and further project and identity access would require review. The standalone DataZone gate also remains unverified.

## Identity Center test-domain setup, 2026-12-02

After the user authorized its creation, AWS created `ODPS-SDK-Identity-Center-Read-Test` (`dzd-4q6s6lqwwif5gn`) in `us-east-1`. Administrative `GetDomain` reported status `AVAILABLE`, version `V2`, the `AmazonSageMakerDomainExecution` and `AmazonSageMakerDomainService` roles, and SSO type `DISABLED`. The SDK's existing SSO permission-set role successfully ran the domain diagnostic against the new domain. This is not a product-read or Identity Center domain gate: AWS created the domain with SSO disabled and no test project or product was established. The IAM Identity Center connection was prepared with explicit user/group assignment required; AWS warns that the assignment setting cannot be changed after saving. Connecting it and assigning access are separate changes that require review. The domain and roles remain in place.

After separate user authorization, IAM Identity Center was connected to this domain with `userAssignment=MANUAL`, requiring explicit assignments. The existing Identity Center instance was used; no user or group was assigned through that SSO configuration. AWS rejected creation of a project without a profile, so a synthetic profile `aombgupw079vvr` with no environment configurations, project `60t9vbyb1sapbb`, and unpublished metadata-only product `d43zbt6ajldqnb` were created. Administrative project retrieval returned no project execution role, and its deployment status was successful. The SDK's existing SSO role's initial product read returned a sanitized `permission` error; the project currently lists only its creator as owner. This is a failed live read attempt, not proof of the exact cause or of SDK support for this configuration. Additional project membership requires separate review.

The same SDK role's shared CLI listing search in this domain succeeded and returned an empty page. This shows the search call works for this principal and empty result; it does not verify positive listing discovery or product access.

## Identity Center domain read retry, 2026-12-02

The user authorized membership for the existing `ODPSSDKReadOnly` IAM role in the synthetic project. Its domain role group profile already existed. AWS rejected `PROJECT_CATALOG_VIEWER` for this V2 domain; the separately authorized `PROJECT_CONTRIBUTOR` fallback succeeded and was confirmed in project membership. This designation is broader than catalog viewer. The project response did not include a project execution role; that does not establish that all effective permissions are read-only, and AWS managed policies can change. The IAM Identity Center connection uses explicit assignment, but this test uses an IAM role session obtained through IAM Identity Center rather than a separately assigned SSO portal user.

A second unpublished synthetic product `64gj4pykv5wdnr` was created for inventory pagination. An administrative attempt to create a custom metadata form type failed with `AccessDeniedException` because AWS reported that no grant permitted `CreateFormType`; no additional grant was made. The project, profile, products, domain, roles and contributor membership remain in place. No product was published in this domain.

The opt-in AWS live suite ran with Python 3.14.3, boto3/botocore 1.43.67 and MCP 2.3.0: **11 passed, 5 skipped**. Passing checks included product and revision retrieval, project-scoped inventory search and continuation across pages, empty published-listing search, shared CLI product and inventory reads, activity logging and its disable option, missing-resource error handling, MCP dispatcher and modern stdio product/inventory reads, and the exact schema of the pre-existing synthetic Glue table in the same AWS account and region. Skips were positive published-listing lookup, published-listing pagination, populated product forms, asset retrieval and populated asset forms. The Glue table is not shown to be linked to this project's data products.

These results establish only the exercised operations for this Identity Center-connected V2 domain, the tested IAM role session, region and project, with the stated membership. They do not establish SSO portal-user access, positive listing/asset/form behavior in this domain, standalone DataZone, other principals or regions, or full release readiness. The tests were run from the uncommitted working tree; no remote CI result was observed.

## Additional Identity Center and standalone reads, 2026-12-03

In the Identity Center-connected domain, AWS rejected publication of the first synthetic product revision because it contained no items. A metadata-only asset `6rxf3o0vcrq8iv` was created with the AWS-managed Glue table asset type and populated Glue form referencing the existing synthetic Glue table. The asset form intentionally has an empty `columns` array; the actual Glue table schema is verified separately. Both synthetic products were revised to link the asset. After the user specifically approved publication including the account ID and test-table ARN in the asset metadata, product revisions `2` were published as listings `b0bf21tiviqzdz` and `5mkxzjos89ydgn`; the associated asset metadata may be discoverable to eligible catalog users. A separate unpublished product `djg86jc631a8mf` carries a populated AWS-managed Glue form. No additional governance grant was made.

The expanded opt-in AWS read suite passed all 16 checks in this domain with the existing IAM role session, including positive listing discovery and multi-page continuation, populated product and asset forms, linked asset reads, Glue schema, and modern MCP stdio reads and summary redaction. The live tests now use an explicit synthetic redaction sentinel: ordinary form values can also legitimately appear elsewhere in an MCP summary, such as its region. The synthetic fixtures and published listings remain in place. This does not prove standalone DataZone support, another principal type, the user's SSO portal session, custom form types, other schema shapes, or remote CI.

The full offline suite passed after the live-test assertion update, as did the package import, manifest JSON, formatting, lint and whitespace checks. The live-only tests were skipped in that offline suite and exercised separately above.

After user approval, standalone DataZone domain `dzd-ao005vkpv3apif` was created in `us-east-1` with an AWS-managed domain execution role and without quick setup. Administrative `GetDomain` returned `AVAILABLE`, version `V1` and SSO disabled. A synthetic project `4c7v67nbfqcyw7` and unpublished product `bh6avi0j4urspz` were created. Its project has no project execution role in the observed response. The existing SDK IAM role's initial product-read test returned a sanitized permission error, while an empty published-listing search succeeded. A distinct project grant remains subject to user authorization; the standalone product-read gate has not passed.

## Standalone DataZone read retry, 2026-12-03

After user authorization, the existing SDK SSO permission-set IAM role was added to project `4c7v67nbfqcyw7` as `PROJECT_CATALOG_VIEWER`; project membership confirmed the designation. AWS rejected creating an IAM role group profile in this V1 domain, but returned an activated IAM user profile for the role, which accepted viewer membership. No contributor fallback or additional governance grant was required. The project response previously showed no project execution role; that observation alone is not a complete effective-permissions assessment.

A metadata-only Glue asset `4epkug0twwonc7` revision `1` and linked synthetic product `bsgpq7ldlntkfb` revision `1` were created. The product and asset contain populated AWS-managed Glue forms referencing the existing synthetic test table, including its account ID and ARN; the form's `columns` array is empty and the real Glue schema is checked separately. Existing synthetic product `bh6avi0j4urspz` was revised to link the asset. With separate user approval, these product revisions were published as listings `625wf51r6qbi93` and `buq4e6fwu53a5j`, respectively. Eligible catalog users may discover the synthetic metadata. The domain, project, membership, fixtures and published listings remain in place.

The opt-in `tests/test_aws_live.py` suite passed **16 of 16 checks**, using Python 3.14.3, boto3/botocore 1.43.67 and MCP SDK 2.3.0. Checks covered product and revision reads, inventory and published-listing pagination, populated product and asset forms, linked asset retrieval, the exact existing Glue table schema, shared CLI operations and logging behavior, sanitized missing-resource errors, MCP dispatcher reads, and modern read-only MCP stdio reads with form redaction. The run used the SDK role session in this standalone V1 domain, one project, one account and one region, from the uncommitted working tree. It does not establish support for other principals, regions, form schemas or remote CI, and is not evidence for write capabilities. No customer rows were read.

## Read release preparation, 2026-12-03

The complete offline suite passed on Python 3.14.3 with AWS live tests disabled in that run; the live runs are reported separately above. The command was `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0 COVERAGE_FILE=/tmp/odps-aws-release.coverage /tmp/odps-mcp2-gate/bin/python -m pytest -q --cov=open_data_products --cov-branch --cov-report=json:/tmp/odps-aws-release-coverage.json`. AWS-specific modules covered 313/351 lines (89.174%) and 107/128 branches (83.594%); the common catalog modules covered 185/197 lines (93.909%) and 105/114 branches (92.105%). SDK-wide coverage was 21,423/24,671 lines (86.835%) and 7,564/10,022 branches (75.474%); the existing branch gap remains a separate remediation gate and has no established estimate. Shared configuration modules are not isolated in the AWS-specific group. The raw local report is temporary; the updated CI workflow is configured to upload both XML and JSON coverage, but its remote execution remains to be verified.

An isolated Python 3.12 environment with the declared boto3 minimum 1.35.99 passed the focused AWS, SSO and catalog tests. A Python 3.8 minimum-dependency check was added to CI; that new job step has not been observed remotely. An isolated source and wheel build passed `twine check`. The installed wheel, independently of the source tree, passed a standalone live product and inventory read with the AWS extra. The tested wheel was version `0.9.0`, SHA-256 `cec3d993c88478a34d2842296b6e366549e27f93c84c68d2d43bf113f954d414`; this already published version is a test artifact, not a new release. A distinct version and verified remote CI are required before publishing. These checks do not establish compatibility for every dependency version or environment.

## Main-based AWS-only candidate, 2026-12-03

The AWS changes were ported without the DataHub integration or separate Jira and Databricks distributions onto main commit `b889133d2bb5b53fbfe7e88c7af41fd01894f546`. An earlier local candidate used `0.10.0`; after the user decided there will be no intermediate release, the development branch retained `0.9.0`. The eventual target is 1.0, subject to its own gates. Existing features already on main remain in the SDK, and their separate claims and gates are not established by AWS tests. Remote CI had not run against this port when these observations were recorded.

The full offline suite passed with AWS live tests disabled. With `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0` and Python 3.14.3, `pytest -q --cov=open_data_products --cov-branch --cov-report=json:/tmp/odps-aws-only-final.json` measured AWS-specific modules at 348/384 lines (90.625%) and 139/158 branches (87.975%); common catalog modules measured 177/186 lines (95.161%) and 99/108 branches (91.667%). SDK-wide coverage was 21,586/24,644 lines and 7,712/10,064 branches. The separate SDK-wide branch-coverage remediation remains open. The local coverage report is temporary.

The opt-in live suite passed all 16 checks on this port in each of the IAM-based V2, Identity Center-connected V2 and standalone V1 test domains, using the same designated account, region, role, projects and synthetic resources described above. An independently installed `0.10.0` wheel passed standalone product and inventory retrieval; that wheel was built before this final evidence update. These checks do not prove support for other accounts, principals or regions. Release and publication are on hold.
