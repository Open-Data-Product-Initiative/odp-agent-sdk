# Vendor test kit

[Download the SDK ZIP](https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/archive/refs/heads/main.zip), extract it and open a terminal in its top directory. Use Python 3.12 or later.

**Free PyPI plugin ($0)** — run the kit against a published package name and exact version. The following command tests the installed Open Semantics example.

```sh
python examples/vendor-plugin/check.py --pypi open-data-products-semantics==0.1.3 --tests examples/vendor-plugin/tests/test_pypi_semantics.py
```

**Commercial binary plugin** — test the exact wheel you intend to upload with your own customer workflow tests.

```sh
python examples/vendor-plugin/check.py --wheel /path/to/plugin.whl --tests /path/to/your/tests
```

The kit uses a clean environment for each run. The PyPI path installs the published SDK. The commercial path defaults to the SDK in the extracted archive, which includes installed-plugin discovery. Supply `--sdk` to select a supported SDK wheel or requirement. Each successful run writes `contract.xml`, `workflow.xml` and `release-evidence.json` under a fresh evidence directory.

For paid plugins also run the [sandbox buyer rehearsal](../../docs/vendors/test-purchase.md). See the [submission guide](../../docs/vendors/submit-to-store.md) for the files to attach and the steps after acceptance.

For an SDK extra, include the extra in the quoted PyPI pin. On Python 3.12, this example validates an ODCS contract and exports its JSON Schema using the installed engine.

```sh
python3.12 examples/vendor-plugin/check.py --pypi 'open-data-products[contracts]==0.9.0' --tests examples/vendor-plugin/tests/test_contracts_extra.py
```
