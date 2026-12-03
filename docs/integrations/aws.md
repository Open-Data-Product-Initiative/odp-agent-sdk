# AWS DataZone discovery (preview)

The read-only integration has been live-tested against an IAM-based V2 domain, an Identity Center-connected V2 domain and a standalone DataZone V1 domain. The tests used one IAM Identity Center permission-set role session in one account and region, with project membership and synthetic resources. Product and asset reads, populated forms, pagination, Glue schema and read-only MCP transport passed in the designated environments. Other identities, regions and schema shapes require their own verification. See the [verification evidence](../reports/aws-phase-1-evidence.md).

Install the optional dependency:

```sh
pip install 'open-data-products[aws]'
```

Use `open-data-products config connections add` and select AWS, or create an entry in the existing `connections.yaml`:

```yaml
version: 1
default_connection: aws
connections:
  aws:
    platform: aws
    region: us-east-1
    domain: dzd-example
    project: project-id # required to list or search inventory
    profile: example-profile # omit to use the default AWS credential chain
    read_only: true
```

For IAM Identity Center, select **IAM Identity Center** during setup and enter the start URL, Identity Center region, AWS account ID and role name. Then run `open-data-products connect aws` in an interactive terminal. If sign-in is needed, the SDK opens a browser and displays the verification code. The AWS CLI is not required. The SDK stores the sign-in token and refresh information in the standard AWS SSO cache outside the repository so boto3 can use and refresh the session; no token is stored in `connections.yaml`. Treat the AWS cache as sensitive. The browser flow was exercised in the IAM-based domain smoke test.

An existing AWS profile that uses IAM Identity Center can also be selected in setup; `connect` uses its existing SSO settings if a new login is needed.

For unattended use, select **existing credentials or profile** and leave the profile blank to use the standard AWS credential chain. An appropriately provisioned workload identity, such as an EC2 or container role or web-identity role, can supply temporary credentials without a browser. AWS must be configured to grant that identity the required access; the SDK does not create or grant the role.

No credential values belong in this file. The AWS SDK resolves credentials using its normal chain; profiles can use IAM Identity Center and temporary credentials. AWS provider authentication may access networks and use its own local cache, including IAM Identity Center's `~/.aws/sso/cache`. The SDK's CLI normally writes `.open-data-products/activity.log`; set `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0` to disable it. AWS commands do not log customer metadata or tokens. The config status command checks a named AWS connection only when `--test` is used, which makes read-only identity and domain requests.

```sh
open-data-products config connections list --json
open-data-products connect aws
open-data-products aws products list --scope inventory --json
open-data-products aws products search "sales" --scope listings --json
open-data-products aws products get --id PRODUCT_ID --json
open-data-products aws products revisions --id PRODUCT_ID --json
open-data-products aws assets get --id ASSET_ID --json
open-data-products aws schema get --database DATABASE --table TABLE --json

# Equivalent shared catalog commands
open-data-products catalog list --scope inventory --json
open-data-products catalog search "sales" --scope listings --json
open-data-products catalog get --id PRODUCT_ID --json
open-data-products catalog get --id PRODUCT_ID --revision REVISION --json
open-data-products catalog revisions --id PRODUCT_ID --json
open-data-products catalog asset --id ASSET_ID --json
open-data-products catalog schema --database DATABASE --table TABLE --json
```

`connect` checks the AWS identity and domain, reports the caller account and region when available, and selects the connection for the workspace. `--config` selects another connection file and `--connection` selects a different named connection. Inventory and published listings are distinct; `--scope` is required for AWS list and search. Configure the owning `project` on the connection to list or search its inventory; the result is limited to that project and the caller's access. Product retrieval and published-listing search do not require this setting. A listing's `id` is its product ID when available; its `listing_id` identifies the published entry. The product summary reports linked asset references, glossary terms and metadata forms when AWS supplies them. Product and asset `--revision` are optional. `catalog schema` accepts `--catalog-id` when a Glue catalog must be selected. Revision, asset and schema inspection currently support AWS only and report unsupported connections explicitly.

## Resolve connection and discovery problems

Use `open-data-products connect status` to see the selected workspace connection.
To inspect or change a named connection, use `open-data-products config connections
list` or `open-data-products config connections edit --name CONNECTION`. These
configuration commands use the workspace's `connections.yaml`. For another file,
edit that file and pass `--config` to `connect` or the catalog command.

| What you see | What to check |
| --- | --- |
| Sign-in expired or credentials need renewal | For IAM Identity Center, run `open-data-products connect CONNECTION` in an interactive terminal and complete the browser authorization. For a workload identity, renew its credential provider instead. |
| Identity Center sign-in is denied or the password reset does not work | Check the Identity Center start URL, region, account and role in the connection, and ask your administrator to check the user and assignment. The Identity Center user may differ from the AWS account root user. Use the account's own recovery process; the SDK does not set your password. |
| AWS permissions error on a product, revision, inventory or asset | Ask the administrator to check both IAM permissions and project membership for the identity used by the SDK. A successful `connect` checks identity and domain access; it does not prove access to every project or product. Project membership can grant access to project data or compute, so review its effects before changing it. |
| AWS permissions error on published listings | Ask the administrator to check the caller's domain catalog access and AWS permissions. Listing visibility and project inventory are different. |
| AWS permissions error on a schema | Ask the administrator to check the caller's Glue permissions and access to the table in the specified account, region and catalog. |
| Inventory needs a project ID | Edit the named connection and set its owning DataZone project ID. Use `--scope inventory` for that project's products or `--scope listings` for published products. |
| No products, or a resource is not found | Check the selected account, region, domain, project, ID and access. A published listing ID differs from the product ID used by `catalog get`. Empty or missing results are not proof that the resource does not exist. |
| Throttling or a network error | Retry after a pause; if it persists, check connectivity or ask the administrator to review service quotas. |
| Unsupported AWS operation or model | Check that the SDK and its `aws` extra are installed and up to date. Some AWS environments and dependency versions may expose different API capabilities. |

During environment setup, an administrator may need to connect a domain to the
appropriate Identity Center instance and assign users before portal sign-in works.
Our tests found that project membership options vary by domain type: a V2 domain
rejected catalog viewer and accepted contributor, while the standalone V1 domain
accepted viewer through an IAM user profile. Do not grant contributor solely to
clear an error without reviewing its wider effects. AWS also rejected publication
of an empty test product until it linked an asset. Publication and access changes
are administrator decisions; the read-only SDK does not perform them.

List and search return one bounded page; use `--limit` and the returned `--cursor` to continue. Revision listing also returns a cursor. Even a complete traversal is limited by caller visibility, search semantics and concurrent changes; absence is not evidence of nonexistence. Asset inspection may return metadata forms; Glue schema inspection returns column and partition metadata, not data rows. A failed separate asset lookup does not discard the product already retrieved.

Python users can use the same configuration surface:

```python
from open_data_products import load_integration_config, open_integration

profile = load_integration_config("connections.yaml").select("aws")
with open_integration(profile) as aws:
    result = aws.search_products(scope="inventory")
    product = aws.get_product(product_id="PRODUCT_ID")
```

MCP offers `aws_search_products` and `aws_get_product` through the same named connection (or direct parameters). It returns bounded summaries rather than full metadata bodies. Search is limited to two pages of twenty results and marks truncation. No AWS write, publication, access grant, ODPS generation or comparison is implemented. All cloud operations require the caller's own AWS and domain permissions. The error category is intentionally sanitized; a denied read or 404 must not be interpreted as proof of absence.

For an explicitly designated environment and existing product, the read-only smoke test is opt-in:

```sh
ODPS_AWS_LIVE_READ=1 ODPS_AWS_LIVE_CONFIG=/path/to/connections.yaml \
  ODPS_AWS_LIVE_CONNECTION=aws ODPS_AWS_LIVE_PRODUCT_ID=PRODUCT_ID \
  python -m pytest -q tests/test_aws_live.py
```

The test connection needs a project for inventory search. To exercise additional
test resources, set `ODPS_AWS_LIVE_LISTING_ID`; `ODPS_AWS_LIVE_ASSET_ID` for an
asset linked to the designated product; or both `ODPS_AWS_LIVE_GLUE_DATABASE`
and `ODPS_AWS_LIVE_GLUE_TABLE`. Optionally set
`ODPS_AWS_LIVE_GLUE_EXPECTED_SCHEMA` to JSON containing the expected `columns`
and `partition_keys`. For populated forms, set `ODPS_AWS_LIVE_FORM_PRODUCT_ID`
and `ODPS_AWS_LIVE_FORM_CONTENT` to the expected JSON object. For live
pagination, set `ODPS_AWS_LIVE_SECOND_PRODUCT_ID` to another visible product.
Set `ODPS_AWS_LIVE_FORM_REDACTION_SENTINEL` to a unique synthetic string from
the expected product form to check that MCP summaries do not reveal it.
To verify a populated asset form, set `ODPS_AWS_LIVE_FORM_ASSET_ID` and
`ODPS_AWS_LIVE_ASSET_FORM_CONTENT` to its expected JSON object. To exercise
published listing pagination, set `ODPS_AWS_LIVE_LISTING_ID` and
`ODPS_AWS_LIVE_SECOND_LISTING_ID` to distinct visible listing IDs.
With MCP SDK 2 installed, set `ODPS_AWS_LIVE_MODERN_MCP=1` to exercise live AWS
product and inventory reads through the modern read-only stdio transport.
Use synthetic values for these assertions. Checks without their designated
resource are reported as skipped. The tests do not create or delete AWS
resources.

Record the test date, SDK and boto3 versions, source commit, domain type, region, redacted account, project and identity type separately, without customer content. A passed retrieval establishes only the tested configuration and operation. `next_cursor` can be passed as `--cursor` to continue a bounded search or revision listing; treat it as sensitive operational data and do not put it in logs or public reports.

For consistent discovery commands across platforms, see [Common catalog discovery](catalog.md). The selected workspace connection also applies to the shared catalog commands.
