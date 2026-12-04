"""Offline Unity Catalog and Marketplace integration tests."""

import json
from types import SimpleNamespace
from urllib.error import URLError

import pytest

from open_data_products.integrations.config import (
    IntegrationError,
    load_integration_config,
)
from open_data_products.integrations import _databricks_workspace as db


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def request(self, method, path, *, query=None, body=None):
        self.calls.append((method, path, query, body))
        return self.result


def test_workspace_profiles_without_ontos_url(tmp_path):
    config = tmp_path / "connections.yaml"
    config.write_text("""version: 1
connections:
  uc:
    platform: databricks
    service: unity-catalog
    workspace_url: https://workspace.example
    auth: {type: oauth_browser}
  market:
    platform: databricks
    service: marketplace
    workspace_url: https://workspace.example
    auth: {type: oauth_browser}
""")
    profiles = load_integration_config(config)
    assert profiles.select("uc").workspace_url == "https://workspace.example"
    assert profiles.select("market").databricks_service == "marketplace"
    assert profiles.select("uc").read_only


def test_unity_paging_preserves_empty_page_cursor_and_redacts_extra():
    client = FakeClient({"tables": [], "next_page_token": "next"})
    result = db.unity_tables(client, "catalog", "schema", size=2)
    assert result["items"] == [] and result["next_page_token"] == "next"
    assert client.calls[0][2]["omit_properties"] == "true"
    client.result = {
        "tables": [
            {"name": "t", "full_name": "c.s.t", "storage_location": "s3://private"}
        ]
    }
    result = db.unity_tables(client, "catalog", "schema")
    assert result["items"] == [{"name": "t", "full_name": "c.s.t"}]
    with pytest.raises(IntegrationError):
        db.unity_catalogs(client, size=101)


def test_unity_get_and_compare_contract(tmp_path):
    contract = tmp_path / "contract.yaml"
    contract.write_text("""models:
  events:
    fields:
      id: {type: string, required: true}
      score: {type: int}
      missing: {type: string}
""")
    client = FakeClient(
        {
            "name": "events",
            "full_name": "c.s.events",
            "storage_location": "secret",
            "columns": [
                {"name": "id", "type_text": "STRING", "nullable": False},
                {"name": "score", "type_text": "BIGINT", "nullable": True},
                {"name": "other", "type_text": "STRING"},
            ],
        }
    )
    result = db.compare_contract(client, "c.s.events", str(contract))
    assert result["fields"][0]["type"] == "matched"
    assert result["fields"][1]["type"] == "unverified"
    assert result["fields"][2]["status"] == "missing"
    assert result["extra_columns"] == ["other"]
    assert "secret" not in json.dumps(result)
    client.result = {"name": "events"}
    with pytest.raises(IntegrationError, match="unverified"):
        db.compare_contract(client, "c.s.events", str(contract))


def test_marketplace_scope_and_non_disclosure():
    client = FakeClient(
        {
            "listings": [
                {
                    "id": "id1",
                    "summary": {"name": "list", "status": "DRAFT"},
                    "secret": "do not expose",
                }
            ],
            "next_page_token": "more",
        }
    )
    result = db.marketplace_list(client, scope="provider")
    assert result["items"] == [{"id": "id1", "name": "list", "status": "DRAFT"}]
    assert client.calls[0][1] == "/api/2.0/marketplace-provider/listings"
    db.marketplace_list(client, scope="consumer")
    assert client.calls[1][1] == "/api/2.1/marketplace-consumer/listings"
    assert "do not expose" not in json.dumps(result)


def test_cli_dispatch_with_existing_ontos_profile(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products.integrations import _databricks_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    profile = SimpleNamespace(
        platform="databricks", workspace_url="https://workspace.example"
    )
    monkeypatch.setattr(_databricks_cli, "_select", lambda *a: ("config", profile))
    monkeypatch.setattr(
        _databricks_cli,
        "DatabricksWorkspace",
        lambda p: FakeClient({"catalogs": [{"name": "main"}]}),
    )
    assert main(["databricks", "unity-catalog", "catalogs", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["name"] == "main"
    monkeypatch.setattr(
        _databricks_cli,
        "DatabricksWorkspace",
        lambda p: FakeClient({"listings": [{"id": "a", "summary": {"name": "data"}}]}),
    )
    assert main(["databricks", "marketplace", "listings", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["id"] == "a"


def test_setup_adds_workspace_only_connection(tmp_path, monkeypatch, capsys):
    from open_data_products import _config_setup

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_config_setup.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(_config_setup.sys.stdout, "isatty", lambda: True)
    choices = iter(["6", "uc", "https://workspace.example", "read-only"])
    monkeypatch.setattr(_config_setup, "_prompt", lambda *a, **k: next(choices))
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    assert _config_setup.run_connections_add() == 0
    selected = load_integration_config(tmp_path / "connections.yaml").select("uc")
    assert selected.databricks_service == "unity-catalog" and selected.read_only
    assert "Ontos app URL" not in capsys.readouterr().out
    _config_setup.run_connections_list(as_json=True)
    assert json.loads(capsys.readouterr().out)["connections"][0]["supported"]


def test_connection_adapter_checks_expected_service(monkeypatch):
    from open_data_products.integrations.adapter import open_integration
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        name="market",
        platform="databricks",
        base_url="https://workspace.example",
        token_env="",
        workspace_url="https://workspace.example",
        databricks_service="marketplace",
    )
    client = FakeClient({"listings": []})
    monkeypatch.setattr(db, "DatabricksWorkspace", lambda p: client)
    with open_integration(profile) as adapter:
        assert adapter.check_connection()["status"] == "connected"
    assert client.calls[0][1] == "/api/2.1/marketplace-consumer/listings"


def test_sql_statement_status_is_bounded_and_excludes_results():
    client = FakeClient(
        {
            "statement_id": "statement-1",
            "status": {"state": "FAILED", "error": {"message": "sensitive log"}},
            "result": {"data_array": [["private data"]]},
        }
    )
    result = db.statement_status(client, "statement-1")
    assert result["state"] == "FAILED"
    assert "sensitive" not in json.dumps(result) and "private data" not in json.dumps(
        result
    )
    with pytest.raises(IntegrationError, match="statement ID"):
        db.statement_status(client, "../bad")


def test_ontos_commands_reject_workspace_only_profiles_before_auth(
    tmp_path, monkeypatch, capsys
):
    from open_data_products.cli import main
    from open_data_products.integrations import _ontos_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    profile = SimpleNamespace(platform="databricks", databricks_service="unity-catalog")
    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("config", profile))
    monkeypatch.setattr(
        _ontos_cli,
        "open_integration",
        lambda p: pytest.fail("Must reject before authentication"),
    )
    assert main(["databricks", "ontos", "products", "list", "--json"]) == 1
    assert "not an Ontos" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize(
    "url",
    [
        "http://workspace.example",
        "https://user:secret@workspace.example",
        "https://workspace.example/path",
        "https://workspace.example?token=secret",
        "https://workspace.example/#fragment",
        "https://workspace.example:bad",
        "//workspace.example",
        "https://",
    ],
)
def test_public_workspace_adapter_rejects_non_https_origin_before_auth(
    url, monkeypatch
):
    import sys
    from types import ModuleType
    from open_data_products.integrations.config import ConnectionProfile

    core = ModuleType("databricks.sdk.core")
    core.Config = lambda **kwargs: pytest.fail(
        "Invalid origins must be rejected before authentication"
    )
    monkeypatch.setitem(sys.modules, "databricks.sdk.core", core)
    profile = ConnectionProfile(
        name="bad",
        platform="databricks",
        base_url="https://workspace.example",
        token_env="",
        workspace_url=url,
        databricks_service="unity-catalog",
    )
    with pytest.raises(IntegrationError, match="HTTPS origin"):
        db.DatabricksWorkspace(profile)


def test_workspace_without_optional_sdk_explains_installation(monkeypatch):
    import sys
    from open_data_products.integrations.config import ConnectionProfile

    monkeypatch.setitem(sys.modules, "databricks.sdk.core", None)
    profile = ConnectionProfile(
        name="test",
        platform="databricks",
        base_url="https://workspace.example",
        token_env="",
        workspace_url="https://workspace.example",
        databricks_service="unity-catalog",
    )
    with pytest.raises(IntegrationError, match="pip install.*databricks"):
        db.DatabricksWorkspace(profile)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_workspace_transport_refuses_writes_even_for_writable_profiles(method):
    client = object.__new__(db.DatabricksWorkspace)
    client.profile = SimpleNamespace(read_only=False)
    client._auth = SimpleNamespace(
        authenticate=lambda: pytest.fail("must not authenticate")
    )
    with pytest.raises(IntegrationError, match="read-only"):
        client.request(method, "/api/test")


def test_workspace_transport_refuses_get_with_a_body():
    client = object.__new__(db.DatabricksWorkspace)
    with pytest.raises(IntegrationError, match="read-only"):
        client.request("GET", "/api/test", body={"x": "y"})


@pytest.mark.parametrize(
    "service,object_type",
    [
        ("unity-catalog", "catalogs"),
        ("unity-catalog", "schemas"),
        ("unity-catalog", "tables"),
        ("marketplace", "listings"),
    ],
)
@pytest.mark.parametrize("action", ["create", "update", "delete"])
def test_write_commands_are_not_registered(
    service, object_type, action, tmp_path, monkeypatch
):
    from open_data_products.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    with pytest.raises(SystemExit) as exc:
        main(["databricks", service, object_type, action])
    assert exc.value.code == 2


def test_public_adapters_are_read_only():
    from open_data_products import DatabricksMarketplaceAdapter, UnityCatalogAdapter

    for cls in (UnityCatalogAdapter, DatabricksMarketplaceAdapter):
        for name in ("execute_change", "review_change", "create_draft", "review_draft"):
            assert not hasattr(cls, name)


def test_marketplace_get_respects_scope_and_filters_data():
    client = FakeClient(
        {
            "listing": {
                "id": "listing-1",
                "summary": {"name": "Example"},
                "secret": "private",
            }
        }
    )
    consumer = db.marketplace_get(client, "listing-1")
    assert client.calls[-1][1] == "/api/2.1/marketplace-consumer/listings/listing-1"
    assert "private" not in json.dumps(consumer)
    db.marketplace_get(client, "listing-1", scope="provider")
    assert client.calls[-1][1] == "/api/2.0/marketplace-provider/listings/listing-1"
    with pytest.raises(IntegrationError):
        db.marketplace_get(client, "listing-1", scope="other")


def test_cli_reads_consumer_listing_and_unity_catalog(monkeypatch, tmp_path, capsys):
    from open_data_products.cli import main
    from open_data_products.integrations import _databricks_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr(
        _databricks_cli,
        "_select",
        lambda *a: ("config", SimpleNamespace(platform="databricks")),
    )
    client = FakeClient({"listing": {"id": "item", "summary": {"name": "Example"}}})
    monkeypatch.setattr(_databricks_cli, "DatabricksWorkspace", lambda p: client)
    assert (
        main(["databricks", "marketplace", "listings", "get", "--id", "item", "--json"])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["listing"]["id"] == "item"
    assert client.calls[-1][1] == "/api/2.1/marketplace-consumer/listings/item"
    client.result = {"name": "catalog", "storage_location": "private"}
    assert (
        main(
            [
                "databricks",
                "unity-catalog",
                "catalogs",
                "get",
                "--name",
                "catalog",
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["object"] == {"name": "catalog"}
