# Submit a plugin release

Open **Become a provider → Submit a plugin release** in the marketplace, or follow **Your account → As a provider → Marketplace offerings**. Both open the dedicated `/provider/submit/` page. On your first visit, sign in, complete **Provider details**, and contact marketplace support to link the account to the publisher you represent. Once linked, you can submit new products and updates yourself.

## Prepare the release

1. Choose a stable marketplace product slug. For an update, reuse the slug of your listing. Enter the display name, Python distribution name, exact tested package version, customer outcome, a copyable command and its expected result.
2. Supply permanent HTTPS links for setup, support and the CI run. Use links without credentials, query strings or fragments. Give reviewers access to the CI run through your usual permissions.
3. Run the [vendor test kit](../../examples/vendor-plugin) using the [build and test guide](build-and-test.md). Select real workflow tests for the interfaces and environment you intend to list. Each run gets its own output directory. Use the release evidence from the run that tested the artifact you are submitting.

## Attach the expected materials

**Open-source extension** — enter the license, the HTTPS Git repository used by the kit and its full 40-character commit. Attach `release-evidence.json`. You can distribute through PyPI and use the PyPI installation command in your guide. The reviewed source revision identifies what you tested. No wheel upload is required.

**Commercial plugin** — enter the price, currency and billing period. Upload the tested wheel under its original filename and enter its SHA-256. Attach `release-evidence.json` and the completed `purchase-run.json` from the [sandbox buyer rehearsal](test-purchase.md). Use the same marketplace slug, package name, version and wheel throughout. Submit separately for each tested wheel. The maximum wheel size is 64 MiB and each JSON report can be up to 256 KiB. Keep credentials, receipts, license keys and customer data out of submissions.

## Read the automated decision

Choose **Submit for automated review**. The page displays a numbered review in your provider’s **Submission history**. Checks cover required listing fields, URL format, release identity, recorded runtime, the installed-package contract and named workflow test results. All selected tests must have run and passed.

For open releases, the commit and repository must match the kit report. For paid releases, the marketplace also computes the uploaded file’s digest, checks its wheel metadata and matches the sandbox report to the release. The report must record a priced sandbox order, an active product license, the order confirmation PDF and at least one passing paid-operation test. A preflight report is insufficient.

**Changes required** — expand the review, read each failed check and select **Revise and resubmit**. The marketplace restores your listing fields. Select the files again, correcting or regenerating the evidence as needed. An identical retry returns the same review ID.

**Review passed** — the release is accepted for catalog preparation. The provider retains responsibility for the test results and product claims. Automated review evaluates submitted evidence. Catalog publication, buyer delivery and commercial checkout configuration remain separate operator steps.
