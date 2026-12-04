"""Opt-in Databricks workspace tests; write tests create disposable objects."""

import os

import pytest

from open_data_products import DatabricksMarketplaceAdapter, UnityCatalogAdapter
from open_data_products.integrations.config import (
    IntegrationError,
    load_integration_config,
)


def _profile(env_name):
    config = os.environ.get("ODPS_DATABRICKS_LIVE_CONFIG")
    name = os.environ.get(env_name)
    if not config or not name:
        pytest.skip("Set ODPS_DATABRICKS_LIVE_CONFIG and " + env_name)
    return load_integration_config(config).select(name)


def test_live_unity_read_and_pagination():
    profile = _profile("ODPS_DATABRICKS_LIVE_READ_CONNECTION")
    with UnityCatalogAdapter(profile) as adapter:
        first = adapter.list_catalogs(size=1)
        assert len(first["items"]) <= 1
        if first["next_page_token"]:
            second = adapter.list_catalogs(size=1, token=first["next_page_token"])
            assert len(second["items"]) <= 1


def test_live_marketplace_consumer_read_and_pagination():
    profile = _profile("ODPS_DATABRICKS_LIVE_READ_CONNECTION")
    with DatabricksMarketplaceAdapter(profile) as adapter:
        first = adapter.list_listings(scope="consumer", size=2)
        assert len(first["items"]) <= 2
        if first["items"]:
            listing = adapter.get_listing(first["items"][0]["id"], scope="consumer")
            assert listing["listing"]["id"] == first["items"][0]["id"]
        if first["next_page_token"]:
            second = adapter.list_listings(
                scope="consumer", size=2, token=first["next_page_token"]
            )
            assert len(second["items"]) <= 2
            assert first["next_page_token"] != second["next_page_token"]


def test_live_marketplace_provider_read():
    if os.environ.get("ODPS_DATABRICKS_LIVE_PROVIDER_TEST") != "1":
        pytest.skip("Set ODPS_DATABRICKS_LIVE_PROVIDER_TEST=1")
    profile = _profile("ODPS_DATABRICKS_LIVE_READ_CONNECTION")
    with DatabricksMarketplaceAdapter(profile) as adapter:
        result = adapter.list_listings(scope="provider", size=1)
        assert len(result["items"]) <= 1
