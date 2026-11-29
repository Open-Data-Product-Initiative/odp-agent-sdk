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


def test_ontos_transport_sends_expected_json_and_credentials_only_to_app(transport):
    transport._opener.response = Response(b'{"id":"one"}')
    assert transport._request("POST", "data-products", {"name": "product"}) == {
        "id": "one"
    }
    assert len(transport._opener.calls) == 1
    req, timeout = transport._opener.calls[0]
    assert req.full_url == "https://ontos.example.test/api/data-products"
    assert req.get_method() == "POST" and json.loads(req.data) == {"name": "product"}
    assert req.get_header("Authorization") == "Bearer test-secret"
    assert timeout == transport.profile.timeout_seconds
    assert (
        _NoRedirect().redirect_request(
            req, None, 302, "redirect", {}, "https://other.example.test"
        )
        is None
    )


@pytest.mark.parametrize(
    "fixture", ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"]
)
def test_ontos_adapter_roundtrips_odps_through_http_responses(transport, fixture):
    from open_data_products.integrations._ontos_mapping import map_odps_to_ontos

    original = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    ident = "034d89aa-4291-47fd-945c-f1b485b381ca"
    payload = dict(map_odps_to_ontos(original).payload, id=ident)
    transport._opener.response = Response(json.dumps(payload).encode())
    assert transport.create_product(payload)["id"] == ident
    assert transport.export_odps(ident) == original
    updated = dict(payload, name="Changed in Ontos")
    transport._opener.response = Response(json.dumps(updated).encode())
    assert transport.update_product(ident, updated)["name"] == "Changed in Ontos"
    expected = deepcopy(original)
    expected["product"]["details"]["en"]["name"] = "Changed in Ontos"
    assert transport.export_odps(ident) == expected
    transport._opener.response = Response(b"")
    transport.delete_product(ident)
    requests = [call[0] for call in transport._opener.calls]
    assert [req.get_method() for req in requests] == [
        "POST",
        "GET",
        "PUT",
        "GET",
        "DELETE",
    ]
    assert all(
        req.full_url.startswith("https://ontos.example.test/api/data-products")
        for req in requests
    )


def test_ontos_update_identity_mismatch_does_not_send(transport):
    with pytest.raises(IntegrationError, match="ID does not match"):
        transport.update_product(
            "034d89aa-4291-47fd-945c-f1b485b381ca", {"id": "another"}
        )
    assert transport._auth.calls == 0 and not transport._opener.calls


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_ontos_uncertain_http_write_never_retries_or_discloses_response(
    transport, status
):
    transport._opener.response = HTTPError(
        "https://ontos.example.test",
        status,
        "test-secret",
        {},
        io.BytesIO(b"test-secret"),
    )
    with pytest.raises(IntegrationError, match="outcome may be unknown") as exc:
        transport._request("POST", "data-products", {})
    assert str(status) in str(exc.value) and "test-secret" not in str(exc.value)
    assert len(transport._opener.calls) == 1


def test_ontos_rejected_write_reports_status_without_retry(transport):
    transport._opener.response = HTTPError(
        "https://ontos.example.test", 403, "private", {}, io.BytesIO(b"private")
    )
    with pytest.raises(IntegrationError, match="HTTP 403") as exc:
        transport._request("DELETE", "data-products/id")
    assert "private" not in str(exc.value) and "unknown" not in str(exc.value)
    assert len(transport._opener.calls) == 1


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_ontos_network_failure_does_not_retry_or_expose_secrets(transport, method):
    transport._opener.response = URLError("test-secret")
    with pytest.raises(IntegrationError) as exc:
        transport._request(method, "data-products", {})
    assert "test-secret" not in str(exc.value)
    assert ("outcome may be unknown" in str(exc.value)) == (method == "POST")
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


def test_ontos_unreadable_write_response_is_unknown_without_retry(transport):
    transport._opener.response = Response(b"not JSON")
    with pytest.raises(IntegrationError, match="outcome may be unknown"):
        transport._request("POST", "data-products", {})
    assert len(transport._opener.calls) == 1


def test_ontos_authentication_failure_does_not_send_or_expose_details(transport):
    def fail():
        raise ValueError("test-secret")

    transport._auth.authenticate = fail
    with pytest.raises(IntegrationError, match="authentication failed") as exc:
        transport._request("GET", "data-products")
    assert "test-secret" not in str(exc.value) and not transport._opener.calls


@pytest.mark.parametrize(
    "response",
    [{}, {"created": 1, "created_ids": ["invalid"]}, {"created": 2, "created_ids": []}],
)
def test_ontos_unconfirmed_contract_import_warns_against_retry(transport, response):
    transport._opener.response = Response(json.dumps(response).encode())
    with pytest.raises(IntegrationError, match="inspect Ontos before retrying"):
        transport.import_odcs({"kind": "DataContract"})
    assert len(transport._opener.calls) == 1


def test_ontos_oversized_write_response_reports_unknown_outcome(transport):
    transport._opener.response = Response(b"x" * (5 * 1024 * 1024 + 1))
    with pytest.raises(IntegrationError, match="outcome may be unknown"):
        transport._request("POST", "data-products", {})
    assert len(transport._opener.calls) == 1


def test_ontos_oversized_read_does_not_claim_a_write(transport):
    transport._opener.response = Response(b"x" * (5 * 1024 * 1024 + 1))
    with pytest.raises(IntegrationError, match="response exceeds") as exc:
        transport._request("GET", "data-products")
    assert "write" not in str(exc.value)
    assert len(transport._opener.calls) == 1
