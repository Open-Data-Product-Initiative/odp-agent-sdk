"""Opt-in MCP round trips against a disposable Ontos test workspace."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
import yaml

from open_data_products.mcp.server import handle


def _call(name, **args):
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        }
    )["result"]
    data = json.loads(response["content"][0]["text"])
    assert not response.get("isError"), data
    return data


@pytest.mark.parametrize(
    "fixture", ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"]
)
def test_live_mcp_ontos_linked_contract_roundtrip(fixture, tmp_path):
    if os.environ.get("ODPS_ONTOS_LIVE_CONTRACT_TEST") != "1":
        pytest.skip("Set ODPS_ONTOS_LIVE_CONTRACT_TEST=1 for disposable Ontos writes")
    config, connection = (
        os.environ.get("ODPS_ONTOS_CONFIG"),
        os.environ.get("ODPS_ONTOS_CONNECTION"),
    )
    if not config or not connection:
        pytest.fail("Set ODPS_ONTOS_CONFIG and ODPS_ONTOS_CONNECTION")

    from open_data_products.integrations._guided_cli import _select
    from open_data_products.integrations.adapter import open_integration

    identity = uuid4().hex
    contract = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "sdk-mcp-contract-" + identity,
        "name": "SDK MCP contract test " + identity,
        "version": "1.0.0",
        "status": "draft",
        "schema": [
            {"name": "events", "properties": [{"name": "id", "logicalType": "string"}]}
        ],
    }
    (tmp_path / "contract.yaml").write_text(yaml.safe_dump(contract, sort_keys=False))
    document = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    details = document["product"]["details"]["en"]
    details["productID"] = "sdk-mcp-ontos-" + identity
    details["name"] = "SDK MCP Ontos test " + identity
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
    base = {"config": config, "connection": connection}
    create = dict(base, action="create", input=str(source), with_contract=True)
    review = _call("catalog_review", **create)
    created = _call(
        "catalog_apply",
        **create,
        reviewed_sha256=review["review_sha256"],
        approved=True,
    )
    product_id, contract_id = created["product_id"], created["contract_id"]
    try:
        links = _call("catalog_get_contracts", **base, product_id=product_id)
        assert contract_id in links["contract_ids"]
        output = tmp_path / "retrieved.yaml"
        _call(
            "catalog_export",
            **base,
            product_id=product_id,
            output=str(output),
            approved=True,
        )
        assert yaml.safe_load(output.read_text()) == document
        document["product"]["details"]["en"]["name"] += " updated"
        output.write_text(yaml.safe_dump(document, sort_keys=False))
        update = dict(base, action="update", product_id=product_id, input=str(output))
        review = _call("catalog_review", **update)
        _call(
            "catalog_apply",
            **update,
            reviewed_sha256=review["review_sha256"],
            approved=True,
        )
        _call(
            "catalog_export",
            **base,
            product_id=product_id,
            output=str(tmp_path / "updated.yaml"),
            approved=True,
        )
        assert yaml.safe_load((tmp_path / "updated.yaml").read_text()) == document
        links = _call("catalog_get_contracts", **base, product_id=product_id)
        assert contract_id in links["contract_ids"]
        _, profile = _select(config, connection)
        with open_integration(profile) as adapter:
            native = adapter.get_product(product_id)
            props = (
                native.get("customProperties") or native.get("custom_properties") or []
            )
            saved = next(
                p["value"] for p in props if p.get("property") == "odpSourceOdcs31"
            )
            assert json.loads(saved) == contract
    finally:
        try:
            review = _call(
                "catalog_review", **base, action="delete", product_id=product_id
            )
            _call(
                "catalog_delete",
                **base,
                product_id=product_id,
                reviewed_sha256=review["review_sha256"],
                approved=True,
                confirm_permanent=True,
            )
        finally:
            _, profile = _select(config, connection)
            with open_integration(profile) as adapter:
                adapter._request("DELETE", "data-contracts/" + contract_id)
