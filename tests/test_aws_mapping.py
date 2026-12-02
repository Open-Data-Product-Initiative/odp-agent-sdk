"""Read-only AWS to ODPS mapping and comparison."""

import json
from unittest.mock import Mock

import pytest

from open_data_products.integrations.aws import AWSDiscovery
from open_data_products.integrations.config import IntegrationError


class Session:
    region_name = "us-east-1"

    def __init__(self, client):
        self.client_mock = client

    def client(self, name, **kwargs):
        assert name == "datazone"
        return self.client_mock


@pytest.fixture
def service():
    client = Mock()
    client.get_data_product.return_value = {
        "id": "product-1",
        "name": "Synthetic orders",
        "description": "Test data",
        "domainId": "domain-1",
        "owningProjectId": "project-1",
        "revision": "2",
        "status": "PUBLISHED",
        "items": [
            {"identifier": "asset-1", "itemType": "ASSET", "revision": "1"},
            {"identifier": "asset-2", "itemType": "ASSET", "revision": "3"},
        ],
        "formsOutput": [{"formName": "private", "content": "private value"}],
    }
    adapter = AWSDiscovery(session=Session(client))
    adapter.domain = "domain-1"
    return adapter


def source():
    return {
        "schema": "https://opendataproducts.org/v4.2/schema/odps.json",
        "version": "4.2",
        "product": {
            "details": {
                "en": {
                    "name": "Synthetic orders",
                    "description": "Changed",
                    "productID": "business-id",
                    "visibility": "private",
                    "status": "draft",
                    "type": "dataset",
                }
            },
            "contract": {"default": {"$ref": "contract.yaml"}},
        },
    }


def test_draft_has_provenance_and_never_invents_business_fields(service):
    result = service.draft_product(product_id="product-1", language="en")
    details = result["draft"]["product"]["details"]["en"]
    assert details == {"name": "Synthetic orders", "description": "Test data"}
    assert not result["validation"]["valid"] and not result["complete"]
    assert any(x.endswith("/productID") for x in result["missing_required_fields"])
    assert result["provenance"]["revision"] == "2"
    assert len(result["provenance"]["asset_references"]) == 2
    assert "/formsOutput" in result["unmapped_aws_fields"]
    assert "private value" not in json.dumps(result)
    assert all(x["language"] == "en" for x in result["mapping"])
    assert [x[0] for x in service.session.client_mock.method_calls] == [
        "get_data_product"
    ]


def test_comparison_reports_changes_and_unmapped_source_fields(service):
    result = service.compare_product(source(), product_id="product-1", language="en")
    assert [x["status"] for x in result["fields"]] == ["match", "different"]
    assert "/product/details/en/productID" in result["uncompared_source_fields"]
    assert "/product/contract/default/$ref" in result["uncompared_source_fields"]
    assert "/formsOutput" in result["unmapped_aws_fields"]
    assert [x[0] for x in service.session.client_mock.method_calls] == [
        "get_data_product"
    ]


def test_missing_and_invalid_metadata_are_not_invented(service):
    client = service.session.client_mock
    client.get_data_product.return_value = {"id": "p", "name": None, "description": ""}
    result = service.draft_product(product_id="p", language="fi")
    assert result["draft"]["product"]["details"]["fi"] == {}
    assert "/name" in result["unmapped_aws_fields"]
    assert not result["provenance"]["asset_details_retrieved"]
    assert not result["validation"]["valid"]


def test_invalid_language_and_source_fail_before_aws_read(service):
    with pytest.raises(IntegrationError, match="language"):
        service.draft_product(product_id="p", language="zz")
    with pytest.raises(IntegrationError, match="duplicate"):
        service.compare_product("schema: a\nschema: b\n", product_id="p", language="en")
    assert not service.session.client_mock.method_calls


def test_unavailable_product_propagates_failure_without_partial_claim(service):
    class Denied(Exception):
        response = {"Error": {"Code": "AccessDeniedException", "Message": "SECRET"}}

    service.session.client_mock.get_data_product.side_effect = Denied("SECRET")
    with pytest.raises(IntegrationError) as error:
        service.draft_product(product_id="p", language="en")
    assert "permission" in str(error.value) and "SECRET" not in str(error.value)


def test_shared_cli_draft_and_compare(service, tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    from open_data_products.cli import main
    from open_data_products.integrations import _catalog_cli

    service.profile = SimpleNamespace(name="aws", platform="aws")
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda *args: ("config", service.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: service)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    assert (
        main(["catalog", "draft", "--id", "product-1", "--language", "en", "--json"])
        == 0
    )
    draft = json.loads(capsys.readouterr().out)
    assert draft["draft"]["product"]["details"]["en"]["name"] == "Synthetic orders"
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps(source()), encoding="utf-8")
    assert (
        main(
            [
                "catalog",
                "compare",
                "--id",
                "product-1",
                "--source",
                str(source_path),
                "--language",
                "en",
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert [field["status"] for field in report["fields"]] == ["match", "different"]
    assert [call[0] for call in service.session.client_mock.method_calls] == [
        "get_data_product",
        "get_data_product",
    ]


def test_shared_mcp_compare_and_local_draft(service, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from open_data_products.mcp import _catalog
    from open_data_products.mcp.server import handle

    service.profile = SimpleNamespace(name="aws", platform="aws")
    monkeypatch.setattr(_catalog, "_select", lambda *args: ("config", service.profile))
    monkeypatch.setattr(_catalog, "open_integration", lambda profile: service)
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps(source()), encoding="utf-8")

    def call(name, args):
        return handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            }
        )["result"]

    compared = call(
        "catalog_compare",
        {"product_id": "product-1", "input": str(source_path), "language": "en"},
    )
    assert not compared.get("isError")
    report = json.loads(compared["content"][0]["text"])
    assert report["fields"][1]["status"] == "different"
    assert (
        "source_value" not in report["fields"][1]
        and "aws_value" not in report["fields"][1]
    )
    assert "Synthetic orders" not in compared["content"][0]["text"]
    output = tmp_path / "draft.yaml"
    exported = call(
        "catalog_export",
        {
            "product_id": "product-1",
            "output": str(output),
            "format": "odps-draft",
            "language": "en",
            "approved": True,
        },
    )
    assert not exported.get("isError") and output.is_file()
    assert (tmp_path / "draft.yaml.evidence.json").is_file()
    assert str(tmp_path) not in exported["content"][0]["text"]
    assert [call[0] for call in service.session.client_mock.method_calls] == [
        "get_data_product",
        "get_data_product",
    ]


def test_missing_and_truncated_assets_are_explicit(service):
    client = service.session.client_mock
    client.get_data_product.return_value = {"id": "p", "name": "P"}
    missing = service.draft_product(product_id="p", language="en")
    assert not missing["provenance"]["asset_references_complete"]
    client.get_data_product.return_value["items"] = [
        {"identifier": str(i)} for i in range(101)
    ]
    truncated = service.draft_product(product_id="p", language="en")
    assert len(truncated["provenance"]["asset_references"]) == 100
    assert not truncated["provenance"]["asset_references_complete"]


def test_comparison_reports_missing_values_and_nonselected_languages(service):
    doc = source()
    doc["product"]["details"]["en"].pop("description")
    doc["product"]["details"]["fi"] = {"name": "Tilaus"}
    report = service.compare_product(doc, product_id="product-1", language="en")
    assert report["fields"][1]["status"] == "aws_only"
    assert "/product/details/fi/name" in report["uncompared_source_fields"]


def test_comparison_accepts_yaml_dates_as_source_fields(service):
    import yaml

    document = source()
    document["product"]["details"]["en"]["created"] = "2026-12-02"
    source_yaml = yaml.safe_dump(document).replace("'2026-12-02'", "2026-12-02")
    report = service.compare_product(source_yaml, product_id="product-1", language="en")
    assert "/product/details/en/created" in report["uncompared_source_fields"]


@pytest.mark.parametrize(
    "bad", [None, [], {"schema": "x", 1: "secret"}, "version: 3.0\n"]
)
def test_invalid_comparison_source_fails_without_aws_call(service, bad):
    with pytest.raises(IntegrationError):
        service.compare_product(bad, product_id="p", language="en")
    assert not service.session.client_mock.method_calls


def test_mcp_export_requires_local_approval_and_never_overwrites(
    service, tmp_path, monkeypatch
):
    from types import SimpleNamespace
    from open_data_products.mcp import _catalog
    from open_data_products.mcp.server import handle

    service.profile = SimpleNamespace(name="aws", platform="aws")
    monkeypatch.setattr(_catalog, "_select", lambda *args: ("config", service.profile))
    monkeypatch.setattr(_catalog, "open_integration", lambda profile: service)
    output = tmp_path / "draft.yaml"
    args = {
        "product_id": "product-1",
        "output": str(output),
        "format": "odps-draft",
        "language": "en",
        "approved": False,
    }

    def call(params, read_only=False):
        return handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "catalog_export", "arguments": params},
            },
            read_only=read_only,
        )

    assert call(args)["result"]["isError"]
    assert not service.session.client_mock.method_calls and not output.exists()
    args["approved"] = True
    assert "error" in call(args, read_only=True)
    output.write_text("keep", encoding="utf-8")
    assert call(args)["result"]["isError"]
    assert output.read_text(encoding="utf-8") == "keep"
    assert not (tmp_path / "draft.yaml.evidence.json").exists()


def test_cli_invalid_odps_reports_validation_and_nonzero(
    service, tmp_path, monkeypatch, capsys
):
    from types import SimpleNamespace
    from open_data_products.cli import main
    from open_data_products.integrations import _catalog_cli

    service.profile = SimpleNamespace(name="aws", platform="aws")
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda *args: ("config", service.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: service)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    source_path = tmp_path / "partial.yaml"
    source_path.write_text(
        'schema: https://opendataproducts.org/v4.2/schema/odps.json\nversion: "4.2"\nproduct: {details: {en: {name: A}}}\n',
        encoding="utf-8",
    )
    code = main(
        [
            "catalog",
            "compare",
            "--id",
            "product-1",
            "--source",
            str(source_path),
            "--language",
            "en",
            "--json",
        ]
    )
    report = json.loads(capsys.readouterr().out)
    assert code == 1 and not report["source_validation"]["valid"]
    assert report["fields"][0]["status"] == "different"


def test_source_only_and_missing_comparison_fields(service):
    service.session.client_mock.get_data_product.return_value = {"id": "p", "items": []}
    doc = source()
    report = service.compare_product(doc, product_id="p", language="en")
    assert [x["status"] for x in report["fields"]] == ["source_only", "source_only"]
    del doc["product"]["details"]["en"]["description"]
    report = service.compare_product(doc, product_id="p", language="en")
    assert report["fields"][1]["status"] == "missing"


def test_shared_mcp_write_cannot_use_aws_connection(service, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from open_data_products.mcp import _catalog
    from open_data_products.mcp.server import handle

    service.profile = SimpleNamespace(name="aws", platform="aws", read_only=True)
    monkeypatch.setattr(_catalog, "_select", lambda *args: ("config", service.profile))
    opened = Mock(return_value=service)
    monkeypatch.setattr(_catalog, "open_integration", opened)
    source_path = tmp_path / "source.json"
    source_path.write_text(json.dumps(source()), encoding="utf-8")
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "catalog_apply",
                "arguments": {
                    "action": "create",
                    "input": str(source_path),
                    "approved": True,
                    "reviewed_sha256": "a" * 64,
                },
            },
        }
    )["result"]
    assert result["isError"]
    opened.assert_not_called()
    assert not service.session.client_mock.method_calls


def test_bounded_source_rejects_large_nested_and_non_json_values(service, monkeypatch):
    from open_data_products.integrations import _aws_mapping

    monkeypatch.setattr(_aws_mapping, "_MAX_SOURCE_BYTES", 100)
    with pytest.raises(IntegrationError, match="5 MiB"):
        service.compare_product("a" * 101, product_id="p", language="en")
    with pytest.raises(IntegrationError, match="5 MiB"):
        service.compare_product({"name": "x" * 101}, product_id="p", language="en")
    monkeypatch.setattr(_aws_mapping, "_MAX_SOURCE_BYTES", 5 * 1024 * 1024)
    recursive = {}
    recursive["cycle"] = recursive
    for value in (recursive, {"x": float("nan")}, "\ud800"):
        with pytest.raises(IntegrationError, match="safely compared"):
            service.compare_product(value, product_id="p", language="en")
    assert not service.session.client_mock.method_calls


def test_comparison_reports_bounded_escaped_source_paths(service, monkeypatch):
    from open_data_products.integrations import _aws_mapping

    document = source()
    document["product"]["extra/~"] = [{"nested": "value"}, {}]
    report = service.compare_product(document, product_id="product-1", language="en")
    assert "/product/extra~1~0/0/nested" in report["uncompared_source_fields"]
    assert "/product/extra~1~0/1" in report["uncompared_source_fields"]
    monkeypatch.setattr(_aws_mapping, "_MAX_FIELDS", 1)
    with pytest.raises(IntegrationError, match="too many fields"):
        service.compare_product(document, product_id="product-1", language="en")


def test_malformed_aws_product_and_asset_references_are_not_claimed_complete(service):
    client = service.session.client_mock
    client.get_data_product.return_value = {
        "id": "p",
        "name": "Test",
        "items": [None, {"revision": "1"}],
    }
    report = service.draft_product(product_id="p", language="en")
    assert not report["provenance"]["asset_references_complete"]
    adapter = Mock()
    adapter.get_product.return_value = {"product": None}
    from open_data_products.integrations._aws_mapping import draft_product

    with pytest.raises(IntegrationError, match="invalid product"):
        draft_product(adapter, product_id="p", language="en")
