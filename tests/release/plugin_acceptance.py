"""Installed-wheel release checks. See docs/releases/1.0-readiness.md."""

import base64
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sysconfig
import threading
import time
from wsgiref.simple_server import make_server

import pytest
from open_data_products import discover_plugins


def sdk(workspace, *args, status=0, stdin=None):
    command = Path(sysconfig.get_path("scripts")) / "open-data-products"
    if os.name == "nt":
        command = command.with_suffix(".exe")
    result = subprocess.run(
        [str(command), *map(str, args)],
        cwd=workspace,
        input=stdin or "",
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=os.name == "posix",
    )
    # Activation inputs are transient. Keep subsequent assertions on public results.
    assert result.returncode == status, (args[:2], result.returncode)
    return json.loads(result.stdout if status == 0 else result.stderr)


def assets(distribution, skill):
    return (
        Path(sysconfig.get_path("data"))
        / "share/open-data-products"
        / distribution
        / "skills"
        / skill
        / "assets"
    )


def test_duckdb_works_without_activation(tmp_path):
    plugins = {item["id"]: item for item in discover_plugins()}
    assert plugins["odp-duckdb"]["status"] == "declared"
    sdk(tmp_path, "duckdb", "setup", "--json")
    parquet = assets("odp-duckdb", "odp-duckdb-inspect") / "orders.parquet"
    result = sdk(
        tmp_path, "duckdb", "inspect", parquet, "--date-column", "order_date", "--json"
    )
    assert result["row_count"] == 4
    assert result["date_coverage"]["non_null_count"] == 3


@pytest.fixture
def license_service(tmp_path, monkeypatch):
    # The external service is an explicit prerequisite for this opt-in suite.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from licensing_service.server import Service

    product = "professional-great-expectations"
    issuer = Ed25519PrivateKey.generate()
    service = Service(
        str(tmp_path / "test.sqlite3"),
        secrets.token_hex(16),
        {product: "pro_test"},
        signing_key=issuer,
        require_device=True,
    )
    subscription = "sub_releasecheck"

    paid_through = int(time.time()) + 3600

    def subscription_status(sub, requested_product):
        assert (sub, requested_product) == (subscription, product)
        return paid_through

    # Substitute only the billing provider. Exercise actual issuance,
    # activation, challenge/authorization, signed leases and revocation.
    monkeypatch.setattr(service, "check_subscription", subscription_status)
    ca = tmp_path / "loopback-cert.pem"
    key = tmp_path / "loopback-key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(ca),
        ],
        capture_output=True,
        check=True,
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(ca, key)
    outage = threading.Event()

    def app(environ, start_response):
        if outage.is_set():
            start_response("503 Service Unavailable", [("Content-Type", "text/plain")])
            return [b"unavailable"]
        return service.app(environ, start_response)

    with make_server("127.0.0.1", 0, app) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.setenv("SSL_CERT_FILE", str(ca))
            monkeypatch.setenv("NO_PROXY", "127.0.0.1")
            monkeypatch.setenv(
                "MAYSANO_LICENSE_STORE_DIR", str(tmp_path / "credentials")
            )
            monkeypatch.setenv(
                "MAYSANO_LICENSE_STORE_PASSPHRASE", secrets.token_urlsafe(32)
            )
            monkeypatch.setenv(
                "PROFESSIONAL_GREAT_EXPECTATIONS_LICENSE_URL",
                f"https://127.0.0.1:{server.server_port}",
            )
            monkeypatch.setenv(
                "PROFESSIONAL_GREAT_EXPECTATIONS_LICENSE_PUBLIC_KEY",
                base64.b64encode(issuer.public_key().public_bytes_raw()).decode(
                    "ascii"
                ),
            )
            yield service, subscription, product, outage
        finally:
            server.shutdown()
            thread.join()


def test_commercial_workflow_requires_an_active_license(tmp_path, license_service):
    service, subscription, product, outage = license_service
    plugins = {item["id"]: item for item in discover_plugins()}
    assert plugins[product]["status"] == "declared"
    assert plugins["odp-duckdb"]["status"] == "declared"
    files = assets(product, "odp-gx-validate")
    operation = (
        "great-expectations",
        "run",
        files / "product.yaml",
        "--batch",
        files / "passing.csv",
        "--json",
    )
    sdk(tmp_path, "great-expectations", "config", "init", "--workspace", tmp_path)
    sdk(tmp_path, "great-expectations", "setup", "--offline", "--json")
    assert "not activated" in sdk(tmp_path, *operation, status=1)["error"].lower()
    key = service.issue(subscription, product=product)
    activation = sdk(
        tmp_path, "great-expectations", "license", "activate", stdin=key + "\n"
    )
    assert activation["activated"]
    report = sdk(tmp_path, *operation)
    assert (
        report["dimensions"]["completeness"]["rules"][0]["metrics"]["non_null_percent"]
        == 99
    )
    outage.set()
    assert sdk(tmp_path, *operation)["status"] == "passed"
    outage.clear()
    service.revoke(subscription, product)
    assert "denied" in sdk(tmp_path, *operation, status=1)["error"].lower()
    outage.set()
    assert sdk(tmp_path, *operation, status=1)["error"]
