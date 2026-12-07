"""Installation boundary for the OpenMetadata integration."""

import subprocess
import sys
from pathlib import Path


def test_base_and_datahub_import_without_openmetadata_extra():
    code = """
import importlib.abc
import sys
class BlockOpenMetadata(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_openmetadata" or fullname.startswith("open_data_products_openmetadata."):
            raise ModuleNotFoundError("OpenMetadata extension blocked", name="open_data_products_openmetadata")
sys.meta_path.insert(0, BlockOpenMetadata())
import open_data_products
from open_data_products.cli import main
from open_data_products.integrations import DataHubAdapter, OpenMetadataAdapter
from open_data_products.integrations.config import IntegrationError
try:
    OpenMetadataAdapter(None)
except IntegrationError as exc:
    assert "open-data-products[openmetadata]" in str(exc)
else:
    raise AssertionError("OpenMetadata must require the extra")
assert main(["manifest", "--json"]) == 0
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_openmetadata_extra_declares_separate_distribution():
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    metadata = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    assert any(
        requirement.startswith("open-data-products-openmetadata")
        for requirement in metadata["project"]["optional-dependencies"]["openmetadata"]
    )


def test_openmetadata_workflows_live_in_extension():
    for name in (
        "create",
        "update",
        "delete",
        "domains",
        "contracts",
        "_comparison",
        "_odpc_catalog",
    ):
        base = Path("open_data_products/integrations") / (name + ".py")
        extension = Path(
            "packages/openmetadata/src/open_data_products_openmetadata"
        ) / (name + ".py")
        assert extension.exists(), name
        assert len(base.read_bytes()) < 2000, name
    adapter_bridge = Path("open_data_products/integrations/openmetadata.py").read_text()
    assert "class _DateStringDumper" not in adapter_bridge
    assert "def normalize_openmetadata_updated_dates" not in adapter_bridge
    assert (
        "adapter.review_domain_create"
        not in Path("open_data_products/integrations/cli.py").read_text()
    )
    assert (
        "adapter.review_create"
        not in Path("open_data_products/integrations/_guided_cli.py").read_text()
    )
    assert Path(
        "packages/openmetadata/src/open_data_products_openmetadata/cli.py"
    ).exists()


def test_shared_contract_helpers_work_without_openmetadata():
    code = """
import importlib.abc
import importlib.util
import sys
class BlockOpenMetadata(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_openmetadata" or fullname.startswith("open_data_products_openmetadata."):
            raise ModuleNotFoundError("blocked", name="open_data_products_openmetadata")
sys.meta_path.insert(0, BlockOpenMetadata())
from open_data_products.integrations._source import _load_unambiguous_yaml, _resolve_product_contract
from open_data_products.integrations.datahub import DataHubAdapter
from open_data_products.integrations._datahub_write import _load_unambiguous_yaml as datahub_load
assert datahub_load is _load_unambiguous_yaml
assert _load_unambiguous_yaml("name: test") == {"name": "test"}
assert _resolve_product_contract({}, None) is None
assert DataHubAdapter
exec("from open_data_products import *")
exec("from open_data_products.integrations import *")
assert not any(name.startswith("open_data_products_openmetadata") for name in sys.modules)
if importlib.util.find_spec("open_data_products_aws"):
    import open_data_products_aws._aws_mapping
if importlib.util.find_spec("open_data_products_databricks"):
    import open_data_products_databricks._ontos_cli
    import open_data_products_databricks._ontos_comparison
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
