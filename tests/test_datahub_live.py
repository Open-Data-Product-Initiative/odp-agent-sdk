"""Optional read-only checks against a user-supplied DataHub profile."""

import os

import pytest

from open_data_products import load_integration_config, open_integration


def test_datahub_live_read():
    config = os.environ.get("ODPS_DATAHUB_LIVE_CONFIG")
    connection = os.environ.get("ODPS_DATAHUB_LIVE_CONNECTION")
    if not config:
        pytest.skip("Set ODPS_DATAHUB_LIVE_CONFIG to enable live DataHub reads")
    profile = load_integration_config(config).select(connection)
    if profile.platform != "datahub":
        pytest.fail("Selected live profile is not DataHub")
    with open_integration(profile) as adapter:
        assert adapter.check_connection()["status"] == "connected"
        page = adapter.list_products_page(limit=1)
        assert isinstance(page["products"], list)
