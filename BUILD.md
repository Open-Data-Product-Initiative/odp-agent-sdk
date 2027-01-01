# Build and verify the SDK distributions

Use Python 3.12 or newer and a clean checkout. The publication set consists of the base SDK and the AWS, Databricks, Jira and OpenMetadata adapters. Each adapter has its own wheel and source distribution. Open Semantics and vendor plugins have independent release processes.

## Build locally

In an activated virtual environment, run these commands from the repository root. Use a fresh output directory for each rehearsal.

```sh
python -m pip install build 'readme-renderer[md]' twine
python -m build --outdir dist .
for adapter in aws databricks jira openmetadata; do
  python -m build --outdir "$PWD/dist" "packages/$adapter"
done
python -m twine check --strict dist/*
```

The default build produces each wheel from its source distribution. In a second, clean environment, install the base wheel and run the README’s Confirmed Orders example outside the checkout. Then install the adapters from the same build and run `python -m pip check`. The [release plan](docs/releases/1.0-readiness.md) covers installed vendor plugins and licensing.

## Before publication

Verify that the SDK version, adapter versions and SDK extra pins agree. For a release candidate or final version, update the README’s development status and pin documentation links to the matching Git tag. Inspect the wheel’s Markdown long description and the files in all ten distributions. Run the full suite and the supported-platform CI matrix on the revision selected for release.

The repository has separate trusted-publishing workflows for TestPyPI and PyPI. Building, installing local wheels and running tests are sufficient for a local rehearsal. Publication is a separate release decision.
