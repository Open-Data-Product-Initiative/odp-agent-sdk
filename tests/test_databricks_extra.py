"""Distribution boundary for the Databricks integration."""

from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


def test_databricks_extra_installs_separate_integration():
    metadata = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    distribution = tomllib.loads(
        Path("packages/databricks/pyproject.toml").read_text(encoding="utf-8")
    )
    import open_data_products

    version = distribution["project"]["version"]
    assert version == open_data_products.__version__
    assert (
        "open-data-products-databricks==" + version
        in metadata["project"]["optional-dependencies"]["databricks"]
    )


def test_sdk_alone_does_not_count_as_integration(monkeypatch):
    from open_data_products import _optional_extensions as extensions

    monkeypatch.setattr(
        extensions,
        "_distribution_version",
        lambda name: "0.60.0" if name == "databricks-sdk" else None,
    )
    result = next(x for x in extensions.extension_status() if x["name"] == "databricks")
    assert result["status"] == "not detected"
