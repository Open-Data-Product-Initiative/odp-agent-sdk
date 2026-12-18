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
