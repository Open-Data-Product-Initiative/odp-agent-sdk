"""Exercise Ontos transport failures without a live service or credentials."""

import io
import json
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
import yaml

from open_data_products.integrations.config import ConnectionProfile, IntegrationError
from open_data_products.integrations.ontos import OntosAdapter, _NoRedirect


@pytest.fixture
def transport():
    class Auth:
        calls = 0

        def authenticate(self):
            self.calls += 1
            return {"Authorization": "Bearer test-secret"}

    class Opener:
        def __init__(self):
            self.calls = []
            self.response = None

        def open(self, request, timeout):
            self.calls.append((request, timeout))
            if isinstance(self.response, Exception):
                raise self.response
            return self.response

    adapter = object.__new__(OntosAdapter)
    adapter.profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://ontos.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    adapter._auth = Auth()
    adapter._opener = Opener()
    adapter._closed = False
    return adapter


class Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, maximum):
        return self.body[:maximum]


@pytest.mark.parametrize("method", ["GET"])
def test_ontos_network_failure_does_not_retry_or_expose_secrets(transport, method):
    transport._opener.response = URLError("test-secret")
    with pytest.raises(IntegrationError) as exc:
        transport._request(method, "data-products")
    assert "test-secret" not in str(exc.value)
    assert "outcome may be unknown" not in str(exc.value)
    assert len(transport._opener.calls) == 1


def test_ontos_read_only_and_closed_connections_do_not_authenticate_or_send(transport):
    from dataclasses import replace

    transport.profile = replace(transport.profile, read_only=True)
    with pytest.raises(IntegrationError, match="read.only"):
        transport._request("POST", "data-products", {})
    assert transport._auth.calls == 0 and not transport._opener.calls
    transport.close()
    with pytest.raises(IntegrationError, match="closed"):
        transport._request("GET", "data-products")
    assert transport._auth.calls == 0 and not transport._opener.calls


def test_ontos_authentication_failure_does_not_send_or_expose_details(transport):
    def fail():
        raise ValueError("test-secret")

    transport._auth.authenticate = fail
    with pytest.raises(IntegrationError, match="authentication failed") as exc:
        transport._request("GET", "data-products")
    assert "test-secret" not in str(exc.value) and not transport._opener.calls


def test_ontos_oversized_read_does_not_claim_a_write(transport):
    transport._opener.response = Response(b"x" * (5 * 1024 * 1024 + 1))
    with pytest.raises(IntegrationError, match="response exceeds") as exc:
        transport._request("GET", "data-products")
    assert "write" not in str(exc.value)
    assert len(transport._opener.calls) == 1


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_ontos_writes_are_blocked_even_when_profile_is_writable(transport, method):
    with pytest.raises(IntegrationError, match="Ontos.*read-only"):
        transport._request(method, "data-products", {"name": "never sent"})
    assert transport._auth.calls == 0 and not transport._opener.calls


def test_ontos_get_with_body_is_blocked(transport):
    with pytest.raises(IntegrationError, match="read-only"):
        transport._request("GET", "data-products", {})
    assert transport._auth.calls == 0 and not transport._opener.calls


def test_ontos_adapter_only_advertises_reads():
    adapter = object.__new__(OntosAdapter)
    assert adapter.capabilities()["writes"] == "not supported"
    for name in (
        "create_product",
        "update_product",
        "delete_product",
        "create_product_version",
        "import_odcs",
    ):
        assert not hasattr(adapter, name)


def test_ontos_get_transport_sends_one_authenticated_request(transport):
    transport._opener.response = Response(b'[{"id":"product"}]')
    assert transport.list_products() == [{"id": "product"}]
    request, timeout = transport._opener.calls[0]
    assert request.get_method() == "GET"
    assert request.get_header("Authorization") == "Bearer test-secret"
    assert timeout == transport.profile.timeout_seconds


@pytest.mark.parametrize(
    "fixture", ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"]
)
def test_ontos_reads_preserved_odps_source_without_writes(transport, fixture):
    from open_data_products.integrations._ontos_mapping import map_odps_to_ontos

    original = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    ident = "034d89aa-4291-47fd-945c-f1b485b381ca"
    native = dict(map_odps_to_ontos(original).payload, id=ident)
    transport._opener.response = Response(json.dumps(native).encode())
    assert transport.export_odps(ident) == original
    assert [req.get_method() for req, _ in transport._opener.calls] == ["GET"]


def test_ontos_read_redirect_is_not_followed(transport):
    transport._opener.response = HTTPError(
        "https://ontos.example.test",
        302,
        "redirect",
        {"Location": "https://other.example.test"},
        io.BytesIO(b"private"),
    )
    with pytest.raises(IntegrationError, match="HTTP 302") as exc:
        transport._request("GET", "data-products")
    assert "private" not in str(exc.value)
    assert len(transport._opener.calls) == 1
    request = transport._opener.calls[0][0]
    assert (
        _NoRedirect().redirect_request(
            request, None, 302, "redirect", {}, "https://other.example.test"
        )
        is None
    )
