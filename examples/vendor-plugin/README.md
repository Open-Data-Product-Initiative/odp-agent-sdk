# Vendor test kit

Get the kit with Python 3.12+ and Git installed.

```sh
git clone https://github.com/Open-Data-Product-Initiative/odp-agent-sdk.git
cd odp-agent-sdk
python examples/vendor-plugin/check.py --help
```

Run the following workflows from that checkout. The runner uses a clean environment and a pinned SDK. Supply `--sdk` to test a different SDK candidate.

- **Open extension** — use `--source`, `--commit`, `--distribution` and `--tests`. The [Open Semantics walkthrough](../../docs/vendors/build-and-test.md) includes a runnable example.
- **Commercial plugin** — use `--project` to build your own wheel or `--wheel` and `--tests` to test the exact release file. The optional reference tests demonstrate assertions against an installed plugin’s CLI.
- **Paid workflow** — run the separate [sandbox buyer rehearsal](../../docs/vendors/test-purchase.md) and save its redacted purchase report.

Each successful run writes `contract.xml`, `workflow.xml` and `release-evidence.json` in a fresh evidence directory. The [submission guide](../../docs/vendors/submit-to-store.md) explains which files to attach for each release type. Extend the workflow tests in your own project.
