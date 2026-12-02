"""AWS discovery configuration and read-only behavior."""

import json
from unittest.mock import Mock

import pytest
import yaml

from open_data_products import (
    AWSDiscovery,
    AWSDiscoveryError,
    load_integration_config,
    open_integration,
)
from open_data_products.cli import main
from open_data_products.integrations.config import ConfigurationError
from open_data_products.mcp.server import handle


class Session:
    region_name = "us-east-1"

    def __init__(self, clients):
        self.clients = clients

    def client(self, name, **kwargs):
        assert kwargs["region_name"] == "us-east-1"
        return self.clients[name]


@pytest.fixture
def connection(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "aws",
                "connections": {
                    "aws": {
                        "platform": "aws",
                        "region": "us-east-1",
                        "domain": "dzd-example",
                        "profile": "dev",
                        "read_only": True,
                    }
                },
            }
        )
    )
    return path


def test_named_config_and_injected_session(connection):
    profile = load_integration_config(connection).select()
    assert (profile.aws_region, profile.aws_domain, profile.aws_profile) == (
        "us-east-1",
        "dzd-example",
        "dev",
    )
    client = Mock()
    client.get_data_product.return_value = {
        "id": "p1",
        "name": "Orders",
        "ResponseMetadata": {"RequestId": "x"},
    }
    service = AWSDiscovery.from_connection(
        str(connection), session=Session({"datazone": client})
    )
    assert service.get_product(product_id="p1")["product"] == {
        "id": "p1",
        "name": "Orders",
    }
    client.get_data_product.assert_called_once_with(
        domainIdentifier="dzd-example", identifier="p1"
    )
    assert service.capabilities()["writes"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("read_only", False),
        ("region", "bad region"),
        ("profile", "secret/value"),
        ("access_key", "value"),
    ],
)
def test_invalid_configuration_rejected(connection, field, value):
    root = yaml.safe_load(connection.read_text())
    root["connections"]["aws"][field] = value
    connection.write_text(yaml.safe_dump(root))
    with pytest.raises(ConfigurationError):
        load_integration_config(connection)


def test_factory_and_missing_region(connection, monkeypatch):
    import open_data_products.integrations.aws as aws

    factory = Mock(return_value="service")
    monkeypatch.setattr(aws.AWSDiscovery, "from_profile", factory)
    assert open_integration(load_integration_config(connection).select()) == "service"
    factory.assert_called_once()
    with pytest.raises(AWSDiscoveryError) as e:
        AWSDiscovery(session=type("S", (), {"region_name": None})())
    assert e.value.category == "configuration"


def test_inventory_paging_and_scope():
    client = Mock()
    client.search.side_effect = [
        {"items": [{"dataProductItem": {"id": "a"}}], "nextToken": "next"},
        {"items": [{"dataProductItem": {"id": "b"}}]},
    ]
    service = AWSDiscovery(session=Session({"datazone": client}))
    result = service.search_products(
        domain="dzd-example", scope="inventory", project="project", query="sales"
    )
    assert [x["id"] for x in result["items"]] == ["a", "b"]
    assert result["complete"] and result["pages"] == 2
    assert client.search.call_args_list[1].kwargs["nextToken"] == "next"
    assert client.search.call_args_list[0].kwargs["searchScope"] == "DATA_PRODUCT"
    assert [x[0] for x in client.method_calls] == ["search", "search"]


def test_inventory_uses_configured_owning_project(connection):
    root = yaml.safe_load(connection.read_text())
    root["connections"]["aws"]["project"] = "project-1"
    connection.write_text(yaml.safe_dump(root))
    client = Mock()
    client.search.return_value = {"items": []}
    service = AWSDiscovery.from_connection(
        str(connection), session=Session({"datazone": client})
    )
    service.search_products(scope="inventory")
    assert client.search.call_args.kwargs["owningProjectIdentifier"] == "project-1"


def test_inventory_requires_project_but_listings_do_not():
    client = Mock()
    client.search_listings.return_value = {"items": []}
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError, match="project ID"):
        service.search_products(domain="dzd-test", scope="inventory")
    client.search.assert_not_called()
    service.search_products(domain="dzd-test", scope="listings")
    assert "owningProjectIdentifier" not in client.search_listings.call_args.kwargs


def test_listing_filters_assets_and_truncation():
    client = Mock()
    client.search_listings.return_value = {
        "items": [
            {"assetListing": {"listingId": "a"}},
            {"dataProductListing": {"listingId": "p"}},
        ],
        "nextToken": "more",
    }
    result = AWSDiscovery(session=Session({"datazone": client})).search_products(
        domain="dzd-example", scope="listings", max_pages=1
    )
    assert (
        result["items"] == [{"listingId": "p"}]
        and not result["complete"]
        and result["pages"] == 1
    )


def test_pagination_repeated_token_and_invalid_page():
    client = Mock()
    service = AWSDiscovery(session=Session({"datazone": client}))
    client.search.return_value = {"items": [], "nextToken": "again"}
    with pytest.raises(AWSDiscoveryError, match="pagination"):
        service.search_products(domain="d", scope="inventory", project="project")
    client.search.return_value = {"items": {}}
    with pytest.raises(AWSDiscoveryError, match="unexpected"):
        service.search_products(domain="d", scope="inventory", project="project")
    with pytest.raises(AWSDiscoveryError):
        service.search_products(
            domain="d", scope="inventory", project="project", max_pages=0
        )


@pytest.mark.parametrize(
    "code,category",
    [
        ("AccessDeniedException", "permission"),
        ("ExpiredTokenException", "credentials"),
        ("ThrottlingException", "throttling"),
        ("ResourceNotFoundException", "not_found"),
        ("EntityNotFoundException", "not_found"),
        ("ValidationException", "configuration"),
        ("Other", "aws_error"),
    ],
)
def test_errors_are_classified_without_remote_details(code, category):
    class RemoteError(Exception):
        response = {"Error": {"Code": code, "Message": "sensitive"}}

    client = Mock()
    client.get_data_product.side_effect = RemoteError("sensitive")
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError) as e:
        service.get_product(domain="d", product_id="p")
    assert e.value.category == category and "sensitive" not in str(e.value)


@pytest.mark.parametrize(
    "operation,expected",
    [
        ("get_data_product", "project membership"),
        ("search", "project membership"),
        ("get_asset", "project membership"),
        ("search_listings", "catalog access"),
        ("get_domain", "domain access"),
        ("get_table", "Glue table access"),
    ],
)
def test_denied_reads_offer_operation_specific_guidance(operation, expected):
    class Denied(Exception):
        response = {"Error": {"Code": "AccessDeniedException", "Message": "SECRET"}}

    client = Mock()
    getattr(client, operation).side_effect = Denied("SECRET")
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError) as error:
        service._call(client, operation)
    message = str(error.value)
    assert error.value.category == "permission"
    assert expected in message and "administrator" in message
    assert "SECRET" not in message


def test_missing_product_guidance_does_not_claim_absence():
    class Missing(Exception):
        response = {"Error": {"Code": "ResourceNotFoundException"}}

    client = Mock()
    client.get_data_product.side_effect = Missing("PRIVATE-ID")
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError) as error:
        service.get_product(domain="d", product_id="PRIVATE-ID")
    assert "region" in str(error.value) and "access" in str(error.value)
    assert "PRIVATE-ID" not in str(error.value)


def test_expired_credentials_mention_sso_and_workload_credentials():
    class Expired(Exception):
        response = {"Error": {"Code": "ExpiredTokenException"}}

    client = Mock()
    client.get_data_product.side_effect = Expired("SECRET")
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError) as error:
        service.get_product(domain="d", product_id="p")
    message = str(error.value)
    assert "connect" in message and "credential provider" in message
    assert "SECRET" not in message


def test_mcp_permission_failure_keeps_safe_recovery_guidance(monkeypatch):
    class Denied(Exception):
        response = {"Error": {"Code": "AccessDeniedException", "Message": "SECRET"}}

    client = Mock()
    client.get_data_product.side_effect = Denied("SECRET")
    service = AWSDiscovery(session=Session({"datazone": client}))
    service.domain = "dzd-test"
    monkeypatch.setattr(AWSDiscovery, "from_connection", Mock(return_value=service))
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "aws_get_product",
                "arguments": {"config": "connections.yaml", "product_id": "p"},
            },
        },
        read_only=True,
    )["result"]
    message = json.loads(result["content"][0]["text"])["message"]
    assert result["isError"]
    assert "project membership" in message and "administrator" in message
    assert "SECRET" not in message


@pytest.mark.parametrize(
    "name,category,hint",
    [
        ("NoCredentialsError", "configuration", "configure AWS credentials"),
        ("ProfileNotFound", "configuration", "profile"),
        ("NoRegionError", "configuration", "region"),
        ("EndpointConnectionError", "network", "network"),
        ("UnknownOperationError", "unsupported", "dependency"),
    ],
)
def test_local_aws_failures_offer_safe_recovery(name, category, hint):
    from open_data_products.integrations.aws import _error

    exc = type(name, (Exception,), {})("SECRET")
    error = _error(exc)
    assert error.category == category
    assert hint in str(error) and "SECRET" not in str(error)


def test_diagnose(connection):
    dz = Mock()
    dz.get_domain.return_value = {"status": "AVAILABLE"}
    sts = Mock()
    sts.get_caller_identity.return_value = {"Account": "123", "Arn": "arn:example"}
    service = AWSDiscovery.from_connection(
        str(connection), session=Session({"sts": sts, "datazone": dz})
    )
    assert service.check_connection()["domain_status"] == "AVAILABLE"
    dz.get_domain.assert_called_once_with(identifier="dzd-example")


def test_mcp_named_connection_returns_summary(monkeypatch):
    service = Mock()
    service.domain = "dzd-example"
    service.get_product.return_value = {
        "region": "us-east-1",
        "domain": "dzd-example",
        "product": {
            "id": "p",
            "name": "Product",
            "formsOutput": [{"content": "sensitive"}],
            "items": [{"identifier": "a"}],
        },
    }
    monkeypatch.setattr(AWSDiscovery, "from_connection", Mock(return_value=service))
    response = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "aws_get_product",
                "arguments": {"connection": "aws", "product_id": "p"},
            },
        },
        read_only=True,
    )
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["product"]["asset_count"] == 1
    assert "sensitive" not in json.dumps(payload)


def test_revisions_asset_and_glue_are_read_only():
    dz = Mock()
    dz.list_data_product_revisions.side_effect = [
        {"items": [{"revision": "1"}], "nextToken": "n"},
        {"items": [{"revision": "2"}]},
    ]
    dz.get_asset.return_value = {"id": "a", "ResponseMetadata": {}}
    glue = Mock()
    glue.get_table.return_value = {
        "Table": {
            "StorageDescriptor": {"Columns": [{"Name": "order", "Type": "string"}]},
            "PartitionKeys": [],
        }
    }
    service = AWSDiscovery(session=Session({"datazone": dz, "glue": glue}))
    revisions = service.list_revisions(domain="d", product_id="p")
    assert revisions["complete"] and len(revisions["items"]) == 2
    assert service.get_asset(domain="d", asset_id="a", revision="1")["asset"] == {
        "id": "a"
    }
    result = service.get_glue_table(database="db", table="orders")
    assert result["columns"][0]["Name"] == "order"
    assert [call[0] for call in dz.method_calls] == [
        "list_data_product_revisions",
        "list_data_product_revisions",
        "get_asset",
    ]
    assert [call[0] for call in glue.method_calls] == ["get_table"]


def test_boto_model_stubber_real_request_shapes():
    boto3 = pytest.importorskip("boto3")
    from botocore.stub import Stubber

    session = boto3.Session(
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        region_name="us-east-1",
    )
    client = session.client("datazone")
    stub = Stubber(client)
    stub.add_response(
        "search",
        {
            "items": [
                {
                    "dataProductItem": {
                        "id": "p1",
                        "name": "Product",
                        "domainId": "dzd-test",
                        "owningProjectId": "project",
                    }
                }
            ]
        },
        {
            "domainIdentifier": "dzd-test",
            "searchScope": "DATA_PRODUCT",
            "owningProjectIdentifier": "project",
            "maxResults": 50,
        },
    )
    stub.add_response(
        "get_data_product",
        {
            "id": "p1",
            "domainId": "dzd-test",
            "revision": "1",
            "name": "Product",
            "owningProjectId": "project",
            "status": "CREATED",
        },
        {"domainIdentifier": "dzd-test", "identifier": "p1"},
    )
    wrapped = Session({"datazone": client})
    with stub:
        service = AWSDiscovery(session=wrapped)
        assert (
            service.search_products(
                domain="dzd-test", scope="inventory", project="project"
            )["items"][0]["id"]
            == "p1"
        )
        assert (
            service.get_product(domain="dzd-test", product_id="p1")["product"]["name"]
            == "Product"
        )
        stub.assert_no_pending_responses()


def test_guided_add_edit_and_status(tmp_path, monkeypatch, capsys):
    from open_data_products import _config_setup as setup

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    answers = iter(["7", "aws", "us-east-1", "dzd-test", "project", "1", "dev", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert main(["config", "connections", "add"]) == 0
    assert load_integration_config("connections.yaml").select().aws_profile == "dev"
    capsys.readouterr()
    assert main(["config", "connections", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["connections"][0]["supported"]
    status = setup.config_status()
    assert status["connections"][0]["mode"] == "read-only"
    answers = iter(["", "", "", "1", "-", "y"])
    assert main(["config", "connections", "edit", "--name", "aws"]) == 0
    assert load_integration_config("connections.yaml").select().aws_profile is None


def test_mcp_search_uses_bounded_summary(monkeypatch):
    service = Mock()
    service.domain = "dzd-test"
    service.search_products.return_value = {
        "items": [{"id": "p", "name": "Product", "description": "private"}],
        "complete": True,
    }
    monkeypatch.setattr(AWSDiscovery, "from_connection", Mock(return_value=service))
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "aws_search_products",
                "arguments": {"scope": "inventory", "connection": "aws"},
            },
        },
        read_only=True,
    )
    payload = json.loads(result["result"]["content"][0]["text"])
    assert payload["items"] == [{"id": "p", "name": "Product"}]
    assert service.search_products.call_args.kwargs["max_pages"] == 2


def test_missing_dependency_and_invalid_connections(monkeypatch, tmp_path):
    import builtins

    real_import = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name == "boto3":
            raise ImportError("missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    with pytest.raises(AWSDiscoveryError, match="optional extra"):
        AWSDiscovery(region="us-east-1")
    with pytest.raises(AWSDiscoveryError) as e:
        AWSDiscovery.from_connection(str(tmp_path / "missing"))
    assert e.value.category == "configuration"


def test_revision_and_schema_invalid_responses_are_not_silent():
    dz = Mock()
    glue = Mock()
    service = AWSDiscovery(session=Session({"datazone": dz, "glue": glue}))
    dz.list_data_product_revisions.return_value = {"items": [], "nextToken": "n"}
    with pytest.raises(AWSDiscoveryError, match="pagination"):
        service.list_revisions(domain="d", product_id="p")
    dz.list_data_product_revisions.return_value = {"items": {}}
    with pytest.raises(AWSDiscoveryError, match="unexpected"):
        service.list_revisions(domain="d", product_id="p")
    dz.search.return_value = {"items": [{"newVariant": {}}]}
    with pytest.raises(AWSDiscoveryError, match="unknown search"):
        service.search_products(domain="d", scope="inventory", project="project")
    glue.get_table.return_value = {"Table": {"StorageDescriptor": "invalid"}}
    with pytest.raises(AWSDiscoveryError, match="schema"):
        service.get_glue_table(database="d", table="t")
    glue.get_table.return_value = {"Table": {}}
    with pytest.raises(AWSDiscoveryError, match="no supported storage"):
        service.get_glue_table(database="d", table="t")
    glue.get_table.return_value = {"Table": {"StorageDescriptor": {}}}
    with pytest.raises(AWSDiscoveryError, match="no supported column"):
        service.get_glue_table(database="d", table="t")
    with pytest.raises(AWSDiscoveryError):
        service.get_glue_table(database="", table="t")


def test_search_rejects_invalid_cursors_and_malformed_items():
    client = Mock()
    service = AWSDiscovery(session=Session({"datazone": client}))
    for cursor in ("", 1):
        with pytest.raises(AWSDiscoveryError, match="cursor"):
            service.search_products(
                domain="d", scope="inventory", project="p", cursor=cursor
            )
    for item in (None, {"dataProductItem": None}):
        client.search.return_value = {"items": [item]}
        with pytest.raises(AWSDiscoveryError, match="unexpected"):
            service.search_products(domain="d", scope="inventory", project="p")


def test_invalid_aws_response_and_client_failure_are_sanitized():
    client = Mock()
    client.get_data_product.return_value = None
    service = AWSDiscovery(session=Session({"datazone": client}))
    with pytest.raises(AWSDiscoveryError) as error:
        service.get_product(domain="d", product_id="p")
    assert error.value.category == "unsupported"
    service.session.client = Mock(side_effect=RuntimeError("private details"))
    with pytest.raises(AWSDiscoveryError) as error:
        service.get_product(domain="d", product_id="p")
    assert "private details" not in str(error.value)


def test_direct_mcp_aws_options_and_conflicting_configuration(monkeypatch):
    from open_data_products.mcp._aws import _service

    service = Mock()
    factory = Mock(return_value=service)
    monkeypatch.setattr("open_data_products.mcp._aws.AWSDiscovery", factory)
    assert _service({"domain": "d", "region": "us-east-1"}) == (service, "d")
    factory.assert_called_once_with(region="us-east-1", profile=None)
    with pytest.raises(AWSDiscoveryError, match="not both"):
        _service({"connection": "aws", "domain": "d"})


def test_search_and_revision_continuation_cursor():
    client = Mock()
    client.search.side_effect = [
        {"items": [], "nextToken": "page-2"},
        {"items": [{"dataProductItem": {"id": "p"}}]},
    ]
    client.list_data_product_revisions.side_effect = [
        {"items": [], "nextToken": "revision-2"},
        {"items": [{"revision": "2"}]},
    ]
    service = AWSDiscovery(session=Session({"datazone": client}))
    first = service.search_products(
        domain="d", scope="inventory", project="project", max_pages=1
    )
    second = service.search_products(
        domain="d", scope="inventory", project="project", cursor=first["next_cursor"]
    )
    assert (
        not first["complete"] and second["complete"] and second["items"][0]["id"] == "p"
    )
    first_revision = service.list_revisions(domain="d", product_id="p", max_pages=1)
    second_revision = service.list_revisions(
        domain="d", product_id="p", cursor=first_revision["next_cursor"]
    )
    assert not first_revision["complete"] and second_revision["complete"]
    assert (
        client.list_data_product_revisions.call_args.kwargs["nextToken"] == "revision-2"
    )


def test_empty_optional_search_items_are_valid():
    client = Mock()
    client.search.return_value = {}
    result = AWSDiscovery(session=Session({"datazone": client})).search_products(
        domain="d", scope="inventory", project="project"
    )
    assert result["items"] == [] and result["complete"]


def test_connect_aws_with_real_connection_check_contract(
    connection, tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setattr(
        AWSDiscovery,
        "diagnose",
        lambda self, domain: {
            "region": self.region,
            "domain": domain,
            "domain_status": "AVAILABLE",
        },
    )
    monkeypatch.setattr(
        AWSDiscovery,
        "__init__",
        lambda self, **kwargs: setattr(self, "region", kwargs["region"]),
    )
    assert main(["connect", "aws", "--config", str(connection), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "connected"
