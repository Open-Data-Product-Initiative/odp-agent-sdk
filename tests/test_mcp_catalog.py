"""End-to-end MCP catalog workflows with isolated platform adapters."""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from open_data_products.mcp.server import handle

PRODUCT_ID = "034d89aa-4291-47fd-945c-f1b485b381ca"
PRODUCT_ID_2 = "034d89aa-4291-47fd-945c-f1b485b381cb"


def call(name, **args):
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        }
    )["result"]
    return result, json.loads(result["content"][0]["text"])


@pytest.fixture
def ontos(monkeypatch):
    from open_data_products.mcp import _catalog

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    state = {"products": {}, "writes": []}

    class Adapter:
        def __init__(self, profile):
            self.profile = profile

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return list(state["products"].values())

        def list_products_odpc(self):
            if state.get("invalid_catalog"):
                return {"catalog": {"productReferences": "invalid"}}
            return {
                "catalog": {
                    "productReferences": [
                        {"id": item["id"], "name": {"en": item["name"]}}
                        for item in state["products"].values()
                    ]
                }
            }

        def search_products_odpc(self, query, **kwargs):
            result = self.list_products_odpc()
            result["catalog"]["metadata"] = {
                "x-source": {"nextOffset": 20, "searchScope": "Index may lag"}
            }
            return result

        def get_product(self, ident):
            return deepcopy(state["products"][ident])

        def list_product_versions(self, ident):
            return [
                {"id": product["id"], "version": product.get("version")}
                for product in state["products"].values()
            ]

        def compare_product(self, source, product_id):
            return {
                "source_validation": {"valid": True},
                "fields": [
                    {
                        "path": "/product/name",
                        "status": "changed",
                        "source_value": "private text",
                        "platform_value": "old private text",
                    }
                ],
            }

        def create_product(self, payload):
            state["writes"].append("create")
            ident = (
                payload["id"]
                if payload.get("parent_product_id")
                else PRODUCT_ID if not state["products"] else PRODUCT_ID_2
            )
            result = dict(deepcopy(payload), id=ident)
            state["products"][ident] = result
            return deepcopy(result)

        def update_product(self, ident, payload):
            state["writes"].append("update")
            state["products"][ident] = deepcopy(payload)
            return deepcopy(payload)

        def import_odcs(self, document):
            state["writes"].append("contract")
            return "034d89aa-4291-47fd-945c-f1b485b381cb"

        def get_product_contracts(self, ident):
            return [
                port["contract_id"]
                for port in state["products"][ident].get("output_ports", [])
            ]

        def delete_product(self, ident):
            state["writes"].append("delete")
            del state["products"][ident]

    monkeypatch.setattr(_catalog, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_catalog, "open_integration", Adapter)
    return state, profile


def test_mcp_ontos_review_create_export_edit_update_delete(ontos, tmp_path):
    state, _ = ontos
    source = tmp_path / "product.yaml"
    fixture = (
        Path(__file__).parent
        / "fixtures/openmetadata_banking_poc/products/odps_product_product-holdings.yaml"
    )
    source.write_text(fixture.read_text())
    base = {"action": "create", "input": str(source)}
    envelope, review = call("catalog_review", **base)
    assert not envelope.get("isError") and review["write_enabled"] is True
    assert state["writes"] == [] and str(source) not in json.dumps(review)
    envelope, result = call(
        "catalog_apply", **base, reviewed_sha256=review["review_sha256"], approved=True
    )
    assert not envelope.get("isError") and result["product_id"] == PRODUCT_ID
    assert state["writes"] == ["create"]
    _, listed = call("catalog_list")
    assert listed["count"] == 1 and listed["products"][0]["id"] == PRODUCT_ID
    _, found = call("catalog_search", query="holdings")
    assert found["count"] == 1
    assert found["provenance"]["nextOffset"] == 20
    assert "may lag" in found["provenance"]["searchScope"]
    _, got = call("catalog_get", product_id=PRODUCT_ID)
    assert (
        got["product"]["id"] == PRODUCT_ID and "customProperties" not in got["product"]
    )
    _, comparison = call("catalog_compare", product_id=PRODUCT_ID, input=str(source))
    assert comparison["fields"][0]["status"] == "changed"
    assert "private text" not in json.dumps(comparison)
    output = tmp_path / "retrieved.yaml"
    envelope, result = call(
        "catalog_export", product_id=PRODUCT_ID, output=str(output), approved=True
    )
    assert not envelope.get("isError") and result["output_id"] == output.name
    assert output.is_file() and Path(str(output) + ".baseline.json").is_file()
    before = yaml.safe_load(output.read_text())
    after = deepcopy(before)
    after["product"]["details"]["en"]["name"] = "Updated holdings"
    output.write_text(yaml.safe_dump(after, sort_keys=False))
    args = {"action": "update", "product_id": PRODUCT_ID, "input": str(output)}
    _, review = call("catalog_review", **args)
    envelope, result = call(
        "catalog_apply", **args, reviewed_sha256=review["review_sha256"], approved=True
    )
    assert not envelope.get("isError") and result["status"] == "verified"
    from open_data_products.integrations._ontos_mapping import restore_odps

    assert restore_odps(state["products"][PRODUCT_ID]) == after
    _, review = call("catalog_review", action="delete", product_id=PRODUCT_ID)
    envelope, _ = call(
        "catalog_delete",
        product_id=PRODUCT_ID,
        reviewed_sha256=review["review_sha256"],
        approved=True,
        confirm_permanent=False,
    )
    assert envelope["isError"] is True and PRODUCT_ID in state["products"]
    envelope, result = call(
        "catalog_delete",
        product_id=PRODUCT_ID,
        reviewed_sha256=review["review_sha256"],
        approved=True,
        confirm_permanent=True,
    )
    assert not envelope.get("isError") and result["status"] == "delete_requested"
    assert state["writes"] == ["create", "update", "delete"]


def test_mcp_ontos_requires_approval_current_digest_and_baseline(ontos, tmp_path):
    state, _ = ontos
    source = tmp_path / "product.yaml"
    source.write_text(
        (
            Path(__file__).parent
            / "fixtures/openmetadata_banking_poc/products/odps_product_product-holdings.yaml"
        ).read_text()
    )
    args = {"action": "create", "input": str(source)}
    _, review = call("catalog_review", **args)
    for additional in (
        {"approved": False, "reviewed_sha256": review["review_sha256"]},
        {"approved": True, "reviewed_sha256": "wrong"},
    ):
        envelope, _ = call("catalog_apply", **args, **additional)
        assert envelope["isError"] is True and not state["writes"]
    assert not call(
        "catalog_apply", **args, reviewed_sha256=review["review_sha256"], approved=True
    )[0].get("isError")
    output = tmp_path / "source.yaml"
    assert not call(
        "catalog_export", product_id=PRODUCT_ID, output=str(output), approved=True
    )[0].get("isError")
    state["products"][PRODUCT_ID]["name"] = "changed remotely"
    envelope, error = call(
        "catalog_review", action="update", product_id=PRODUCT_ID, input=str(output)
    )
    assert envelope["isError"] is True and "changed since retrieval" in error["message"]
    assert state["writes"] == ["create"]


def test_mcp_catalog_export_never_overwrites_and_requires_approval(ontos, tmp_path):
    target = tmp_path / "catalog.yaml"
    target.write_text("keep")
    envelope, _ = call(
        "catalog_export", output=str(target), format="odpc", approved=False
    )
    assert envelope["isError"] is True and target.read_text() == "keep"
    envelope, _ = call(
        "catalog_export", output=str(target), format="odpc", approved=True
    )
    assert envelope["isError"] is True and target.read_text() == "keep"


def test_mcp_tool_listing_includes_read_and_destructive_annotations():
    result = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]
    tools = {tool["name"]: tool for tool in result["tools"]}
    assert tools["catalog_list"]["annotations"]["readOnlyHint"] is True
    assert tools["catalog_apply"]["annotations"]["readOnlyHint"] is False
    assert tools["catalog_delete"]["annotations"]["destructiveHint"] is True


@pytest.fixture
def openmetadata(monkeypatch):
    from open_data_products.mcp import _catalog

    profile = SimpleNamespace(
        platform="openmetadata",
        name="om",
        base_url="https://om.example.test",
        read_only=False,
    )
    state = {
        "writes": [],
        "outcome": "created",
        "verification": "not_found_by_id",
        "comparison": {"name": "matched"},
    }

    class Result:
        def __init__(self, **values):
            self.values = values
            self.__dict__.update(values)

        def to_dict(self):
            return self.values

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products_odpc(self):
            return {
                "catalog": {
                    "productReferences": [{"id": PRODUCT_ID, "name": {"en": "Orders"}}]
                }
            }

        def search_products_odpc(self, query, **kwargs):
            return self.list_products_odpc()

        def get_product(self, ident):
            if state.get("invalid_product"):
                return SimpleNamespace(data="invalid")
            return SimpleNamespace(
                data={"id": ident, "name": "Orders", "secret_body": "do not return"}
            )

        def export_odps(self, ident):
            return SimpleNamespace(
                data="version: '4.1'\n",
                validation=SimpleNamespace(
                    valid=not state.get("invalid_export", False)
                ),
            )

        def compare_product(self, source, product_id, domain):
            return Result(
                fields=[
                    {
                        "path": "/name",
                        "source_value": "secret",
                        "platform_value": "secret",
                        "status": "changed",
                    }
                ],
                source_validation={"valid": True},
            )

        def review_create(self, source, **kwargs):
            if state.get("review_error"):
                raise OSError("sensitive source path")
            product_id = (yaml.safe_load(source) or {}).get("id", "orders")
            return Result(
                review_sha256="create-digest",
                executable=not state.get("incompatible", False),
                product_id=product_id,
            )

        def find_create_candidates(self, source, **kwargs):
            return state.get("candidates", {"complete": True, "candidates": []})

        def create_product(self, source, **kwargs):
            assert kwargs["reviewed_sha256"] == "create-digest"
            state["writes"].append("create")
            if state.get("write_error"):
                raise OSError("connection lost")
            return Result(status=state["outcome"], product_id=PRODUCT_ID)

        def review_update(self, ident, **kwargs):
            return Result(review_sha256="update-digest", write_enabled=True)

        def update_product(self, ident, **kwargs):
            assert kwargs["reviewed_sha256"] == "update-digest"
            state["writes"].append("update")
            return Result(status="update_accepted", comparison=state["comparison"])

        def review_delete(self, ident):
            return Result(review_sha256="delete-digest", write_enabled=True)

        def get_contract_for_product(self, ident):
            if state.get("invalid_contract"):
                return "invalid"
            return {
                "id": "contract-id",
                "name": "Orders",
                "schema": [{"secret": "full contract body"}],
            }

        def review_contract_import(self, source, **kwargs):
            return Result(review_sha256="contract-digest", executable=True)

        def import_contract(self, source, **kwargs):
            assert kwargs["reviewed_sha256"] == "contract-digest"
            state["writes"].append("contract")
            return Result(status=state["outcome"], contract_id="contract-id")

        def get_preserved_contract_source(self, ident):
            return {
                "yaml": "kind: DataContract\n",
                "sha256": "digest",
                "version": "3.1.0",
            }

        def delete_product(self, ident, **kwargs):
            assert (
                kwargs["reviewed_sha256"] == "delete-digest"
                and kwargs["confirm_permanent"]
            )
            state["writes"].append("delete")
            return Result(status="delete_accepted", verification=state["verification"])

    monkeypatch.setattr(_catalog, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_catalog, "open_integration", Adapter)
    return state, profile


def test_mcp_openmetadata_read_and_reviewed_write_flow(openmetadata, tmp_path):
    state, _ = openmetadata
    source = tmp_path / "product.yaml"
    source.write_text("version: '4.1'\n")
    _, listing = call("catalog_list")
    assert listing["products"][0]["id"] == PRODUCT_ID
    _, product = call("catalog_get", product_id=PRODUCT_ID)
    assert (
        product["product"]["name"] == "Orders"
        and "secret_body" not in product["product"]
    )
    _, compared = call(
        "catalog_compare", product_id=PRODUCT_ID, input=str(source), domain="Banking"
    )
    assert "secret" not in json.dumps(compared)
    target = tmp_path / "retrieved.yaml"
    assert not call(
        "catalog_export", product_id=PRODUCT_ID, output=str(target), approved=True
    )[0].get("isError")
    assert target.read_text() == "version: '4.1'\n"
    create = {"action": "create", "input": str(source), "domain": "Banking"}
    _, review = call("catalog_review", **create)
    assert not call(
        "catalog_apply",
        **create,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )[0].get("isError")
    update = {"action": "update", "input": str(source), "product_id": PRODUCT_ID}
    _, review = call("catalog_review", **update)
    assert not call(
        "catalog_apply",
        **update,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )[0].get("isError")
    _, review = call("catalog_review", action="delete", product_id=PRODUCT_ID)
    assert not call(
        "catalog_delete",
        product_id=PRODUCT_ID,
        approved=True,
        confirm_permanent=True,
        reviewed_sha256=review["review_sha256"],
    )[0].get("isError")
    assert state["writes"] == ["create", "update", "delete"]


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
def test_mcp_openmetadata_marks_unverified_writes_as_errors(
    openmetadata, tmp_path, operation
):
    state, _ = openmetadata
    source = tmp_path / "product.yaml"
    source.write_text("version: '4.1'\n")
    state.update(
        outcome="created_unverified",
        verification="unverified",
        comparison={"name": "unverified"},
    )
    if operation == "delete":
        result, payload = call(
            "catalog_delete",
            product_id=PRODUCT_ID,
            approved=True,
            confirm_permanent=True,
            reviewed_sha256="delete-digest",
        )
    else:
        kwargs = {
            "action": operation,
            "input": str(source),
            "approved": True,
            "reviewed_sha256": operation + "-digest",
        }
        kwargs.update(
            {"domain": "Banking"}
            if operation == "create"
            else {"product_id": PRODUCT_ID}
        )
        result, payload = call("catalog_apply", **kwargs)
    assert result["isError"] is True
    assert state["writes"] == [operation]
    assert payload["status"] in (
        "created_unverified",
        "update_accepted",
        "delete_accepted",
    )


@pytest.mark.parametrize("odps_version", ["4.1", "4.2"])
def test_mcp_ontos_convert_native_product_to_reviewed_semver_version(
    ontos, tmp_path, odps_version
):
    state, _ = ontos
    state["products"][PRODUCT_ID] = {
        "id": PRODUCT_ID,
        "name": "Native product",
        "version": "1.0.0",
        "status": "draft",
        "description": {"purpose": "Existing"},
        "customProperties": [],
    }
    source = tmp_path / "draft.yaml"
    envelope, result = call(
        "catalog_export",
        product_id=PRODUCT_ID,
        output=str(source),
        format="odps-draft",
        odps_version=odps_version,
        approved=True,
    )
    assert not envelope.get("isError") and "incomplete" in result["warning"]
    draft = yaml.safe_load(source.read_text())
    draft["product"]["details"]["en"].update(visibility="private", type="dataset")
    source.write_text(yaml.safe_dump(draft, sort_keys=False))
    args = {"product_id": PRODUCT_ID, "input": str(source), "bump": "minor"}
    envelope, review = call("catalog_review_version", **args)
    assert not envelope.get("isError") and review["new_version"] == "1.1.0"
    envelope, _ = call(
        "catalog_create_version", **args, reviewed_sha256="wrong", approved=True
    )
    assert envelope["isError"] is True and not state["writes"]
    envelope, result = call(
        "catalog_create_version",
        **args,
        reviewed_sha256=review["review_sha256"],
        approved=True,
    )
    assert not envelope.get("isError") and result["status"] == "verified"
    assert result["product_id"] != PRODUCT_ID and state["writes"] == ["create"]
    from open_data_products.integrations._ontos_mapping import restore_odps

    saved = restore_odps(state["products"][result["product_id"]])
    assert saved["version"] == odps_version
    assert saved["product"]["details"]["en"]["productVersion"] == "1.1.0"


@pytest.mark.parametrize("version", ["4.1", "4.2"])
def test_mcp_ontos_review_create_with_referenced_contract(ontos, tmp_path, version):
    state, _ = ontos
    fixture = Path(__file__).parents[1] / (
        "examples/product.yaml"
        if version == "4.1"
        else "tests/fixtures/odps_v42_profiles.yaml"
    )
    product = yaml.safe_load(fixture.read_text())
    binding = {
        "id": "contract-example",
        "type": "ODCS",
        "contractVersion": "3.1.0",
        "$ref": "contract.yaml",
    }
    product["product"]["contract"] = (
        binding if version == "4.1" else {"default": binding}
    )
    if version == "4.2":
        for item in product["product"].get("dataAccess", {}).values():
            if isinstance(item, dict) and "contract" in item:
                item["contract"] = {"$ref": "#/product/contract/default"}
    source = tmp_path / "product.yaml"
    source.write_text(yaml.safe_dump(product))
    (tmp_path / "contract.yaml").write_text(
        yaml.safe_dump(
            {
                "apiVersion": "v3.1.0",
                "kind": "DataContract",
                "id": "contract-example",
                "name": "Example",
                "version": "1.0.0",
                "status": "draft",
                "schema": [{"name": "events"}],
            }
        )
    )
    args = {"action": "create", "input": str(source), "with_contract": True}
    envelope, review = call("catalog_review", **args)
    assert (
        not envelope.get("isError") and review["contract"]["id"] == "contract-example"
    )
    assert str(tmp_path) not in json.dumps(review)
    envelope, result = call(
        "catalog_apply", **args, approved=True, reviewed_sha256=review["review_sha256"]
    )
    assert not envelope.get("isError") and result["contract_id"]
    assert state["writes"] == ["contract", "create"]
    from open_data_products.integrations._ontos_mapping import restore_odps

    assert restore_odps(state["products"][PRODUCT_ID]) == product


def test_mcp_catalog_environment_file_is_scoped_and_secrets_are_redacted(
    tmp_path, monkeypatch
):
    import os
    from open_data_products.mcp import _catalog
    from open_data_products.integrations.config import IntegrationError

    env_file = tmp_path / "catalog.env"
    env_file.write_text("MCP_CATALOG_API_KEY=secret-test-12345\n")
    monkeypatch.delenv("MCP_CATALOG_API_KEY", raising=False)

    def select(*args):
        assert os.environ["MCP_CATALOG_API_KEY"] == "secret-test-12345"
        raise IntegrationError("Authentication failed: secret-test-12345")

    monkeypatch.setattr(_catalog, "_select", select)
    result, payload = call("catalog_list", env_file=str(env_file))
    assert result["isError"] is True
    assert "secret-test-12345" not in json.dumps(payload)
    assert "<redacted>" in payload["message"]
    assert "MCP_CATALOG_API_KEY" not in os.environ


def test_mcp_ontos_review_and_create_directory_with_mixed_odps_versions(
    ontos, tmp_path
):
    state, _ = ontos
    folder = tmp_path / "products"
    folder.mkdir()
    one = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    two = yaml.safe_load(
        (Path(__file__).parent / "fixtures/odps_v42_profiles.yaml").read_text()
    )
    (folder / "one.yaml").write_text(yaml.safe_dump(one))
    (folder / "two.yaml").write_text(yaml.safe_dump(two))
    envelope, review = call("catalog_review_batch", input=str(folder))
    assert not envelope.get("isError") and [
        x["status"] for x in review["products"]
    ] == ["eligible", "eligible"]
    assert str(tmp_path) not in json.dumps(review)
    assert not state["writes"]
    envelope, _ = call(
        "catalog_apply_batch", input=str(folder), approved=True, reviewed_sha256="wrong"
    )
    assert envelope["isError"] and not state["writes"]
    envelope, result = call(
        "catalog_apply_batch",
        input=str(folder),
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert not envelope.get("isError") and [
        x["status"] for x in result["products"]
    ] == ["created", "created"]
    assert state["writes"] == ["create", "create"]
    from open_data_products.integrations._ontos_mapping import restore_odps

    assert {restore_odps(item)["version"] for item in state["products"].values()} == {
        "4.1",
        "4.2",
    }


def test_mcp_openmetadata_review_and_create_directory(openmetadata, tmp_path):
    state, _ = openmetadata
    folder = tmp_path / "products"
    folder.mkdir()
    (folder / "one.yaml").write_text("id: first\n")
    (folder / "two.yaml").write_text("id: second\n")
    args = {"input": str(folder), "domain": "Banking"}
    envelope, review = call("catalog_review_batch", **args)
    assert not envelope.get("isError") and len(review["products"]) == 2
    assert [item["status"] for item in review["products"]] == ["eligible", "eligible"]
    assert str(folder) not in json.dumps(review) and not state["writes"]
    envelope, result = call(
        "catalog_apply_batch",
        **args,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert not envelope.get("isError") and [
        item["status"] for item in result["products"]
    ] == ["created", "created"]
    assert state["writes"] == ["create", "create"]


def test_mcp_openmetadata_batch_stops_after_unverified_create(openmetadata, tmp_path):
    state, _ = openmetadata
    folder = tmp_path / "products"
    folder.mkdir()
    (folder / "one.yaml").write_text("id: first\n")
    (folder / "two.yaml").write_text("id: second\n")
    args = {"input": str(folder), "domain": "Banking"}
    _, review = call("catalog_review_batch", **args)
    state["outcome"] = "created_unverified"
    envelope, result = call(
        "catalog_apply_batch",
        **args,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert envelope["isError"] is True
    assert [item["status"] for item in result["products"]] == ["failed", "skipped"]
    assert "inspect" in result["products"][0]["reason"]
    assert state["writes"] == ["create"]


def test_mcp_openmetadata_batch_detects_duplicate_sources_and_changed_content(
    openmetadata, tmp_path
):
    state, _ = openmetadata
    folder = tmp_path / "products"
    folder.mkdir()
    first, second = folder / "one.yaml", folder / "two.yaml"
    first.write_text("id: same\n")
    second.write_text("id: same\n")
    args = {"input": str(folder), "domain": "Banking"}
    _, duplicates = call("catalog_review_batch", **args)
    assert [item["status"] for item in duplicates["products"]] == ["skipped", "skipped"]
    assert all(
        "same product identifier" in item["reason"] for item in duplicates["products"]
    )
    second.write_text("id: second\n")
    _, review = call("catalog_review_batch", **args)
    first.write_text("id: changed\n")
    result, payload = call(
        "catalog_apply_batch",
        **args,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert result["isError"] is True and "digest does not match" in payload["message"]
    assert not state["writes"]


def test_mcp_catalog_rejects_platform_specific_options_without_writes(ontos, tmp_path):
    state, _ = ontos
    source = tmp_path / "product.yaml"
    source.write_text((Path(__file__).parents[1] / "examples/product.yaml").read_text())
    result, payload = call(
        "catalog_review", action="create", input=str(source), domain="Banking"
    )
    assert (
        result["isError"] is True
        and "only supported for OpenMetadata" in payload["message"]
    )
    result, payload = call(
        "catalog_apply",
        action="create",
        input=str(source),
        with_contract="false",
        approved=True,
        reviewed_sha256="x",
    )
    assert result["isError"] is True and "must be a boolean" in payload["message"]
    assert not state["writes"]


def test_mcp_openmetadata_review_import_get_and_export_contract(openmetadata, tmp_path):
    state, _ = openmetadata
    source = tmp_path / "contract.yaml"
    source.write_text("kind: DataContract\n")
    args = {"product_id": PRODUCT_ID, "input": str(source)}
    result, review = call("catalog_review_contract", **args)
    assert not result.get("isError") and review["review_sha256"] == "contract-digest"
    result, _ = call(
        "catalog_import_contract",
        **args,
        reviewed_sha256="contract-digest",
        approved=False,
    )
    assert result["isError"] is True and not state["writes"]
    result, imported = call(
        "catalog_import_contract",
        **args,
        reviewed_sha256="contract-digest",
        approved=True,
    )
    assert not result.get("isError") and imported["status"] == "created"
    result, got = call("catalog_get_contracts", product_id=PRODUCT_ID)
    assert not result.get("isError") and got["contract"]["id"] == "contract-id"
    assert "full contract body" not in json.dumps(got)
    target = tmp_path / "export.yaml"
    result, exported = call(
        "catalog_export_contract",
        product_id=PRODUCT_ID,
        output=str(target),
        approved=True,
    )
    assert not result.get("isError") and exported["output_id"] == "export.yaml"
    assert target.read_text() == source.read_text()
    target.write_text("keep")
    result, _ = call(
        "catalog_export_contract",
        product_id=PRODUCT_ID,
        output=str(target),
        approved=True,
    )
    assert result["isError"] is True and target.read_text() == "keep"


def test_mcp_ontos_returns_linked_contract_identifiers(ontos):
    state, _ = ontos
    state["products"][PRODUCT_ID] = {
        "id": PRODUCT_ID,
        "name": "Product",
        "output_ports": [{"contract_id": "contract-id"}],
    }
    result, payload = call("catalog_get_contracts", product_id=PRODUCT_ID)
    assert not result.get("isError") and payload["contract_ids"] == ["contract-id"]
    result, error = call(
        "catalog_review_contract", product_id=PRODUCT_ID, input="missing.yaml"
    )
    assert result["isError"] is True


def test_mcp_ontos_directory_links_contract_without_creating_contract_as_product(
    ontos, tmp_path
):
    state, _ = ontos
    folder = tmp_path / "products"
    folder.mkdir()
    product = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    product["product"]["contract"] = {
        "id": "contract-example",
        "type": "ODCS",
        "contractVersion": "3.1.0",
        "$ref": "contract.yaml",
    }
    (folder / "product.yaml").write_text(yaml.safe_dump(product))
    (folder / "contract.yaml").write_text(
        yaml.safe_dump(
            {
                "apiVersion": "v3.1.0",
                "kind": "DataContract",
                "id": "contract-example",
                "name": "Example",
                "version": "1.0.0",
                "status": "draft",
                "schema": [{"name": "events"}],
            }
        )
    )
    args = {"input": str(folder), "with_contract": True}
    result, review = call("catalog_review_batch", **args)
    assert not result.get("isError")
    assert {item["status"] for item in review["products"]} == {
        "eligible",
        "contract_source",
    }
    assert not state["writes"]
    result, written = call(
        "catalog_apply_batch",
        **args,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert not result.get("isError")
    assert {item["status"] for item in written["products"]} == {
        "created",
        "contract_source",
    }
    assert state["writes"] == ["contract", "create"]
    assert str(tmp_path) not in json.dumps(written)


@pytest.mark.parametrize(
    "candidates",
    [
        {"complete": False, "candidates": []},
        {"complete": True, "candidates": [{"id": PRODUCT_ID}]},
    ],
)
def test_mcp_openmetadata_blocks_single_create_if_duplicate_check_is_unsafe(
    openmetadata, tmp_path, candidates
):
    state, _ = openmetadata
    source = tmp_path / "product.yaml"
    source.write_text("id: first\n")
    args = {"action": "create", "input": str(source), "domain": "Banking"}
    _, review = call("catalog_review", **args)
    assert review["can_create"] is True
    state["candidates"] = candidates
    envelope, error = call(
        "catalog_apply", **args, approved=True, reviewed_sha256=review["review_sha256"]
    )
    assert envelope["isError"] and "duplicates or incomplete" in error["message"]
    assert not state["writes"]
    _, review = call("catalog_review", **args)
    assert review["can_create"] is False


@pytest.mark.parametrize(
    "tool,args",
    [
        ("catalog_get", {"product_id": "name"}),
        ("catalog_get_contracts", {"product_id": "name"}),
        (
            "catalog_delete",
            {
                "product_id": "name",
                "approved": True,
                "confirm_permanent": True,
                "reviewed_sha256": "digest",
            },
        ),
        (
            "catalog_apply",
            {
                "action": "delete",
                "input": "x",
                "approved": True,
                "reviewed_sha256": "digest",
            },
        ),
        ("catalog_review", {"action": "wrong"}),
        (
            "catalog_create_version",
            {
                "product_id": PRODUCT_ID,
                "input": "x",
                "approved": True,
                "reviewed_sha256": "",
            },
        ),
        (
            "catalog_apply_batch",
            {"input": "x", "approved": True, "reviewed_sha256": ""},
        ),
        (
            "catalog_import_contract",
            {
                "product_id": PRODUCT_ID,
                "input": "x",
                "approved": True,
                "reviewed_sha256": "",
            },
        ),
    ],
)
def test_mcp_rejects_invalid_arguments_before_any_connection_or_write(
    monkeypatch, tool, args
):
    from open_data_products.mcp import _catalog

    monkeypatch.setattr(
        _catalog, "_select", lambda *a: pytest.fail("unexpected connection")
    )
    result, _ = call(tool, **args)
    assert result["isError"] is True


@pytest.mark.parametrize(
    "format_name,version,filename",
    [
        ("invalid", "4.1", "out.yaml"),
        ("odps-draft", "4.3", "out.yaml"),
        ("odpc", "4.1", "out.txt"),
        ("odps-draft", "4.1", "out.yaml"),
    ],
)
def test_mcp_openmetadata_rejects_unsupported_export_options(
    openmetadata, tmp_path, format_name, version, filename
):
    target = tmp_path / filename
    result, _ = call(
        "catalog_export",
        product_id=PRODUCT_ID,
        output=str(target),
        format=format_name,
        odps_version=version,
        approved=True,
    )
    assert result["isError"] is True and not target.exists()


@pytest.mark.parametrize(
    "tool,kwargs",
    [
        ("catalog_review_contract", {"product_id": PRODUCT_ID, "input": "source"}),
        (
            "catalog_import_contract",
            {
                "product_id": PRODUCT_ID,
                "input": "source",
                "approved": True,
                "reviewed_sha256": "digest",
            },
        ),
        (
            "catalog_export_contract",
            {"product_id": PRODUCT_ID, "output": "out", "approved": True},
        ),
        (
            "catalog_review_version",
            {"product_id": PRODUCT_ID, "input": "source", "bump": "major"},
        ),
        (
            "catalog_create_version",
            {
                "product_id": PRODUCT_ID,
                "input": "source",
                "bump": "major",
                "approved": True,
                "reviewed_sha256": "digest",
            },
        ),
    ],
)
def test_mcp_rejects_contract_or_version_operations_for_wrong_platform(
    ontos, openmetadata, tmp_path, monkeypatch, tool, kwargs
):
    from open_data_products.mcp import _catalog

    # Ontos for standalone contract operations; OpenMetadata for version operations.
    state, profile = ontos if "contract" in tool else openmetadata
    source = tmp_path / "source.yaml"
    source.write_text("version: '4.1'\n")
    kwargs = dict(kwargs)
    if "input" in kwargs:
        kwargs["input"] = str(source)
    if "output" in kwargs:
        kwargs["output"] = str(tmp_path / "output.yaml")
    monkeypatch.setattr(_catalog, "_select", lambda *a: ("connections.yaml", profile))
    result, _ = call(tool, **kwargs)
    assert result["isError"] is True and not state["writes"]


def test_mcp_rejects_reviewed_write_when_profile_becomes_read_only(ontos, tmp_path):
    state, profile = ontos
    source = tmp_path / "product.yaml"
    source.write_text((Path(__file__).parents[1] / "examples/product.yaml").read_text())
    args = {"action": "create", "input": str(source)}
    _, review = call("catalog_review", **args)
    profile.read_only = True
    result, payload = call(
        "catalog_apply", **args, approved=True, reviewed_sha256=review["review_sha256"]
    )
    assert (
        result["isError"] is True
        and "read-only" in payload["message"]
        and not state["writes"]
    )


def test_mcp_openmetadata_compare_requires_domain_and_rejects_invalid_source(
    openmetadata, tmp_path, monkeypatch
):
    from open_data_products.mcp import _catalog

    state, profile = openmetadata
    source = tmp_path / "product.yaml"
    source.write_text("id: first\n")
    result, _ = call("catalog_compare", product_id=PRODUCT_ID, input=str(source))
    assert result["isError"] is True
    original = _catalog.open_integration

    class Adapter:
        def __init__(self, p):
            self.adapter = original(p)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def compare_product(self, *args, **kwargs):
            return SimpleNamespace(
                to_dict=lambda: {"source_validation": {"valid": False}, "fields": []}
            )

    monkeypatch.setattr(_catalog, "open_integration", Adapter)
    result, payload = call(
        "catalog_compare", product_id=PRODUCT_ID, input=str(source), domain="Banking"
    )
    assert result["isError"] is True and payload["source_validation"]["valid"] is False
    assert not state["writes"]


def test_mcp_openmetadata_unverified_contract_import_reports_partial_result(
    openmetadata, tmp_path
):
    state, _ = openmetadata
    source = tmp_path / "contract.yaml"
    source.write_text("kind: DataContract\n")
    state["outcome"] = "created_unverified"
    result, payload = call(
        "catalog_import_contract",
        product_id=PRODUCT_ID,
        input=str(source),
        reviewed_sha256="contract-digest",
        approved=True,
    )
    assert result["isError"] is True and payload["contract_id"] == "contract-id"
    assert state["writes"] == ["contract"]


def test_mcp_rejects_unexpected_platform_and_invalid_catalog_data(monkeypatch, ontos):
    from open_data_products.mcp import _catalog

    state, _ = ontos
    state["invalid_catalog"] = True
    result, payload = call("catalog_list")
    assert result["isError"] and "invalid product references" in payload["message"]
    monkeypatch.setattr(
        _catalog, "_select", lambda *a: ("x", SimpleNamespace(platform="jira_cloud"))
    )
    result, payload = call("catalog_list")
    assert (
        result["isError"] and "OpenMetadata or Databricks Ontos" in payload["message"]
    )


def test_mcp_openmetadata_rejects_invalid_metadata_export_and_contract(
    openmetadata, tmp_path
):
    state, _ = openmetadata
    state.update(invalid_product=True, invalid_export=True, invalid_contract=True)
    for name in ("catalog_get", "catalog_get_contracts"):
        result, _ = call(name, product_id=PRODUCT_ID)
        assert result["isError"] is True
    target = tmp_path / "export.yaml"
    result, payload = call(
        "catalog_export", product_id=PRODUCT_ID, output=str(target), approved=True
    )
    assert result["isError"] and "did not pass validation" in payload["message"]
    assert not target.exists()


def test_mcp_openmetadata_review_refuses_ontos_contract_options(openmetadata, tmp_path):
    source = tmp_path / "product.yaml"
    source.write_text("id: sample\n")
    result, payload = call(
        "catalog_review",
        action="create",
        input=str(source),
        domain="Banking",
        with_contract=True,
    )
    assert result["isError"] and "only supported for Ontos" in payload["message"]


@pytest.mark.parametrize("case", ["empty", "symlink", "file", "no_domain"])
def test_mcp_openmetadata_batch_rejects_invalid_input(openmetadata, tmp_path, case):
    state, _ = openmetadata
    folder = tmp_path / "folder"
    folder.mkdir()
    args = {"input": str(folder), "domain": "Banking"}
    if case == "symlink":
        link = tmp_path / "linked"
        link.symlink_to(folder, target_is_directory=True)
        args["input"] = str(link)
    elif case == "file":
        file = tmp_path / "file.yaml"
        file.write_text("id: first\n")
        args["input"] = str(file)
    elif case == "no_domain":
        (folder / "file.yaml").write_text("id: first\n")
        args.pop("domain")
    result, _ = call("catalog_review_batch", **args)
    assert result["isError"] and not state["writes"]


@pytest.mark.parametrize(
    "case", ["review_error", "incompatible", "incomplete", "duplicate"]
)
def test_mcp_openmetadata_batch_marks_unreviewable_items_without_writing(
    openmetadata, tmp_path, case
):
    state, _ = openmetadata
    folder = tmp_path / "products"
    folder.mkdir()
    (folder / "one.yaml").write_text("id: first\n")
    if case in ("review_error", "incompatible"):
        state[case] = True
    else:
        state["candidates"] = {
            "complete": case == "duplicate",
            "candidates": [{"id": PRODUCT_ID}] if case == "duplicate" else [],
        }
    result, payload = call("catalog_review_batch", input=str(folder), domain="Banking")
    assert not result.get("isError") and payload["products"][0]["status"] == "skipped"
    assert not state["writes"] and "sensitive source path" not in json.dumps(payload)


def test_mcp_openmetadata_batch_stops_on_transport_error(openmetadata, tmp_path):
    state, _ = openmetadata
    folder = tmp_path / "products"
    folder.mkdir()
    (folder / "one.yaml").write_text("id: first\n")
    (folder / "two.yaml").write_text("id: second\n")
    args = {"input": str(folder), "domain": "Banking"}
    _, review = call("catalog_review_batch", **args)
    state["write_error"] = True
    result, payload = call(
        "catalog_apply_batch",
        **args,
        approved=True,
        reviewed_sha256=review["review_sha256"],
    )
    assert result["isError"] is True and state["writes"] == ["create"]
    assert [item["status"] for item in payload["products"]] == ["failed", "skipped"]
    assert "inspect the platform before retrying" in payload["products"][0]["reason"]


def test_mcp_openmetadata_contract_import_requires_write_access(openmetadata, tmp_path):
    state, profile = openmetadata
    profile.read_only = True
    source = tmp_path / "contract.yaml"
    source.write_text("kind: DataContract\n")
    result, payload = call(
        "catalog_import_contract",
        product_id=PRODUCT_ID,
        input=str(source),
        approved=True,
        reviewed_sha256="digest",
    )
    assert result["isError"] and "read-only" in payload["message"]
    assert not state["writes"]
