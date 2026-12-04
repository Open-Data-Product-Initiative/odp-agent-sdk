"""DataHub read-only discovery and connection tests."""

import io
import json
from urllib.error import HTTPError

import pytest

from open_data_products import DataHubAdapter, load_integration_config, open_integration
from open_data_products.integrations.config import ConnectionProfile, IntegrationError
from open_data_products.integrations.openmetadata import PlatformError


@pytest.fixture
def profile():
    return ConnectionProfile(
        "catalog", "datahub", "https://datahub.example", "DATAHUB_TOKEN"
    )


def test_configuration_and_registry(tmp_path, monkeypatch):
    path = tmp_path / "connections.yaml"
    path.write_text("""version: 1
default_connection: catalog
connections:
  catalog:
    platform: datahub
    base_url: https://datahub.example
    auth:
      type: bearer_token
      token: {source: env, name: DATAHUB_TOKEN}
""")
    monkeypatch.delenv("DATAHUB_TOKEN", raising=False)
    profile = load_integration_config(path).select()
    assert profile.platform == "datahub" and profile.read_only
    with open_integration(profile) as adapter:
        assert isinstance(adapter, DataHubAdapter)
        assert (
            adapter.capabilities()["writes"]
            == "experimental_reviewed_create_update_delete"
        )


def test_openapi_transport_and_search(profile, monkeypatch):
    monkeypatch.setenv("DATAHUB_TOKEN", "secret-token")
    adapter = DataHubAdapter(profile)
    seen = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, limit):
            assert limit == 5 * 1024 * 1024 + 1
            return json.dumps(
                {
                    "entities": [
                        {
                            "urn": "urn:li:dataset:one",
                            "datasetKey": {"value": {"name": "Orders"}},
                            "datasetProperties": {
                                "value": {"description": "Order metadata"}
                            },
                        }
                    ]
                }
            ).encode()

    class Opener:
        def open(self, req, timeout):
            seen.append(req)
            assert timeout == 30
            return Response()

    adapter._opener = Opener()
    result = adapter.discover_context(query='orders "quoted"', limit=3)
    assert result["candidates"][0]["name"] == "Orders"
    assert result["incomplete"] and not result["errors"]
    assert len(seen) == 2
    from urllib.parse import parse_qs, urlsplit

    for req in seen:
        assert req.get_method() == "GET"
        assert urlsplit(req.full_url).path.startswith("/openapi/v3/entity/")
        assert parse_qs(urlsplit(req.full_url).query)["query"] == ['orders "quoted"']


def test_product_read_and_error_reporting(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    urn = "urn:li:dataProduct:abc"

    def get(path, params):
        assert path == "/openapi/entities/v1/latest"
        assert params["urns"] == urn
        return {
            "responses": {
                urn: {
                    "aspects": {
                        "dataProductProperties": {
                            "value": {
                                "name": "Revenue",
                                "assets": [{"destinationUrn": "urn:li:dataset:x"}],
                            }
                        }
                    }
                }
            }
        }

    monkeypatch.setattr(adapter, "_get", get)
    monkeypatch.setattr(
        adapter,
        "get_lineage",
        lambda asset_id, limit: {
            "asset_id": asset_id,
            "upstream": [],
            "downstream": [],
        },
    )
    result = adapter.discover_context(product_id=urn, limit=2)
    assert result["product"]["name"] == "Revenue"
    assert result["assets"][0]["id"] == "urn:li:dataset:x"
    monkeypatch.setattr(
        adapter,
        "_get",
        lambda *args: (_ for _ in ()).throw(PlatformError("request failed", 403)),
    )
    result = adapter.discover_context(query="sales")
    assert result["errors"][0]["status"] == 403 and result["incomplete"]


def test_invalid_inputs_and_http_errors(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    for kwargs in (
        {},
        {"query": " ", "limit": 1},
        {"query": "x", "limit": True},
        {"product_id": "abc"},
    ):
        with pytest.raises(IntegrationError):
            adapter.discover_context(**kwargs)
    monkeypatch.setenv("DATAHUB_TOKEN", "sensitive")

    class Opener:
        def open(self, req, timeout):
            raise HTTPError(req.full_url, 403, "sensitive", {}, io.BytesIO())

    adapter._opener = Opener()
    with pytest.raises(PlatformError, match="HTTP 403") as exc:
        adapter.check_connection()
    assert "sensitive" not in str(exc.value)
    adapter.close()
    with pytest.raises(IntegrationError, match="closed"):
        adapter.check_connection()


def test_product_domain_and_native_reads(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    calls = []

    def get(path, params):
        calls.append((path, params))
        if path.endswith("latest"):
            urn = params["urns"]
            return {
                "responses": {
                    urn: {
                        "urn": urn,
                        "aspects": {"datasetProperties": {"value": {"name": "orders"}}},
                    }
                }
            }
        kind = path.rsplit("/", 1)[-1]
        return {
            "entities": [
                {
                    "urn": "urn:li:" + kind + ":one",
                    kind + "Properties": {"value": {"name": "Example"}},
                }
            ]
        }

    monkeypatch.setattr(adapter, "_get", get)
    assert adapter.list_products(limit=5)[0]["name"] == "Example"
    assert (
        adapter.search_products("sales", limit=5)[0]["id"] == "urn:li:dataProduct:one"
    )
    assert adapter.list_domains(limit=5)[0]["name"] == "Example"
    native = adapter.get_native("urn:li:dataset:one")
    assert native["aspects"]["datasetProperties"]["value"]["name"] == "orders"
    assert "schemaMetadata" in calls[-1][1]["aspectNames"]
    with pytest.raises(IntegrationError):
        adapter.get_native("urn:li:corpuser:one")


def test_datahub_cli_uses_selected_adapter(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products.integrations import _datahub_cli

    class Adapter:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self, limit):
            return [{"id": "urn:li:dataProduct:one"}]

    monkeypatch.setattr(
        _datahub_cli,
        "load_integration_config",
        lambda path: type(
            "Config", (), {"select": lambda self, name: profile_for_cli()}
        )(),
    )
    monkeypatch.setattr(_datahub_cli, "open_integration", lambda profile: Adapter())
    assert (
        main(
            [
                "datahub",
                "products",
                "list",
                "--config",
                str(tmp_path / "c.yaml"),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)[0]["id"] == "urn:li:dataProduct:one"


def profile_for_cli():
    return ConnectionProfile("catalog", "datahub", "https://datahub.example", "TOKEN")


def test_product_search_odpc_is_valid_and_marks_bounded_page(profile, monkeypatch):
    from open_data_products.odpc.catalog import validate_catalog

    adapter = DataHubAdapter(profile)
    monkeypatch.setattr(
        adapter,
        "search_products",
        lambda query, limit: [
            {
                "id": "urn:li:dataProduct:revenue",
                "name": "Revenue",
                "description": "Revenue data",
            }
        ],
    )
    catalog = adapter.search_products_odpc("revenue", limit=10)
    assert validate_catalog(catalog).valid
    assert catalog["catalog"]["productReferences"][0]["productID"] == "revenue"
    assert catalog["catalog"]["metadata"]["x-source"]["complete"] is False


def test_datahub_product_pages_and_complete_catalog(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    calls = []

    def get(path, params):
        calls.append(params.copy())
        if params.get("scrollId") is None:
            return {
                "scrollId": "next",
                "entities": [
                    {
                        "urn": "urn:li:dataProduct:first",
                        "dataProductProperties": {"value": {"name": "First"}},
                    }
                ],
            }
        return {
            "scrollId": None,
            "entities": [
                {
                    "urn": "urn:li:dataProduct:second",
                    "dataProductProperties": {"value": {"name": "Second"}},
                }
            ],
        }

    monkeypatch.setattr(adapter, "_get", get)
    page = adapter.list_products_page(limit=2)
    assert page["next_cursor"] == "next"
    catalog = adapter.list_products_odpc(limit=2)
    assert len(catalog["catalog"]["productReferences"]) == 2
    assert catalog["catalog"]["metadata"]["x-source"]["complete"] is True
    assert calls[-1]["scrollId"] == "next"


def test_datahub_catalog_fails_on_repeated_cursor(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    monkeypatch.setattr(
        adapter, "_get", lambda path, params: {"scrollId": "same", "entities": []}
    )
    with pytest.raises(IntegrationError, match="cursor"):
        adapter.list_products_odpc(limit=2)


def test_domain_page_exposes_cursor(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    monkeypatch.setattr(
        adapter,
        "_get",
        lambda path, params: {
            "scrollId": "cursor",
            "entities": [
                {
                    "urn": "urn:li:domain:banking",
                    "domainProperties": {"value": {"name": "Banking"}},
                }
            ],
        },
    )
    page = adapter.list_domains_page(limit=1)
    assert page["domains"][0]["name"] == "Banking"
    assert page["next_cursor"] == "cursor"


def test_discovery_exposes_integrity_checked_preserved_contract(profile, monkeypatch):
    import hashlib

    adapter = DataHubAdapter(profile)
    source = "kind: DataContract\napiVersion: v3.1.0\n"
    urn = "urn:li:dataProduct:abc"
    properties = {
        "name": "Example",
        "customProperties": {
            "odcsSdkSource": source,
            "odcsSdkSourceSha256": hashlib.sha256(source.encode()).hexdigest(),
        },
    }
    monkeypatch.setattr(
        adapter,
        "_get",
        lambda path, params: {
            "responses": {
                urn: {"aspects": {"dataProductProperties": {"value": properties}}}
            }
        },
    )
    result = adapter.discover_context(product_id=urn)
    assert result["contracts"][0]["yaml"] == source
    properties["customProperties"]["odcsSdkSourceSha256"] = "bad"
    result = adapter.discover_context(product_id=urn)
    assert not result["contracts"] and result["errors"][0]["incomplete"]


def test_dataset_lineage_uses_bounded_openapi_relationships(profile, monkeypatch):
    adapter = DataHubAdapter(profile)
    calls = []

    def get(path, params):
        calls.append((path, params))
        return {
            "entities": [
                {"urn": "urn:li:dataset:other", "relationshipType": "DownstreamOf"}
            ],
            "total": 1,
        }

    monkeypatch.setattr(adapter, "_get", get)
    result = adapter.get_lineage("urn:li:dataset:one", limit=2)
    assert result["upstream"][0]["urn"] == "urn:li:dataset:other"
    assert calls[0][1]["direction"] == "OUTGOING"
    assert calls[1][1]["direction"] == "INCOMING"
    assert all(call[1]["count"] == 2 for call in calls)
