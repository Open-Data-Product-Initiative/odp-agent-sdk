# Build and test an SDK plugin

Start with one action your users need. Make it work on a local fixture before connecting a remote platform. A plugin can use a public Python function, its own CLI, MCP, assistant skills or a combination. Advertise only the interfaces the release actually implements.

## Submit from an open-source repository

For an open-source SDK extension, submit its public repository and the full commit you tested. A release tag can help customers find that revision. Give users the source install command, identify the license, and run the same command and one real workflow in a clean environment in CI. Record the tested commit, SDK revision and result. Store submission for an open-source extension has no build or wheel-upload step. A Python installer may produce a wheel locally while installing the source. The vendor supplies the tested revision.

## Try the public Open Semantics example

From a clean Python 3.12+ environment, install the published extension and run its local example.

```sh
python -m pip install open-data-products-semantics
python -m open_data_products_semantics.example wheat
```

The result contains the field `/wheat` and the candidate URI `https://example.org/crops/wheat`. To produce submission evidence from a specific source release, run the following from the SDK checkout. The pinned example uses the extension’s own tests for wheat, barley and unknown fields.

```sh
git clone https://github.com/Open-Data-Product-Initiative/open-semantics.git ../open-semantics
git -C ../open-semantics checkout --detach 90d10d1b0959d5cb196a63de2dfbf9928969e7e6
python examples/vendor-plugin/check.py \
  --source https://github.com/Open-Data-Product-Initiative/open-semantics.git \
  --commit 90d10d1b0959d5cb196a63de2dfbf9928969e7e6 \
  --distribution open-data-products-semantics \
  --tests ../open-semantics/tests/test_example.py
```

For your own release, substitute your repository, full commit, distribution and workflow tests. The kit checks the installed distribution’s Git provenance, its SDK dependency and the workflow results. Attach the resulting `release-evidence.json` on the marketplace submission page.

## Deliver a commercial plugin from a private build

Build and test in vendor-controlled CI. Supply the installable binary wheel, its SHA-256, the supported Python and platform combinations, and shareable test results. Repository access stays with the vendor. A wheel can contain readable Python files, so inspect the finished archive for proprietary source and build inputs before delivering it. Ship the native modules, public interfaces, resources and license notices needed by customers.

1. Choose a stable plugin ID and CLI root. Register the root in `project.scripts` and register the descriptor under `open_data_products.plugins.v1`. Bundle the package's `plugin.json` in the wheel. Match Python and SDK requirements to the versions you test. [Complete descriptor example](../user/plugin-discovery.md)
2. Implement one capability. Put plugin-specific settings in its workspace namespace. Reuse SDK-selected connections and credential references. Keep credential values out of descriptors, fixtures and reports. [Configuration guide](../user/plugin-configuration.md)
3. Write an ordinary pytest acceptance test that runs the installed interface with a known fixture and checks the actual result. Add one predictable failure. For an agent skill, verify installation in the claimed host and the result of its workflow. For a remote write, test preview, authorization, read-back and retry. For a paid operation, test denial before any side effect and the successful entitled operation.
4. From this SDK checkout, run the test kit. Replace paths with your project and SDK candidate. Python 3.12+ is required by the runner. Your plugin's declared Python range is a separate choice.

```sh
python examples/vendor-plugin/check.py --project ../my-plugin --sdk /path/to/sdk.whl
```

The kit creates a clean environment, builds or takes the selected wheel, installs it with dependencies, runs `pip check`, checks SDK discovery and executes the vendor tests. Results are in a new directory under `examples/vendor-plugin/evidence/`. The default SDK is a pinned public development revision with discovery support. For submission explicitly select your supported SDK. Use `--test-requirements requirements-test.txt` for vendor test dependencies. The two JUnit XML files are suitable for CI. The kit emits release-evidence.json after every selected contract and workflow test passes. Keep the selected wheel or its immutable download URL alongside the reports.

**Try it with the reference wheel.** From the SDK root, point to the actual wheel for this machine:

```sh
python examples/vendor-plugin/check.py --wheel /path/to/reference.whl --tests examples/vendor-plugin/tests/test_reference_workflow.py
```

The reference executable is `reference-plugin`. Its example tests run `reference-plugin greet Ada` and `reference-plugin setup --json` against the installed wheel. The greeting returns `Hello, Ada!`. This optional example requires access to a compatible reference wheel. Your own commercial wheel can use the kit directly.

Keep your own acceptance tests in your repository and select them with `--tests`. Run separate jobs for the interfaces and platforms you offer. Attach the resulting report and the matching wheel following the [submission guide](submit-to-store.md).
