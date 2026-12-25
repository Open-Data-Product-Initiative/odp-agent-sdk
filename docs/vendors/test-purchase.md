# Rehearse the whole purchase without spending money

Use a **priced Paddle sandbox offer**, its sandbox licensing service and a dedicated buyer organization. Paddle test cards exercise checkout without moving money. The buyer needs a mailbox and the plugin's ordinary installation and activation instructions. Vendors running against the store need buyer access only. Store credentials stay with the operator. [Paddle sandbox and test cards](https://developer.paddle.com/sdks/sandbox/)

## Get a rehearsal link

Use the store operator's actual sandbox origin and your own catalog slug. A new vendor currently needs its draft listing, test price, license product, delivery URL and working fulfillment configured once. The store, worker and license service must agree on those identifiers. A webhook or running reconciliation worker must observe completed transactions. The vendor should receive one reusable link.

## Run the ordinary buyer flow

1. Open the sandbox listing, confirm the expected product, version, price and **Test Mode**, then sign into a dedicated organization with purchase rights. Use a single buyer for this run.
2. Choose the normal purchase action. Complete Paddle Checkout with its published test card and a future expiry date. A decline test should leave the organization without a new entitlement.
3. Open the organization account. Verify the new order, one active license for this plugin, the order confirmation PDF, and a Paddle invoice when eligible. Check the shop's own confirmation email. Paddle sandbox redirects some Paddle-generated emails to the seller's account domain.
4. Obtain the exact wheel through the buyer's delivery instructions. In a clean environment install it with dependencies, run setup, retrieve the activation key from the buyer account and enter it at the plugin's secure prompt. Compare a denied paid action before activation with its successful result afterwards. Exercise an actual operation on authorized test data.
5. Save the wheel digest, buyer-test result, order reference suffix, expected and observed operation result, and date. Keep credentials, full receipts, buyer data and activation keys out of the submission. Rehearse retry, product isolation and cancellation separately. Use the agreed test-subscription cleanup process.

## Optional buyer-side checks

The [buyer test utility](../../examples/vendor-plugin/testkit/purchase.py) reads the ordinary store APIs using your buyer session in a temporary browser. It checks that the selected offer explicitly enables sandbox checkout and fulfillment, verifies the new transaction and product license, and opens the order confirmation PDF. You control checkout and activation. Supply one vendor-owned pytest file that exercises the real licensed operation in the installed wheel. Keep this test separate from mock-based CI tests. A passing preflight establishes configuration only.

```sh
python -m pip install playwright pytest packaging
python -m playwright install chromium
python examples/vendor-plugin/testkit/purchase.py --store YOUR_SANDBOX_ORIGIN --slug YOUR_SLUG --preflight
```

For the full run, install the candidate wheel by file path in the same clean Python environment as the utility. If you install it beforehand for the operation probe, also verify separately that the buyer's actual delivery link provides exactly that artifact. Run your denied-operation check before activating anything. Use a dedicated test organization and avoid concurrent orders during this run.

```sh
python examples/vendor-plugin/testkit/purchase.py --store YOUR_SANDBOX_ORIGIN --slug YOUR_SLUG --wheel /path/to/plugin.whl --probe /path/to/test_paid_operation.py --out purchase-run.json
```

The utility checks the installed wheel digest, waits for the normal Buy action, matches the new order, checks for a new active license, and then runs the paid-operation tests after you activate. Store order/entitlement results do not identify whether a webhook or reconciliation delivered the grant. Operators can use their logs to investigate an expected webhook that did not arrive. The buyer-side report does not automate mailbox checks, artifact delivery, actual activation-key entry, invoice eligibility, cancellation or platform-specific assertions. Retain those observations with your CI run. Attach the completed purchase-run.json on the [release submission page](submit-to-store.md).
