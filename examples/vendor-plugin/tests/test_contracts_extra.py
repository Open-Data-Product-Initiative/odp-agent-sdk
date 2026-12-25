"""Exercise the published SDK contracts extra against a local contract."""

from importlib.metadata import version
import json
import subprocess

from open_data_products import validate_contract


def test_validate_and_export_contract(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(
        """apiVersion: v3.1.0
kind: DataContract
id: 3f369373-f4af-461b-93f0-3f137de3596a
name: Orders
version: 1.0.0
status: active
schema:
  - name: orders
    physicalType: table
    properties:
      - name: order_id
        logicalType: string
        required: true
""",
        encoding="utf-8",
    )
    assert version("datacontract-cli")
    validation = validate_contract(str(contract))
    assert validation.passed, [f.message for f in validation.findings]
    content = subprocess.check_output(
        ["datacontract", "export", "jsonschema", str(contract)], text=True
    )
    assert "order_id" in json.dumps(json.loads(content))
