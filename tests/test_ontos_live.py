"""Opt-in, read-only live Ontos checks."""

import os

import pytest

from open_data_products.integrations.config import load_integration_config
from open_data_products.integrations.ontos import OntosAdapter


def test_live_ontos_read_only_listing():
    if os.environ.get("ODPS_ONTOS_LIVE_READ_TEST") != "1":
        pytest.skip("Set ODPS_ONTOS_LIVE_READ_TEST=1 for live Ontos reads")
    config, connection = os.environ.get("ODPS_ONTOS_CONFIG"), os.environ.get(
        "ODPS_ONTOS_CONNECTION"
    )
    if not config or not connection:
        pytest.fail("Set ODPS_ONTOS_CONFIG and ODPS_ONTOS_CONNECTION")
    profile = load_integration_config(config).select(connection)
    with OntosAdapter(profile) as adapter:
        assert isinstance(adapter.list_products(), list)
        assert isinstance(
            adapter.list_products_odpc()["catalog"]["productReferences"], list
        )
