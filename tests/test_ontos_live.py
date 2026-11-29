"""Opt-in live Ontos round trips using disposable products."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
import yaml

from open_data_products.cli import main


@pytest.mark.parametrize(
    "fixture",
    ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"],
)
def test_live_ontos_agent_roundtrip_and_delete(fixture, tmp_path, capsys):
    if os.environ.get("ODPS_ONTOS_LIVE_WRITE_TEST") != "1":
        pytest.skip("Set ODPS_ONTOS_LIVE_WRITE_TEST=1 for disposable Ontos writes")
    config = os.environ.get("ODPS_ONTOS_CONFIG")
    connection = os.environ.get("ODPS_ONTOS_CONNECTION")
    if not config or not connection:
        pytest.fail(
            "Live Ontos test requires ODPS_ONTOS_CONFIG and ODPS_ONTOS_CONNECTION"
        )

    document = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    details = document["product"]["details"]["en"]
    identity = uuid4().hex
    details["productID"] = "sdk-ontos-live-" + identity
    details["name"] = "SDK Ontos live test " + identity
    source = tmp_path / "source.yaml"
    source.write_text(yaml.safe_dump(document, sort_keys=False))
    prefix = ["databricks", "ontos", "products"]
    options = ["--config", config, "--connection", connection, "--mode", "agent"]

    def invoke(arguments):
        code = main(prefix + arguments + options)
        output = capsys.readouterr()
        try:
            result = json.loads(output.out)
        except ValueError:
            pytest.fail("Ontos command did not produce JSON: " + output.err)
        return code, result

    code, created = invoke(["create", str(source)])
    assert code == 0, "Create for {} failed: {}".format(details["name"], created)
    product_id = created["result"]["id"]
    try:
        retrieved = tmp_path / "retrieved.yaml"
        code, result = invoke(
            ["get", "--id", product_id, "--format", "odps", "--output", str(retrieved)]
        )
        assert code == 0, result
        assert result == document
        document["product"]["details"]["en"]["name"] += " updated"
        retrieved.write_text(yaml.safe_dump(document, sort_keys=False))
        code, result = invoke(["update", "--id", product_id, "--input", str(retrieved)])
        assert code == 0, result
        code, result = invoke(["get", "--id", product_id, "--format", "odps"])
        assert code == 0, result
        assert result == document
    finally:
        code, result = invoke(["delete", "--id", product_id, "--confirm-permanent"])
        assert code == 0, "Cleanup failed for {}: {}".format(product_id, result)


@pytest.mark.parametrize(
    "fixture",
    ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"],
)
def test_live_ontos_linked_contract(fixture, tmp_path, capsys):
    if os.environ.get("ODPS_ONTOS_LIVE_CONTRACT_TEST") != "1":
        pytest.skip(
            "Set ODPS_ONTOS_LIVE_CONTRACT_TEST=1 for disposable contract writes"
        )
    config = os.environ.get("ODPS_ONTOS_CONFIG")
    connection = os.environ.get("ODPS_ONTOS_CONNECTION")
    if not config or not connection:
        pytest.fail(
            "Live Ontos test requires ODPS_ONTOS_CONFIG and ODPS_ONTOS_CONNECTION"
        )

    from open_data_products.integrations._guided_cli import _select
    from open_data_products.integrations.adapter import open_integration

    identity = uuid4().hex
    contract = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "sdk-contract-" + identity,
        "name": "SDK contract test " + identity,
        "version": "1.0.0",
        "status": "draft",
        "schema": [
            {"name": "events", "properties": [{"name": "id", "logicalType": "string"}]}
        ],
    }
    (tmp_path / "contract.yaml").write_text(yaml.safe_dump(contract, sort_keys=False))
    document = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    details = document["product"]["details"]["en"]
    details["productID"] = "sdk-ontos-contract-" + identity
    details["name"] = "SDK Ontos contract test " + identity
    binding = {
        "id": contract["id"],
        "type": "ODCS",
        "contractVersion": "3.1.0",
        "$ref": "contract.yaml",
    }
    document["product"]["contract"] = (
        binding if document["version"] == "4.1" else {"default": binding}
    )
    if document["version"] == "4.2":
        for access in document["product"].get("dataAccess", {}).values():
            if isinstance(access, dict) and "contract" in access:
                access["contract"] = {"$ref": "#/product/contract/default"}
    source = tmp_path / "product.yaml"
    source.write_text(yaml.safe_dump(document, sort_keys=False))
    prefix = ["databricks", "ontos", "products"]
    options = ["--config", config, "--connection", connection, "--mode", "agent"]

    def invoke(arguments):
        code = main(prefix + arguments + options)
        output = capsys.readouterr()
        try:
            result = json.loads(output.out)
        except ValueError:
            pytest.fail("Ontos command did not produce JSON: " + output.err)
        return code, result

    code, created = invoke(["create", str(source), "--with-contract"])
    assert code == 0, "Create for {} failed: {}".format(details["name"], created)
    product_id = created["result"]["id"]
    contract_id = created["contract_id"]
    try:
        code, retrieved = invoke(["get", "--id", product_id, "--format", "odps"])
        assert code == 0, retrieved
        assert retrieved == document
        _, profile = _select(config, connection)
        with open_integration(profile) as adapter:
            assert contract_id in adapter.get_product_contracts(product_id)
            native = adapter.get_product(product_id)
            properties = (
                native.get("customProperties") or native.get("custom_properties") or []
            )
            preserved = next(
                item["value"]
                for item in properties
                if item.get("property") == "odpSourceOdcs31"
            )
            assert json.loads(preserved) == contract
    finally:
        code, result = invoke(["delete", "--id", product_id, "--confirm-permanent"])
        try:
            _, profile = _select(config, connection)
            with open_integration(profile) as adapter:
                adapter._request("DELETE", "data-contracts/" + contract_id)
        except Exception as exc:
            pytest.fail("Contract cleanup failed for {}: {}".format(contract_id, exc))
        assert code == 0, "Product cleanup failed for {}: {}".format(product_id, result)
