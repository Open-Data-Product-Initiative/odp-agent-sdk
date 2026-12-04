"""Loopback HTTPS integration tests for Databricks workspace transport."""

import json
import shutil
import ssl
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from urllib.parse import parse_qs, urlsplit

import pytest

from open_data_products import DatabricksMarketplaceAdapter, UnityCatalogAdapter
from open_data_products.integrations.config import ConnectionProfile, IntegrationError
from open_data_products.integrations import _databricks_workspace as db


@pytest.fixture
def https_service(tmp_path, monkeypatch):
    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("OpenSSL is required to generate an ephemeral loopback certificate")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    config = tmp_path / "openssl.cnf"
    config.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=localhost\n[v3]\nsubjectAltName=DNS:localhost\n"
    )
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-config",
            str(config),
        ],
        check=True,
        capture_output=True,
    )
    state = {"catalogs": {}, "listing": None, "requests": [], "fail_status": None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, data=None, headers=None):
            raw = json.dumps(data or {}).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def dispatch(self):
            target = urlsplit(self.path)
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            data = json.loads(body) if body else None
            state["requests"].append(
                {
                    "method": self.command,
                    "path": target.path,
                    "query": parse_qs(target.query),
                    "authorization": self.headers.get("Authorization"),
                    "body": data,
                }
            )
            if self.headers.get("Authorization") != "Bearer loopback-test":
                return self.reply(401, {"error": "never reveal response body"})
            if target.path == "/api/redirect":
                return self.reply(
                    302,
                    headers={
                        "Location": "https://localhost:%d/api/trap"
                        % self.server.server_port
                    },
                )
            if target.path == "/api/fail":
                return self.reply(
                    state["fail_status"] or 503, {"secret": "do-not-print"}
                )
            if target.path == "/api/malformed":
                raw = b"not-json secret-response"
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            base = "/api/2.1/unity-catalog/catalogs"
            if target.path == base and self.command == "GET":
                return self.reply(200, {"catalogs": [], "next_page_token": "cursor"})
            if target.path == base and self.command == "POST":
                state["catalogs"][data["name"]] = data
                return self.reply(201, data)
            if target.path.startswith(base + "/"):
                name = target.path.rsplit("/", 1)[1]
                if name not in state["catalogs"]:
                    return self.reply(404)
                if self.command == "PATCH":
                    state["catalogs"][name].update(data)
                elif self.command == "DELETE":
                    del state["catalogs"][name]
                    return self.reply(200)
                return self.reply(200, state["catalogs"][name])
            if target.path == "/api/2.0/marketplace-provider/providers/provider1":
                return self.reply(
                    200, {"provider": {"id": "provider1", "name": "Provider"}}
                )
            if (
                target.path == "/api/2.0/marketplace-provider/listings"
                and self.command == "GET"
            ):
                return self.reply(200, {"listings": []})
            if (
                target.path == "/api/2.0/marketplace-provider/listing"
                and self.command == "POST"
            ):
                state["listing"] = {"id": "listing1", **data["listing"]}
                return self.reply(200, {"listing_id": "listing1"})
            if target.path == "/api/2.0/marketplace-provider/listings/listing1":
                if state["listing"] is None:
                    return self.reply(404)
                if self.command == "PUT":
                    state["listing"] = data["listing"]
                elif self.command == "DELETE":
                    state["listing"] = None
                    return self.reply(200)
                return self.reply(200, {"listing": state["listing"]})
            return self.reply(404)

        do_GET = dispatch
        do_POST = dispatch
        do_PATCH = dispatch
        do_PUT = dispatch
        do_DELETE = dispatch

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(key))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fake_core = ModuleType("databricks.sdk.core")

    class Config:
        def __init__(self, **kwargs):
            assert kwargs["host"].startswith("https://localhost:")

        def authenticate(self):
            return {"Authorization": "Bearer loopback-test"}

    fake_core.Config = Config
    monkeypatch.setitem(sys.modules, "databricks.sdk.core", fake_core)
    monkeypatch.setattr(db.certifi, "where", lambda: str(cert))
    origin = "https://localhost:%d" % server.server_port
    try:
        yield origin, state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _profile(origin, service):
    return ConnectionProfile(
        name=service,
        platform="databricks",
        base_url=origin,
        token_env="",
        workspace_url=origin,
        read_only=False,
        databricks_service=service,
    )


def test_real_https_unity_and_marketplace_read(https_service):
    origin, state = https_service
    with UnityCatalogAdapter(_profile(origin, "unity-catalog")) as unity:
        page = unity.list_catalogs(size=2)
        assert page["items"] == [] and page["next_page_token"] == "cursor"
    with DatabricksMarketplaceAdapter(_profile(origin, "marketplace")) as market:
        assert market.list_listings(scope="provider")["items"] == []
    assert all(r["method"] == "GET" for r in state["requests"])
    assert all(r["authorization"] == "Bearer loopback-test" for r in state["requests"])


def test_real_https_redirect_is_not_followed(https_service):
    origin, state = https_service
    client = db.DatabricksWorkspace(_profile(origin, "marketplace"))
    with pytest.raises(db.DatabricksAPIError) as failure:
        client.request("GET", "/api/redirect")
    assert failure.value.status == 302
    assert not any(r["path"] == "/api/trap" for r in state["requests"])


@pytest.mark.parametrize("status", [400, 403, 404, 408, 429, 500, 503])
def test_real_https_failures_are_sanitized_and_never_retried(https_service, status):
    origin, state = https_service
    state["fail_status"] = status
    client = db.DatabricksWorkspace(_profile(origin, "unity-catalog"))
    with pytest.raises(db.DatabricksAPIError) as failure:
        client.request("GET", "/api/fail")
    assert failure.value.status == status
    assert "do-not-print" not in str(failure.value)
    assert sum(r["path"] == "/api/fail" for r in state["requests"]) == 1


def test_real_https_malformed_response_is_sanitized(https_service):
    origin, state = https_service
    client = db.DatabricksWorkspace(_profile(origin, "marketplace"))
    with pytest.raises(IntegrationError) as failure:
        client.request("GET", "/api/malformed")
    assert "secret-response" not in str(failure.value)
    assert len(state["requests"]) == 1
