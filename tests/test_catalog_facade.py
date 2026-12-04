"""Common read-only catalog façade across adapter shapes."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from open_data_products import CatalogFacade
from open_data_products.cli import main
from open_data_products.integrations.aws import AWSDiscovery
from open_data_products.integrations.config import IntegrationError


def facade(platform, service=None):
    adapter = Mock()
    adapter.profile = SimpleNamespace(
        name="example", platform=platform, databricks_service=service
    )
    return CatalogFacade(adapter), adapter


def test_datahub_shared_catalog_paging_and_product():
    api, adapter = facade("datahub")
    adapter.list_products_page.return_value = {
        "products": [{"id": "urn:li:dataProduct:x", "name": "Example"}],
        "next_cursor": "next",
    }
    page = api.products(limit=10)
    assert page["items"] == [{"id": "urn:li:dataProduct:x", "name": "Example"}]
    assert page["next_cursor"] == "next" and page["complete"] is False
    adapter.search_products_page.return_value = {"products": [], "next_cursor": None}
    assert api.products(query="abc", cursor="next")["complete"] is True
    adapter.search_products_page.assert_called_once_with("abc", limit=20, cursor="next")
    adapter.get_product.return_value = SimpleNamespace(
        data={
            "aspects": {
                "dataProductProperties": {
                    "value": {"name": "Example", "description": "Details"}
                }
            }
        }
    )
    assert api.get("urn:li:dataProduct:x")["product"]["description"] == "Details"
    adapter.get_product.return_value = SimpleNamespace(data={"aspects": []})
    with pytest.raises(IntegrationError, match="invalid product"):
        api.get("urn:li:dataProduct:x")


def test_datahub_shared_comparison_rejects_platform_specific_options():
    api, adapter = facade("datahub")
    adapter.compare_product.return_value = {"status": "matches"}
    assert api.compare("urn:li:dataProduct:x", "document")["status"] == "matches"
    with pytest.raises(IntegrationError, match="DataHub"):
        api.compare("urn:li:dataProduct:x", "document", domain="other")


def test_datahub_shared_catalog_cli_uses_selected_connection(monkeypatch, capsys):
    from open_data_products.integrations import _catalog_cli

    api, adapter = facade("datahub")
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    adapter.list_products_page.return_value = {
        "products": [{"id": "urn:li:dataProduct:x", "name": "Example"}],
        "next_cursor": None,
    }
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda config, connection: (None, api.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    assert main(["catalog", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["name"] == "Example"


def test_aws_scopes_and_native_identifiers():
    api, adapter = facade("aws")
    with pytest.raises(IntegrationError, match="requires scope"):
        api.products()
    adapter.search_products.return_value = {
        "items": [{"listingId": "listing", "entityId": "product", "name": "A"}],
        "next_cursor": "more",
        "complete": False,
    }
    result = api.products(scope="listings", limit=10)
    assert result["items"] == [{"id": "product", "listing_id": "listing", "name": "A"}]
    assert result["next_cursor"] == "more" and not result["complete"]
    adapter.search_products.assert_called_once_with(
        scope="listings", query=None, cursor=None, max_pages=1, page_size=10
    )
    adapter.get_product.return_value = {"product": {"id": "product"}}
    assert api.get("product")["product"] == {
        "id": "product",
        "name": None,
        "description": None,
    }


@pytest.mark.parametrize("as_json", [False, True])
def test_catalog_surfaces_safe_aws_access_guidance(monkeypatch, capsys, as_json):
    from open_data_products.integrations import _catalog_cli
    from open_data_products.integrations.aws import AWSDiscoveryError

    _, adapter = facade("aws")
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    adapter.get_product.side_effect = AWSDiscoveryError(
        "permission", "Check project membership with your administrator"
    )
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda config, connection: (None, adapter.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    args = ["catalog", "get", "--id", "product"]
    assert main(args + (["--json"] if as_json else [])) == 1
    output = capsys.readouterr()
    text = json.loads(output.out)["error"] if as_json else output.err
    assert "project membership" in text and "administrator" in text


def test_openmetadata_offsets_and_missing_paging():
    api, adapter = facade("openmetadata")
    adapter.list_products.return_value = SimpleNamespace(
        products=[{"id": "a", "displayName": "A"}], after="next"
    )
    assert api.products()["items"] == [{"id": "a", "name": "A"}]
    page = SimpleNamespace(
        products=[{"id": "a", "name": "A"}],
        next_offset=1,
        total_relation="eq",
        offset=0,
        total=3,
        warnings=("index delay",),
    )
    adapter.search_products.return_value = page
    result = api.products(query="a")
    assert result["next_cursor"] == "offset:1" and not result["complete"]
    assert "index delay" in result["warnings"]
    with pytest.raises(IntegrationError, match="cursor"):
        api.products(query="a", cursor="other")
    adapter.get_product.return_value = SimpleNamespace(data={"id": "a"})
    assert api.get("a")["product"]["id"] == "a"


def test_ontos_completeness_is_unknown_and_truncation_explicit():
    api, adapter = facade("databricks", "ontos")
    adapter.list_products.return_value = [
        {"id": "a", "name": "A"},
        {"id": "b", "name": "B"},
    ]
    result = api.products(limit=1)
    assert result["items"] == [{"id": "a", "name": "A"}]
    assert result["complete"] is None and "truncated" in result["warnings"][1]
    adapter.search_products_odpc.return_value = {
        "catalog": {"productReferences": [{"id": "a", "name": {"en": "A"}}]}
    }
    assert api.products(query="A")["items"][0]["name"] == "A"
    with pytest.raises(IntegrationError, match="cursor"):
        api.products(cursor="x")
    adapter.get_product.return_value = {"id": "a"}
    assert api.get("a")["product"]["id"] == "a"
    with pytest.raises(IntegrationError, match="does not support"):
        facade("databricks", "unity-catalog")


def test_existing_direct_ontos_profile_works_with_shared_catalog(monkeypatch):
    from open_data_products.integrations.config import ConnectionProfile
    from open_data_products.integrations.ontos import OntosAdapter

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    adapter = object.__new__(OntosAdapter)
    adapter.profile = profile
    monkeypatch.setattr(
        adapter, "_request", lambda method, path: [{"id": "p", "name": "One"}]
    )
    assert CatalogFacade(adapter).products()["items"] == [{"id": "p", "name": "One"}]


def test_invalid_results_and_arguments():
    api, adapter = facade("openmetadata")
    for kwargs in ({"limit": 0}, {"query": " "}, {"cursor": ""}):
        with pytest.raises(IntegrationError):
            api.products(**kwargs)
    adapter.list_products.return_value = SimpleNamespace(
        products=[{"name": "missing id"}], after=None
    )
    with pytest.raises(IntegrationError, match="without an identifier"):
        api.products()
    with pytest.raises(IntegrationError):
        api.get("")


def test_connect_aws_and_reuse_workspace_selection(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    config = tmp_path / "custom.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "other",
                "connections": {
                    "other": {
                        "platform": "aws",
                        "region": "us-east-1",
                        "domain": "dzd-other",
                    },
                    "aws": {
                        "platform": "aws",
                        "region": "us-east-1",
                        "domain": "dzd-test",
                    },
                },
            }
        )
    )
    created = []

    def from_profile(profile):
        service = Mock(spec=AWSDiscovery)
        service.profile = profile
        service.domain = profile.aws_domain
        service.__enter__ = Mock(return_value=service)
        service.__exit__ = Mock(return_value=None)
        service.check_connection.return_value = {
            "status": "connected",
            "caller_account": "123456789012",
            "region": "us-east-1",
            "domain": profile.aws_domain,
        }
        service.search_products.return_value = {
            "items": [{"id": "p", "name": "P"}],
            "complete": True,
            "next_cursor": None,
        }
        created.append(service)
        return service

    monkeypatch.setattr(AWSDiscovery, "from_profile", from_profile)
    assert main(["connect", "aws", "--config", str(config), "--json"]) == 0
    connected = json.loads(capsys.readouterr().out)
    assert connected["connection"] == "aws"
    assert connected["caller_account"] == "123456789012"
    assert connected["region"] == "us-east-1" and connected["domain"] == "dzd-test"
    assert main(["catalog", "list", "--scope", "inventory", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["id"] == "p"
    assert created[-1].profile.name == "aws"
    assert (
        main(
            [
                "catalog",
                "list",
                "--scope",
                "inventory",
                "--config",
                str(config),
                "--json",
            ]
        )
        == 0
    )
    assert created[-1].profile.name == "other"


def test_get_returns_consistent_evidence_without_fabricating_fields():
    cases = [
        ("aws", None, {"id": "p", "name": "Orders", "description": "Sales"}),
        (
            "openmetadata",
            None,
            {"id": "p", "displayName": "Orders", "description": "Sales"},
        ),
        (
            "databricks",
            "ontos",
            {"id": "p", "name": "Orders", "description": {"purpose": "Sales"}},
        ),
    ]
    for platform, service, native in cases:
        api, adapter = facade(platform, service)
        adapter.get_product.return_value = (
            {"product": native}
            if platform == "aws"
            else (
                SimpleNamespace(data=native) if platform == "openmetadata" else native
            )
        )
        result = api.get("p")
        assert result["product"] == {
            "id": "p",
            "name": "Orders",
            "description": "Sales",
        }
        assert "native" not in result


def test_listing_without_product_id_remains_a_listing():
    api, adapter = facade("aws")
    adapter.search_products.return_value = {
        "items": [{"listingId": "listing", "name": "A"}],
        "next_cursor": None,
        "complete": True,
    }
    result = api.products(scope="listings")
    assert result["items"] == [{"id": None, "listing_id": "listing", "name": "A"}]
    assert "no product ID" in result["warnings"][-1]


@pytest.mark.parametrize(
    "platform,service,extra",
    [
        ("aws", None, ["--scope", "inventory"]),
        ("openmetadata", None, []),
        ("databricks", "ontos", []),
    ],
)
def test_same_cli_list_and_get_across_platforms(
    platform, service, extra, monkeypatch, tmp_path, capsys
):
    from open_data_products.integrations import _catalog_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    api, adapter = facade(platform, service)
    native = {"id": "p", "name": "Product", "description": "Example"}
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    if platform == "aws":
        adapter.search_products.return_value = {
            "items": [native],
            "next_cursor": None,
            "complete": True,
        }
        adapter.get_product.return_value = {"product": native}
    elif platform == "openmetadata":
        adapter.list_products.return_value = SimpleNamespace(
            products=[native], after=None
        )
        adapter.get_product.return_value = SimpleNamespace(data=native)
    else:
        adapter.list_products.return_value = [native]
        adapter.get_product.return_value = native
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda config, connection: (None, adapter.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    assert main(["catalog", "list", "--json"] + extra) == 0
    assert json.loads(capsys.readouterr().out)["items"] == [
        {"id": "p", "name": "Product"}
    ]
    assert main(["catalog", "get", "--id", "p", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["product"] == {
        "id": "p",
        "name": "Product",
        "description": "Example",
    }


def test_aws_revision_asset_and_schema_use_shared_facade():
    api, adapter = facade("aws")
    adapter.get_product.return_value = {
        "product": {
            "id": "p",
            "name": "P",
            "revision": "2",
            "formsOutput": [{"formName": "Business", "content": "{}"}],
            "glossaryTerms": ["term-1"],
            "items": [{"identifier": "a", "itemType": "ASSET", "revision": "4"}],
        }
    }
    result = api.get("p", revision="2")
    assert result["revision"] == "2"
    assert result["metadata_forms"][0]["formName"] == "Business"
    assert result["glossary_terms"] == ["term-1"]
    assert result["assets"] == [{"id": "a", "type": "ASSET", "revision": "4"}]
    adapter.get_product.assert_called_once_with(product_id="p", revision="2")
    adapter.list_revisions.return_value = {
        "items": [{"revision": "2"}],
        "complete": False,
        "next_cursor": "next",
    }
    assert api.revisions("p")["next_cursor"] == "next"
    adapter.list_revisions.assert_called_once_with(
        product_id="p", cursor=None, max_pages=1
    )
    adapter.get_asset.return_value = {"asset": {"id": "a", "name": "Asset"}}
    assert api.asset("a", revision="4")["asset"]["id"] == "a"
    adapter.get_asset.assert_called_once_with(asset_id="a", revision="4")
    adapter.get_glue_table.return_value = {
        "database": "db",
        "table": "orders",
        "columns": [{"Name": "id"}],
    }
    assert api.schema("db", "orders", catalog_id="123")["columns"][0]["Name"] == "id"
    adapter.get_glue_table.assert_called_once_with(
        database="db", table="orders", catalog_id="123"
    )


def test_unsupported_extra_operations_are_explicit():
    api, _ = facade("openmetadata")
    for operation in (
        lambda: api.get("p", revision="1"),
        lambda: api.revisions("p"),
        lambda: api.asset("a"),
        lambda: api.schema("d", "t"),
    ):
        with pytest.raises(IntegrationError, match="not supported"):
            operation()


def test_aws_extra_reads_use_shared_cli(tmp_path, monkeypatch, capsys):
    from datetime import datetime, timezone
    from open_data_products.integrations import _catalog_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    api, adapter = facade("aws")
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    adapter.get_product.return_value = {
        "product": {"id": "p", "name": "P", "items": [{"identifier": "a"}]}
    }
    adapter.list_revisions.return_value = {
        "items": [
            {"revision": "2", "createdAt": datetime(2026, 1, 1, tzinfo=timezone.utc)}
        ],
        "complete": False,
        "next_cursor": "next",
    }
    adapter.get_asset.return_value = {"asset": {"id": "a", "revision": "4"}}
    adapter.get_glue_table.return_value = {
        "database": "db",
        "table": "t",
        "columns": [],
    }
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda config, connection: (None, adapter.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    cases = [
        (["get", "--id", "p", "--revision", "2"], "assets"),
        (["revisions", "--id", "p"], "items"),
        (["asset", "--id", "a", "--revision", "4"], "asset"),
        (["schema", "--database", "db", "--table", "t"], "columns"),
    ]
    for args, key in cases:
        assert main(["catalog"] + args + ["--json"]) == 0
        assert key in json.loads(capsys.readouterr().out)
    assert main(["catalog", "revisions", "--id", "p"]) == 0
    assert "More results" in capsys.readouterr().out
    adapter.list_revisions.return_value = {
        "items": [],
        "complete": True,
        "next_cursor": None,
    }
    assert main(["catalog", "revisions", "--id", "p"]) == 0
    assert "No revisions found." in capsys.readouterr().out
    assert not (tmp_path / ".open-data-products" / "activity.log").exists()


def test_catalog_aws_commands_obey_activity_log_settings(tmp_path, monkeypatch, capsys):
    from open_data_products.integrations import _catalog_cli

    (tmp_path / "recipes.config.yaml").write_text("recipes: {}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", raising=False)
    _, adapter = facade("aws")
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    adapter.search_products.return_value = {
        "items": [],
        "complete": True,
        "next_cursor": None,
    }
    monkeypatch.setattr(
        _catalog_cli, "_select", lambda config, connection: (None, adapter.profile)
    )
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    assert main(["catalog", "list", "--scope", "inventory", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["complete"]
    assert (tmp_path / ".open-data-products" / "activity.log").is_file()
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    (tmp_path / ".open-data-products" / "activity.log").unlink()
    assert main(["catalog", "list", "--scope", "inventory", "--json"]) == 0
    assert not (tmp_path / ".open-data-products" / "activity.log").exists()


def test_shared_compare_dispatches_existing_platform_operations():
    source = "schema: test\n"
    api, adapter = facade("databricks", "ontos")
    adapter.compare_product.return_value = {
        "source_validation": {"valid": True},
        "fields": [],
    }
    assert api.compare("p", source)["fields"] == []
    adapter.compare_product.assert_called_once_with(source, product_id="p")
    with pytest.raises(IntegrationError, match="English"):
        api.compare("p", source, language="fi")
    api, adapter = facade("openmetadata")
    adapter.compare_product.return_value = SimpleNamespace(
        to_dict=lambda: {"source_validation": {"valid": True}}
    )
    assert api.compare("p", source, domain="Finance", language="fi")[
        "source_validation"
    ]["valid"]
    adapter.compare_product.assert_called_once_with(
        source, product_id="p", domain="Finance", language="fi"
    )
    with pytest.raises(IntegrationError, match="domain"):
        api.compare("p", source)


def test_shared_draft_reuses_ontos_native_mapping():
    api, adapter = facade("databricks", "ontos")
    adapter.get_product.return_value = {"id": "p", "name": "Orders"}
    result = api.draft("p")
    assert result["draft"]["product"]["details"]["en"]["name"] == "Orders"
    assert not result["validation"]["valid"] and not result["complete"]


def test_mcp_export_rejects_aws_only_options_for_other_platforms(monkeypatch, tmp_path):
    from open_data_products.mcp import _catalog
    from open_data_products.mcp.server import handle

    _, adapter = facade("databricks", "ontos")
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    monkeypatch.setattr(_catalog, "_select", lambda *args: ("config", adapter.profile))
    monkeypatch.setattr(_catalog, "open_integration", lambda profile: adapter)
    target = tmp_path / "draft.yaml"
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "catalog_export",
                "arguments": {
                    "product_id": "any",
                    "output": str(target),
                    "format": "odps-draft",
                    "language": "fi",
                    "approved": True,
                },
            },
        }
    )["result"]
    assert result["isError"]
    assert not target.exists()
    adapter.get_product.assert_not_called()


@pytest.mark.parametrize(
    "aws_args,catalog_args",
    [
        (
            ["products", "list", "--scope", "inventory", "--limit", "4"],
            ["list", "--scope", "inventory", "--limit", "4"],
        ),
        (
            ["products", "search", "sales", "--scope", "listings", "--cursor", "next"],
            ["search", "sales", "--scope", "listings", "--cursor", "next"],
        ),
        (
            ["products", "get", "--id", "p", "--revision", "2"],
            ["get", "--id", "p", "--revision", "2"],
        ),
        (
            ["products", "revisions", "--id", "p", "--cursor", "next"],
            ["revisions", "--id", "p", "--cursor", "next"],
        ),
        (
            ["assets", "get", "--id", "a", "--revision", "2"],
            ["asset", "--id", "a", "--revision", "2"],
        ),
        (
            ["schema", "get", "--database", "db", "--table", "t", "--catalog-id", "c"],
            ["schema", "--database", "db", "--table", "t", "--catalog-id", "c"],
        ),
    ],
)
def test_aws_cli_matches_shared_catalog(aws_args, catalog_args, monkeypatch, capsys):
    from open_data_products.integrations import _catalog_cli

    profile = SimpleNamespace(platform="aws")
    adapter = Mock()
    adapter.__enter__ = Mock(return_value=adapter)
    adapter.__exit__ = Mock(return_value=None)
    facade_mock = Mock()
    for method in ("products", "get", "revisions", "asset", "schema"):
        getattr(facade_mock, method).return_value = {"result": method}
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr(_catalog_cli, "_select", lambda *args: (None, profile))
    monkeypatch.setattr(_catalog_cli, "open_integration", lambda profile: adapter)
    monkeypatch.setattr(_catalog_cli, "CatalogFacade", lambda adapter: facade_mock)

    assert main(["catalog"] + catalog_args + ["--json"]) == 0
    expected_output = json.loads(capsys.readouterr().out)
    expected_call = facade_mock.mock_calls[-1]
    facade_mock.reset_mock()
    assert main(["aws"] + aws_args + ["--json"]) == 0
    assert json.loads(capsys.readouterr().out) == expected_output
    assert facade_mock.mock_calls == [expected_call]


def test_aws_cli_rejects_non_aws_connection(monkeypatch, capsys):
    from open_data_products.integrations import _catalog_cli

    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr(
        _catalog_cli,
        "_select",
        lambda *args: (None, SimpleNamespace(platform="datahub")),
    )
    monkeypatch.setattr(
        _catalog_cli,
        "open_integration",
        lambda profile: pytest.fail("unexpected connection"),
    )
    assert main(["aws", "products", "get", "--id", "p", "--json"]) == 1
    assert "Select an AWS connection" in capsys.readouterr().out
