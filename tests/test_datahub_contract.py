"""DataHub ODCS review and ingestion behavior."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from open_data_products.integrations.config import ConnectionProfile, IntegrationError
from open_data_products.integrations.datahub import DataHubAdapter
from open_data_products.integrations import _datahub_contract as contract

SOURCE = (
    Path(__file__).parent
    / "fixtures/external_contract_sources/datacontract-cli/tests/fixtures/lint/valid-3.1.0.odcs.yaml"
).read_text()
URN = "urn:li:dataProduct:one"


@pytest.fixture
def adapter(monkeypatch):
    result = DataHubAdapter(
        ConnectionProfile(
            "catalog", "datahub", "https://example.org", "TOKEN", read_only=False
        )
    )
    monkeypatch.setattr(contract, "_validate_source", lambda source: None)
    monkeypatch.setattr(contract.shutil, "which", lambda name: "/test/datahub")
    monkeypatch.setattr(contract, "_ensure_dataset_absent", lambda *args: None)
    monkeypatch.setattr(
        contract,
        "_snapshot",
        lambda *args: (
            "/path",
            {"name": "Product", "assets": [], "customProperties": {}},
            "1",
        ),
    )
    return result


def test_review_contract_documents_targets_and_preserves_source(adapter):
    review = adapter.review_contract_import(SOURCE, product_id=URN)
    assert review["logical_datasets"] == [
        "urn:li:dataset:(urn:li:dataPlatform:odcs,valid_odcs.shipments2,PROD)"
    ]
    assert review["source_sha256"] and review["executable"]


def test_ingestion_links_only_verified_datasets(adapter, monkeypatch):
    calls = []
    monkeypatch.setattr(contract, "_run_ingest", lambda *args: calls.append("ingest"))
    monkeypatch.setattr(
        contract, "_verify_dataset", lambda *args: calls.append("verify")
    )
    monkeypatch.setattr(
        adapter, "_write", lambda path, params, body: calls.append(body)
    )
    review = adapter.review_contract_import(SOURCE, product_id=URN)
    result = adapter.import_contract(
        SOURCE, product_id=URN, reviewed_sha256=review["review_sha256"]
    )
    assert result["status"] == "ingested_and_linked"
    assert calls[:2] == ["ingest", "verify"]
    assert calls[2]["headers"]["If-Version-Match"] == "1"
    assert (
        calls[2]["value"]["assets"][0]["destinationUrn"]
        == review["logical_datasets"][0]
    )
    assert calls[2]["value"]["customProperties"]["odcsSdkSource"] == SOURCE


def test_ingestion_failure_does_not_claim_product_link(adapter, monkeypatch):
    monkeypatch.setattr(
        contract,
        "_run_ingest",
        lambda *args: (_ for _ in ()).throw(IntegrationError("ingestion uncertain")),
    )
    monkeypatch.setattr(
        adapter, "_write", lambda *args: pytest.fail("unexpected product write")
    )
    review = adapter.review_contract_import(SOURCE, product_id=URN)
    with pytest.raises(IntegrationError, match="ingestion uncertain"):
        adapter.import_contract(
            SOURCE, product_id=URN, reviewed_sha256=review["review_sha256"]
        )


def test_ingestion_recipe_uses_environment_token_and_no_retry(adapter, monkeypatch):
    import yaml

    monkeypatch.setenv("TOKEN", "private-secret")

    def run(args, **kwargs):
        recipe = Path(args[-1]).read_text()
        assert "private-secret" not in recipe
        assert kwargs["env"]["ODPS_DATAHUB_INGEST_TOKEN"] == "private-secret"
        config = yaml.safe_load(recipe)
        assert config["source"]["type"] == "odcs"
        assert config["source"]["config"]["strict_validation"] is True
        assert config["sink"]["config"]["retry_max_times"] == 0
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(contract.subprocess, "run", run)
    contract._run_ingest(adapter, SOURCE, "/test/datahub")


def test_existing_logical_dataset_blocks_ingestion(adapter, monkeypatch):
    monkeypatch.undo()
    adapter = DataHubAdapter(
        ConnectionProfile(
            "catalog", "datahub", "https://example.org", "TOKEN", read_only=False
        )
    )
    monkeypatch.setattr(
        adapter,
        "_get",
        lambda path, params: {
            "responses": {
                params["urns"]: {"aspects": {"datasetProperties": {"value": {}}}}
            }
        },
    )
    with pytest.raises(IntegrationError, match="already exists"):
        contract._ensure_dataset_absent(adapter, "urn:li:dataset:existing")


def test_contract_cli_review_and_execution(tmp_path, monkeypatch, capsys):
    import json
    from open_data_products.cli import main
    from open_data_products.integrations import _datahub_cli

    class FakeAdapter:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def review_contract_import(self, source, *, product_id):
            return {"review_sha256": "digest", "product_id": product_id}

        def import_contract(self, source, *, product_id, reviewed_sha256):
            return {"status": "linked", "review_sha256": reviewed_sha256}

    class Config:
        def select(self, name):
            return ConnectionProfile(
                "catalog", "datahub", "https://example.org", "TOKEN", read_only=False
            )

    monkeypatch.setattr(_datahub_cli, "load_integration_config", lambda path: Config())
    monkeypatch.setattr(_datahub_cli, "open_integration", lambda profile: FakeAdapter())
    source = tmp_path / "contract.yaml"
    source.write_text(SOURCE)
    args = [
        "datahub",
        "products",
        "contract-import",
        "--id",
        URN,
        "--input",
        str(source),
        "--json",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["review_sha256"] == "digest"
    assert main(args + ["--execute"]) == 1
    capsys.readouterr()
    assert main(args + ["--execute", "--reviewed-sha256", "digest"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "linked"
