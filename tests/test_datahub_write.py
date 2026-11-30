"""Reviewed DataHub writes and preservation contracts."""

from pathlib import Path

import pytest

from open_data_products.integrations.config import ConnectionProfile, IntegrationError
from open_data_products.integrations.datahub import DataHubAdapter

SOURCE = (
    Path(__file__).parent
    / "fixtures/openmetadata_banking_poc/products/odps_product_campaign-eligibility.yaml"
).read_text()
DOMAIN = "urn:li:domain:banking"


@pytest.fixture
def adapter(monkeypatch):
    result = DataHubAdapter(
        ConnectionProfile(
            "catalog", "datahub", "https://example.org", "TOKEN", read_only=False
        )
    )

    def get(path, params):
        if path == "/openapi/entities/v1/latest":
            urn = params["urns"]
            return {
                "responses": {
                    urn: {
                        "urn": urn,
                        "aspects": {"domainProperties": {"value": {"name": "Banking"}}},
                    }
                }
            }
        return {
            "value": {"name": "Old", "description": "Before", "assets": []},
            "systemMetadata": {"version": "4"},
        }

    monkeypatch.setattr(result, "_get", get)
    return result


def test_review_create_binds_source_target_and_never_writes(adapter, monkeypatch):
    monkeypatch.setattr(
        adapter, "_write", lambda *a, **k: pytest.fail("unexpected write")
    )
    review = adapter.review_create(SOURCE, domain=DOMAIN)
    assert review["product_id"] == "urn:li:dataProduct:campaign-eligibility"
    assert review["write_enabled"] and review["compatible"]
    assert (
        review["review_sha256"]
        != adapter.review_create(SOURCE + "\n", domain=DOMAIN)["review_sha256"]
    )


def test_create_uses_conditional_create_and_preserves_source(adapter, monkeypatch):
    requests = []
    monkeypatch.setattr(
        adapter,
        "_write",
        lambda path, params, body: requests.append((path, params, body)),
    )
    monkeypatch.setattr(
        adapter,
        "get_native",
        lambda urn: {
            "urn": urn,
            "aspects": {
                "dataProductProperties": {"value": {"name": "Campaign Eligibility"}}
            },
        },
    )
    review = adapter.review_create(SOURCE, domain=DOMAIN)
    result = adapter.create_product(
        SOURCE, domain=DOMAIN, reviewed_sha256=review["review_sha256"]
    )
    assert result["status"] == "created"
    assert requests[0][1]["createEntityIfNotExists"] == "true"
    assert "odpsSdkSource" in requests[0][2][0]["aspect"]["customProperties"]
    assert requests[1][2]["headers"]["If-Version-Match"] == "-1"
    with pytest.raises(IntegrationError, match="review"):
        adapter.create_product(
            SOURCE + "\n", domain=DOMAIN, reviewed_sha256=review["review_sha256"]
        )


def test_reviewed_update_is_conditioned_on_aspect_version(adapter, monkeypatch):
    calls = []
    monkeypatch.setattr(
        adapter, "_write", lambda path, params, body: calls.append(body)
    )
    review = adapter.review_update("urn:li:dataProduct:one", title="New")
    result = adapter.update_product(
        "urn:li:dataProduct:one", title="New", reviewed_sha256=review["review_sha256"]
    )
    assert result["status"] == "updated"
    assert calls[0]["headers"]["If-Version-Match"] == "4"
    assert calls[0]["value"]["assets"] == []
    with pytest.raises(IntegrationError, match="review"):
        adapter.update_product(
            "urn:li:dataProduct:one",
            title="Changed",
            reviewed_sha256=review["review_sha256"],
        )


def test_read_only_blocks_create_and_update(adapter):
    adapter.profile = ConnectionProfile(
        "catalog", "datahub", "https://example.org", "TOKEN"
    )
    review = adapter.review_create(SOURCE, domain=DOMAIN)
    with pytest.raises(IntegrationError, match="read-only"):
        adapter.create_product(
            SOURCE, domain=DOMAIN, reviewed_sha256=review["review_sha256"]
        )


def test_export_preserved_source_and_tamper_detection(adapter, monkeypatch):
    review = adapter.review_create(SOURCE, domain=DOMAIN)
    from open_data_products.integrations._datahub_write import _create_candidate

    urn, properties = _create_candidate(SOURCE, "en")
    properties["name"] = "Revised name"
    monkeypatch.setattr(
        adapter,
        "get_native",
        lambda urn: {
            "urn": urn,
            "aspects": {"dataProductProperties": {"value": properties}},
        },
    )
    result = adapter.export_odps(review["product_id"])
    assert result["product"]["details"]["en"]["name"] == "Revised name"
    properties["customProperties"]["odpsSdkSourceSha256"] = "bad"
    with pytest.raises(IntegrationError, match="integrity"):
        adapter.export_odps(urn)


def test_delete_requires_fresh_review_and_confirmation(adapter, monkeypatch):
    state = {
        "urn": "urn:li:dataProduct:one",
        "aspects": {"dataProductProperties": {"value": {"name": "Example"}}},
    }
    monkeypatch.setattr(adapter, "get_native", lambda urn: state)
    calls = []
    monkeypatch.setattr(
        adapter, "_delete", lambda path, params: calls.append((path, params))
    )
    review = adapter.review_delete(state["urn"])
    with pytest.raises(IntegrationError, match="confirmation"):
        adapter.delete_product(
            state["urn"],
            reviewed_sha256=review["review_sha256"],
            confirm_permanent=False,
        )
    state["aspects"]["dataProductProperties"]["value"]["name"] = "Changed"
    with pytest.raises(IntegrationError, match="review"):
        adapter.delete_product(
            state["urn"],
            reviewed_sha256=review["review_sha256"],
            confirm_permanent=True,
        )
    assert not calls
    review = adapter.review_delete(state["urn"])
    adapter.delete_product(
        state["urn"], reviewed_sha256=review["review_sha256"], confirm_permanent=True
    )
    assert calls[0][1]["soft"] == "false"


def test_cli_review_and_execution_use_explicit_digest(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products.integrations import _datahub_cli

    class Adapter:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def review_create(self, source, **kwargs):
            return {"review_sha256": "digest"}

        def create_product(self, source, **kwargs):
            return {"status": "created", "review_sha256": kwargs["reviewed_sha256"]}

    class Config:
        def select(self, name):
            return ConnectionProfile(
                "c", "datahub", "https://example.org", "TOKEN", read_only=False
            )

    monkeypatch.setattr(_datahub_cli, "load_integration_config", lambda path: Config())
    monkeypatch.setattr(_datahub_cli, "open_integration", lambda profile: Adapter())
    source = tmp_path / "product.yaml"
    source.write_text(SOURCE)
    args = [
        "datahub",
        "products",
        "create",
        "--input",
        str(source),
        "--domain",
        DOMAIN,
        "--json",
    ]
    assert main(args) == 0
    assert '"review_sha256": "digest"' in capsys.readouterr().out
    assert main(args + ["--execute"]) == 1
    capsys.readouterr()
    assert main(args + ["--execute", "--reviewed-sha256", "digest"]) == 0
    assert '"status": "created"' in capsys.readouterr().out


def test_write_uses_body_precondition_and_rejects_unconfirmed_status(
    adapter, monkeypatch
):
    import json

    monkeypatch.setenv("TOKEN", "do-not-expose")
    sent = []

    class Response:
        status = 204

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            return b""

    class Opener:
        def open(self, request, timeout):
            sent.append(request)
            return Response()

    adapter._opener = Opener()
    with pytest.raises(IntegrationError, match="not confirmed") as exc:
        adapter._write(
            "/openapi/v3/entity/dataProduct/x/dataProductProperties",
            {"async": "false"},
            {"value": {"name": "X"}, "headers": {"If-Version-Match": "4"}},
        )
    assert "do-not-expose" not in str(exc.value)
    assert json.loads(sent[0].data)["headers"]["If-Version-Match"] == "4"
    assert sent[0].get_method() == "POST"


def test_version_change_invalidates_update_review(adapter, monkeypatch):
    review = adapter.review_update("urn:li:dataProduct:one", title="New")
    monkeypatch.setattr(
        adapter,
        "_get",
        lambda path, params: {
            "value": {"name": "Old"},
            "systemMetadata": {"version": "5"},
        },
    )
    monkeypatch.setattr(adapter, "_write", lambda *args: pytest.fail("stale write"))
    with pytest.raises(IntegrationError, match="review"):
        adapter.update_product(
            "urn:li:dataProduct:one",
            title="New",
            reviewed_sha256=review["review_sha256"],
        )


def test_domain_create_review_binds_parent_and_uses_create_guard(adapter, monkeypatch):
    calls = []
    monkeypatch.setattr(
        adapter, "_write", lambda path, params, body: calls.append((path, params, body))
    )
    review = adapter.review_domain_create(
        name="Markets", domain_id="markets", description="Trading", parent=DOMAIN
    )
    adapter.create_domain(
        name="Markets",
        domain_id="markets",
        description="Trading",
        parent=DOMAIN,
        reviewed_sha256=review["review_sha256"],
    )
    assert calls[0][1]["createEntityIfNotExists"] == "true"
    assert calls[0][2][0]["aspect"]["parentDomain"] == DOMAIN
    with pytest.raises(IntegrationError, match="review"):
        adapter.create_domain(
            name="Different",
            domain_id="markets",
            description="Trading",
            parent=DOMAIN,
            reviewed_sha256=review["review_sha256"],
        )


def test_failed_domain_assignment_reports_product_may_remain(adapter, monkeypatch):
    calls = []

    def write(path, params, body):
        calls.append(path)
        if len(calls) == 2:
            raise IntegrationError("request failed")

    monkeypatch.setattr(adapter, "_write", write)
    review = adapter.review_create(SOURCE, domain=DOMAIN)
    with pytest.raises(IntegrationError, match="Product creation was accepted"):
        adapter.create_product(
            SOURCE, domain=DOMAIN, reviewed_sha256=review["review_sha256"]
        )
    assert len(calls) == 2


def test_compare_product_reports_changed_source_paths(adapter, monkeypatch):
    source = _load_source_for_comparison()
    changed = _load_source_for_comparison()
    changed["product"]["details"]["en"]["name"] = "Changed"
    monkeypatch.setattr(adapter, "export_odps", lambda urn: changed)
    result = adapter.compare_product(
        SOURCE, product_id="urn:li:dataProduct:campaign-eligibility"
    )
    assert not result["matches"]
    assert "/product/details/en/name" in result["different_paths"]


def _load_source_for_comparison():
    from open_data_products.integrations.create import _load_unambiguous_yaml

    return _load_unambiguous_yaml(SOURCE)


def test_reviewed_assignments_preserve_existing_and_use_aspect_versions(
    adapter, monkeypatch
):
    from open_data_products.integrations.openmetadata import PlatformError

    calls = []

    def get(path, params):
        if path.endswith("/ownership"):
            return {
                "value": {
                    "owners": [{"owner": "urn:li:corpuser:old", "type": "DATAOWNER"}]
                },
                "systemMetadata": {"version": "3"},
            }
        if path.endswith("/globalTags"):
            raise PlatformError("missing", 404)
        if path.endswith("latest"):
            urn = params["urns"]
            return {
                "responses": {
                    urn: {"aspects": {params["aspectNames"][0]: {"value": {}}}}
                }
            }
        return {"value": {"name": "Product"}, "systemMetadata": {"version": "1"}}

    monkeypatch.setattr(adapter, "_get", get)
    monkeypatch.setattr(
        adapter, "_write", lambda path, params, body: calls.append((path, body))
    )
    urn = "urn:li:dataProduct:one"
    review = adapter.review_assignments(
        urn, owners=["urn:li:corpuser:new"], tags=["urn:li:tag:PII"]
    )
    result = adapter.assign_metadata(
        urn,
        owners=["urn:li:corpuser:new"],
        tags=["urn:li:tag:PII"],
        reviewed_sha256=review["review_sha256"],
    )
    assert result["status"] == "updated"
    assert calls[0][1]["headers"]["If-Version-Match"] == "3"
    assert len(calls[0][1]["value"]["owners"]) == 2
    assert calls[1][1]["headers"]["If-Version-Match"] == "-1"


def test_reviewed_domain_replacement_uses_aspect_precondition(adapter, monkeypatch):
    calls = []

    def get(path, params):
        if path.endswith("/domains"):
            return {
                "value": {
                    "domains": ["urn:li:domain:old"],
                    "domainAssociations": [{"domain": "urn:li:domain:old"}],
                },
                "systemMetadata": {"version": "9"},
            }
        if path.endswith("latest"):
            urn = params["urns"]
            return {
                "responses": {
                    urn: {
                        "aspects": {"domainProperties": {"value": {"name": "Banking"}}}
                    }
                }
            }
        return {"value": {"name": "Product"}, "systemMetadata": {"version": "2"}}

    monkeypatch.setattr(adapter, "_get", get)
    monkeypatch.setattr(
        adapter, "_write", lambda path, params, body: calls.append(body)
    )
    review = adapter.review_assignments("urn:li:dataProduct:one", domain=DOMAIN)
    adapter.assign_metadata(
        "urn:li:dataProduct:one", domain=DOMAIN, reviewed_sha256=review["review_sha256"]
    )
    assert calls[0]["headers"]["If-Version-Match"] == "9"
    assert calls[0]["value"] == {"domains": [DOMAIN]}
