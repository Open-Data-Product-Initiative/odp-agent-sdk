"""Installation boundary for the optional Jira integration."""

import subprocess
import sys


def test_base_surfaces_import_without_jira_extra():
    code = """
import importlib.abc
import sys
class BlockJira(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_jira" or fullname.startswith("open_data_products_jira."):
            raise ModuleNotFoundError("No module named 'open_data_products_jira'", name="open_data_products_jira")
sys.meta_path.insert(0, BlockJira())
import open_data_products
from open_data_products.cli import main
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations.jira import JiraCloudAdapter
try:
    JiraCloudAdapter(None)
except IntegrationError as exc:
    assert "open-data-products[jira]" in str(exc)
else:
    raise AssertionError("Jira must require the extra")
assert main(["manifest", "--json"]) == 0
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_jira_extra_declares_separate_distribution():
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    from pathlib import Path

    metadata = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    assert any(
        requirement.startswith("open-data-products-jira")
        for requirement in metadata["project"]["optional-dependencies"]["jira"]
    )


def test_jira_extra_pins_read_only_distribution_version():
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    from pathlib import Path

    sdk = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    jira = tomllib.loads(
        Path("packages/jira/pyproject.toml").read_text(encoding="utf-8")
    )
    assert sdk["project"]["optional-dependencies"]["jira"] == [
        "open-data-products-jira==" + jira["project"]["version"]
    ]
    assert jira["project"]["version"] != "0.9.0"
