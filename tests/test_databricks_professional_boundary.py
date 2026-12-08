"""Databricks reads remain available without professional write workflows."""

import argparse
import builtins

import pytest

from open_data_products.integrations.config import IntegrationError
from open_data_products_databricks.ontos import OntosAdapter
from open_data_products_databricks import _ontos_cli


def test_base_transport_rejects_writes_before_authentication():
    adapter = object.__new__(OntosAdapter)
    adapter._closed = False
    with pytest.raises(IntegrationError, match="unavailable"):
        adapter._request("POST", "data-products", {})


def test_base_cli_offers_reads_without_professional(monkeypatch):
    original = builtins.__import__

    def import_without_plugin(name, *args, **kwargs):
        if name.startswith("professional_databricks"):
            raise ModuleNotFoundError("No plugin", name="professional_databricks")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_plugin)
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="command", required=True)
    _ontos_cli.add_ontos_parser(actions)
    args = parser.parse_args(["databricks", "ontos", "products", "list"])
    assert args.ontos_action == "list"
    with pytest.raises(SystemExit):
        parser.parse_args(["databricks", "ontos", "products", "delete", "--id", "1"])


def test_base_adapter_does_not_expose_write_methods():
    for name in (
        "create_product",
        "update_product",
        "delete_product",
        "import_odcs",
        "create_product_version",
    ):
        assert not hasattr(OntosAdapter, name)


def test_read_package_exposes_professional_api_version():
    import open_data_products_databricks

    assert open_data_products_databricks.PROFESSIONAL_ONTOS_API == 1


def test_sdk_never_imports_professional_package(monkeypatch):
    import argparse
    import builtins
    from open_data_products_databricks import _ontos_cli

    original = builtins.__import__

    def reject_plugin(name, *args, **kwargs):
        if name.startswith("professional_databricks"):
            pytest.fail("SDK attempted to import a plugin")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_plugin)
    parser = argparse.ArgumentParser()
    _ontos_cli.add_ontos_parser(parser.add_subparsers(dest="command", required=True))
    assert (
        parser.parse_args(["databricks", "ontos", "products", "list"]).ontos_action
        == "list"
    )
