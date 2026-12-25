# Build and test an SDK plugin

Start with one action your users need. Make it work on a local fixture before connecting a remote platform. A plugin can use a public Python function, its own CLI, MCP, assistant skills or a combination. Advertise only the interfaces the release actually implements.

## Test a free PyPI plugin

Publish your Python distribution to PyPI. Identify the release by its package name and exact published version. Customers can install and run the free Open Semantics example with these commands.

```sh
python -m pip install open-data-products-semantics==0.1.3
python -m open_data_products_semantics.example wheat
```

The example returns the field `/wheat` and candidate URI `https://example.org/crops/wheat`. To produce submission evidence, [download the SDK ZIP](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/archive/refs/heads/main.zip) and run the following from its extracted directory.

```sh
python examples/vendor-plugin/check.py --pypi open-data-products-semantics==0.1.3 --tests examples/vendor-plugin/tests/test_pypi_semantics.py
```

For your own release, substitute the package, version and tests that exercise your customer workflow. The kit records the PyPI file digest, verifies the installed package and SDK dependency, and runs your tests. Attach the generated `release-evidence.json`. The marketplace fixes the price at zero. Installation uses PyPI directly and skips Paddle and license activation.

## Deliver a commercial plugin from a private build

Build and test in vendor-controlled CI. Supply the installable binary wheel, its SHA-256, the supported Python and platform combinations, and shareable test results. Repository access stays with the vendor. A wheel can contain readable Python files, so inspect the finished archive for proprietary source and build inputs before delivering it. Ship the native modules, public interfaces, resources and license notices needed by customers.

1. Choose a stable plugin ID and CLI root. Register the root in `project.scripts` and register the descriptor under `open_data_products.plugins.v1`. Bundle the package's `plugin.json` in the wheel. Match Python and SDK requirements to the versions you test. [Complete descriptor example](../user/plugin-discovery.md)
2. Implement one capability. Put plugin-specific settings in its workspace namespace. Reuse SDK-selected connections and credential references. Keep credential values out of descriptors, fixtures and reports. [Configuration guide](../user/plugin-configuration.md)
3. Write an ordinary pytest acceptance test that runs the installed interface with a known fixture and checks the actual result. Add one predictable failure. For an agent skill, verify installation in the claimed host and the result of its workflow. For a remote write, test preview, authorization, read-back and retry. For a paid operation, test denial before any side effect and the successful entitled operation.
4. From the extracted SDK directory, run the test kit. Replace paths with your project and SDK candidate. Python 3.12+ is required by the runner. Your plugin's declared Python range is a separate choice.

```sh
python examples/vendor-plugin/check.py --project ../my-plugin --sdk /path/to/sdk.whl
```

The kit creates a clean environment, builds or takes the selected wheel, installs it with dependencies, runs `pip check`, checks SDK discovery and executes the vendor tests. Results are in a new directory under `examples/vendor-plugin/evidence/`. For commercial wheels the default SDK comes from the extracted kit and includes installed-plugin discovery. For submission explicitly select your supported SDK. Use `--test-requirements requirements-test.txt` for vendor test dependencies. The two JUnit XML files are suitable for CI. The kit emits release-evidence.json after every selected contract and workflow test passes. Keep the selected wheel or its immutable download URL alongside the reports.

**Try it with the reference wheel.** From the SDK root, point to the actual wheel for this machine:

```sh
python examples/vendor-plugin/check.py --wheel /path/to/reference.whl --tests examples/vendor-plugin/tests/test_reference_workflow.py
```

The reference executable is `reference-plugin`. Its example tests run `reference-plugin greet Ada` and `reference-plugin setup --json` against the installed wheel. The greeting returns `Hello, Ada!`. This optional example requires access to a compatible reference wheel. Your own commercial wheel can use the kit directly.

Keep your own acceptance tests in your repository and select them with `--tests`. Run separate jobs for the interfaces and platforms you offer. Attach the resulting report and the matching wheel following the [submission guide](submit-to-store.md).
