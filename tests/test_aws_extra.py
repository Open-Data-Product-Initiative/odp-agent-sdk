"""Installation boundary for the optional AWS integration."""

import subprocess
import sys
from pathlib import Path


def test_base_surfaces_import_without_aws_extra():
    code = '''
import importlib.abc
import sys
class BlockAWS(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "open_data_products_aws" or fullname.startswith("open_data_products_aws."):
            raise ModuleNotFoundError("AWS extension blocked", name="open_data_products_aws")
sys.meta_path.insert(0, BlockAWS())
import open_data_products
from open_data_products.cli import main
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations.aws import AWSDiscovery
try:
    AWSDiscovery(None)
except IntegrationError as exc:
    assert "open-data-products[aws]" in str(exc)
else:
    raise AssertionError("AWS must require the extra")
try:
    AWSDiscovery.from_connection("example")
except IntegrationError as exc:
    assert "open-data-products[aws]" in str(exc)
else:
    raise AssertionError("AWS connection must require the extra")
assert main(["manifest", "--json"]) == 0
'''
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_aws_extra_declares_separate_distribution():
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    metadata = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    assert any(
        requirement.startswith("open-data-products-aws")
        for requirement in metadata["project"]["optional-dependencies"]["aws"]
    )
