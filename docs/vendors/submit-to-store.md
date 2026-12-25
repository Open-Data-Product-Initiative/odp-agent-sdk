# Submit a plugin release

Open **Become a provider → Submit a plugin release** in the marketplace, or follow **Your account → As a provider → Marketplace offerings**. Both open the dedicated `/provider/submit/` page. On your first visit, sign in, complete **Provider details**, and contact marketplace support to link the account to the publisher you represent. Once linked, you can submit new products and updates yourself.

## Prepare the release

For a **free PyPI listing**, enter the published package name, its exact version and installation guidance. The marketplace generates the pinned pip command. Under **Troubleshooting Q&A**, select **Add a question** for each problem customers are likely to encounter. Enter the question in their words and the steps that resolve it. You can leave this section empty.

**Example question** — Why does Python say “No module named …” after installation?

**Example answer** — Activate the environment where you run the plugin. Use that environment’s `python -m pip show PACKAGE` to check the installation. If the package is missing, run the pinned install command shown on the listing with that same Python interpreter.

For a **commercial binary listing**, enter the stable marketplace slug, display name, Python distribution, tested version, customer outcome, example command and expected result. Supply permanent HTTPS links for setup, support and CI without credentials, query strings or fragments. State the price, currency and billing period.

**Both paths require a vendor test report.** Run the [vendor test kit](../../examples/vendor-plugin) against the exact release and include at least one customer workflow test. Troubleshooting answers help customers resolve problems after installation. The submission still requires the passing report, even when you include a troubleshooting guide.

## Attach the expected materials

**Free PyPI plugin ($0)** — enter the PyPI distribution name, exact published version and installation guidance. Attach `release-evidence.json` from the kit’s `--pypi` run. The marketplace derives the package URL and pinned installation command, checks the tested file against public PyPI and fixes the listing price at zero. Customers install directly with pip.

**Commercial plugin** — enter the price, currency and billing period. Upload the tested wheel under its original filename and enter its SHA-256. Attach `release-evidence.json` and the completed `purchase-run.json` from the [sandbox buyer rehearsal](test-purchase.md). Use the same marketplace slug, package name, version and wheel throughout. Submit separately for each tested wheel. The maximum wheel size is 64 MiB and each JSON report can be up to 256 KiB. Keep credentials, receipts, license keys and customer data out of submissions.

## Read the automated decision

Choose **Submit for automated review**. The page displays a numbered review in your provider’s **Submission history**. Checks cover required listing fields, URL format, release identity, recorded runtime, the installed-package contract and named workflow test results. All selected tests must have run and passed.

For PyPI releases, the package, version and tested file digest must match an available, unyanked file on public PyPI. For paid releases, the marketplace also computes the uploaded file’s digest, checks its wheel metadata and matches the sandbox report to the release. The report must record a priced sandbox order, an active product license, the order confirmation PDF and at least one passing paid-operation test. A preflight report is insufficient.

**Changes required** — expand the review, read each failed check and select **Revise and resubmit**. The marketplace restores your listing fields. Select the files again, correcting or regenerating the evidence as needed. An identical retry returns the same review ID.

**Awaiting admin review** — a marketplace super admin can now inspect your listing, test report and check results. The same review applies to free PyPI and commercial releases. For a commercial release, the admin can also inspect the staged wheel and sandbox purchase report. If the admin requests changes, their note appears in your submission history. Correct the materials and resubmit.

**Accepted** — a marketplace super admin has accepted the release for catalog preparation. The provider retains responsibility for the test results and product claims. Automated review evaluates submitted evidence. Catalog publication, buyer delivery and commercial checkout configuration remain separate operator steps.

## After your release is accepted

**The marketplace team owns the next step.** The accepted submission already contains the release and its evidence. Keep its review number for follow-up. Submission history records the review decision and links the currently published PyPI release. For commercial plugins, the team confirms listing visibility and purchase availability separately.

### Free PyPI plugins

1. **You** publish the free package on PyPI, select its exact version and maintain the installation instructions. For a correction or a new version, choose **Use release details again**, update the fields and attach the matching evidence.
2. **The marketplace team** confirms the submitting provider represents the package, then publishes the accepted review. The listing appears in the catalog and on the provider page with a pinned pip command and a price of $0. The vendor account shows **View this release in the store** for the published version.
3. **At handoff**, the team opens the public listing signed out and checks the install command against the accepted version. When you receive the URL, you can share it with customers.

### Commercial plugins

1. **You** have already supplied the tested wheel and sandbox purchase report. Keep the support and setup guides current. If the price, billing period or package changes before launch, tell marketplace support which review is affected and submit the updated details and evidence.
2. **The marketplace team** prepares the listing, verifies the accepted wheel digest, stages that exact file for licensed delivery and registers its supported builds. A catalog page can be visible while purchasing is unavailable.
3. **The marketplace team owns Paddle setup.** For an eligible offer, the team configures the live product, price, checkout and license mapping. Paddle handles billing. The licensing server issues and validates the buyer’s entitlement. A partner offer also requires a selling arrangement Paddle permits. Paddle lists digital marketplaces that enable non-Paddle sellers to sell as prohibited. The team must resolve eligibility before offering partner checkout. [Paddle acceptable use policy](https://www.paddle.com/help/start/intro-to-paddle/what-am-i-not-allowed-to-sell-on-paddle)
4. **At handoff**, the team confirms the public URL, version and whether buyers can purchase. Paid launch requires working production checkout, order fulfillment, licensed wheel delivery and activation. The current store supports sandbox transactions only. Vendors can rehearse with test cards in the configured sandbox. Production integration and verification belong to the marketplace team. [Paddle go-live checklist](https://developer.paddle.com/build/go-live-checklist/)

For a publication update, contact marketplace support from **Submit a plugin release** and quote your review number, product slug and version. For a new commercial product, the sandbox offer must be provisioned *before* the first paid submission so you can generate its purchase report. [Sandbox purchase guide](test-purchase.md)
