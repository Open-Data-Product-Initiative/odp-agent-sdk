"""Ontos configuration, mapping, and reviewed CLI lifecycle."""

import json
from pathlib import Path

import pytest
import yaml

from open_data_products.cli import main
from open_data_products.integrations.config import (
    ConfigurationError,
    load_integration_config,
)


def test_ontos_profile_requires_https_origins(tmp_path):
    path = tmp_path / "connections.yaml"
    profile = {
        "platform": "databricks",
        "service": "ontos",
        "base_url": "https://app.example.test",
        "workspace_url": "https://workspace.example.test",
        "auth": {"type": "oauth_browser"},
    }
    path.write_text(yaml.safe_dump({"version": 1, "connections": {"ontos": profile}}))
    selected = load_integration_config(path).select("ontos")
    assert selected.read_only and selected.databricks_auth == "oauth_browser"
    profile["base_url"] = "https://example.test/path"
    path.write_text(yaml.safe_dump({"version": 1, "connections": {"ontos": profile}}))
    with pytest.raises(ConfigurationError, match="HTTPS origins"):
        load_integration_config(path)


def test_guided_ontos_setup_saves_browser_auth_without_credentials(
    tmp_path, monkeypatch
):
    from open_data_products import _config_setup

    monkeypatch.chdir(tmp_path)
    answers = iter(
        [
            "ontos",
            "https://workspace.example.test",
            "https://app.example.test",
            "read-write",
        ]
    )
    monkeypatch.setattr(_config_setup, "_prompt", lambda *args: next(answers))
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert _config_setup._setup_ontos_connection() == 0
    config = yaml.safe_load((tmp_path / "connections.yaml").read_text())
    assert config["connections"]["ontos"]["auth"] == {"type": "oauth_browser"}
    assert not config["connections"]["ontos"]["read_only"]
    assert not (tmp_path / ".env").exists()


def test_ontos_cli_reviewed_lifecycle(tmp_path, monkeypatch, capsys):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile

    product_id = "034d89aa-4291-47fd-945c-f1b485b381ca"
    store = {}
    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )

    class FakeAdapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return list(store.values())

        def get_product(self, ident):
            return dict(store[ident])

        def create_product(self, payload):
            result = dict(payload, id=product_id)
            store[product_id] = result
            return result

        def update_product(self, ident, payload):
            store[ident] = payload
            return payload

        def delete_product(self, ident):
            del store[ident]

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", FakeAdapter)
    fixture = (
        Path(__file__).parent
        / "fixtures/openmetadata_banking_poc/products/odps_product_product-holdings.yaml"
    )
    source = tmp_path / "product.yaml"
    source.write_text(fixture.read_text())
    prefix = ["databricks", "ontos", "products"]
    assert main(prefix + ["create", str(source), "--json"]) == 1
    review = json.loads(capsys.readouterr().out)
    assert not store and "product.details.en.status" in review["preserved"]
    assert (
        main(
            prefix
            + [
                "create",
                str(source),
                "--mode",
                "agent",
                "--execute",
                "--reviewed-sha256",
                "wrong",
            ]
        )
        == 1
    )
    assert "digest does not match" in json.loads(capsys.readouterr().out)["error"]
    assert not store
    original_review = _ontos_cli._review
    calls = []

    def changed_review(*args):
        result = original_review(*args)
        calls.append(1)
        if len(calls) == 2:
            result["review_sha256"] = "changed"
        return result

    with monkeypatch.context() as changed:
        changed.setattr(_ontos_cli, "_review", changed_review)
        assert main(prefix + ["create", str(source), "--mode", "agent"]) == 1
    assert "changed; review again" in json.loads(capsys.readouterr().out)["error"]
    assert not store
    with monkeypatch.context() as human:
        human.setattr(_ontos_cli.sys.stdin, "isatty", lambda: True)
        human.setattr(_ontos_cli.sys.stdout, "isatty", lambda: True)
        human.setattr("builtins.input", lambda _: "n")
        assert main(prefix + ["create", str(source), "--mode", "human"]) == 1
    capsys.readouterr()
    assert not store
    with monkeypatch.context() as human:
        human.setattr(_ontos_cli.sys.stdin, "isatty", lambda: True)
        human.setattr(_ontos_cli.sys.stdout, "isatty", lambda: True)

        def closed_input(_):
            raise EOFError

        human.setattr("builtins.input", closed_input)
        assert main(prefix + ["create", str(source), "--mode", "human"]) == 1
    capsys.readouterr()
    assert not store
    assert main(prefix + ["create", str(source), "--mode", "agent"]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert (
        result["id"] == product_id
        and _ontos_cli._source_id(result) == "product-holdings"
    )
    odps_export = tmp_path / "retrieved.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                product_id,
                "--format",
                "odps",
                "--output",
                str(odps_export),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    original = yaml.safe_load(source.read_text())
    assert yaml.safe_load(odps_export.read_text()) == original
    odps_doc = yaml.safe_load(odps_export.read_text())
    odps_doc["product"]["details"]["en"][
        "valueProposition"
    ] = "Edited value proposition"
    odps_export.write_text(yaml.safe_dump(odps_doc, sort_keys=False))
    odps_update = ["update", "--id", product_id, "--input", str(odps_export), "--json"]
    untracked = tmp_path / "without-baseline.yaml"
    untracked.write_text(odps_export.read_text())
    assert (
        main(
            prefix + ["update", "--id", product_id, "--input", str(untracked), "--json"]
        )
        == 1
    )
    assert "baseline is missing" in json.loads(capsys.readouterr().out)["error"]
    store[product_id]["name"] = "Changed in Ontos"
    assert main(prefix + odps_update) == 1
    assert "changed since retrieval" in json.loads(capsys.readouterr().out)["error"]
    store[product_id]["name"] = "Product Holdings"
    assert main(prefix + odps_update + ["--mode", "agent"]) == 0
    capsys.readouterr()
    assert main(prefix + ["get", "--id", product_id, "--format", "odps", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == odps_doc
    store[product_id]["customProperties"].append(
        {"property": "externalNote", "value": "preserve me"}
    )
    source = tmp_path / "second-retrieval.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                product_id,
                "--format",
                "odps",
                "--output",
                str(source),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = yaml.safe_load(source.read_text())
    data["product"]["details"]["en"]["name"] = "Updated Product Holdings"
    data["product"]["details"]["en"]["status"] = "testing"
    source.write_text(yaml.safe_dump(data))
    update = ["update", "--id", product_id, "--input", str(source), "--json"]
    assert main(prefix + update) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + update
            + ["--execute", "--reviewed-sha256", review["review_sha256"]]
        )
        == 0
    )
    updated = json.loads(capsys.readouterr().out)["result"]
    assert updated["name"] == "Updated Product Holdings"
    props = {p["property"]: p["value"] for p in updated["customProperties"]}
    assert props["odpSourceStatus"] == "testing"
    assert props["externalNote"] == "preserve me"
    assert updated["status"] == "draft"
    native = tmp_path / "native.json"
    assert (
        main(prefix + ["get", "--id", product_id, "--output", str(native), "--json"])
        == 0
    )
    capsys.readouterr()
    native_product = json.loads(native.read_text())
    baseline = Path(str(native) + ".baseline.json")
    assert baseline.exists()
    native_product["name"] = "Edited Ontos product"
    native.write_text(json.dumps(native_product))
    native_update = [
        "update",
        "--id",
        product_id,
        "--native-input",
        str(native),
        "--json",
    ]
    original_name = store[product_id]["name"]
    store[product_id]["name"] = "Changed elsewhere"
    assert main(prefix + native_update) == 1
    assert "changed since retrieval" in json.loads(capsys.readouterr().out)["error"]
    store[product_id]["name"] = original_name
    assert main(prefix + native_update) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + native_update
            + ["--execute", "--reviewed-sha256", review["review_sha256"]]
        )
        == 0
    )
    assert (
        json.loads(capsys.readouterr().out)["result"]["name"] == "Edited Ontos product"
    )
    assert main(prefix + ["get", "--id", product_id, "--format", "odps", "--json"]) == 0
    native_export = json.loads(capsys.readouterr().out)["product"]["details"]["en"]
    assert native_export["name"] == "Edited Ontos product"
    assert native_export["status"] == "testing"
    assert native_export["valueProposition"] == "Edited value proposition"
    native_product["status"] = "active"
    native.write_text(json.dumps(native_product))
    assert main(prefix + native_update) == 1
    assert "changed since retrieval" in json.loads(capsys.readouterr().out)["error"]
    delete = ["delete", "--id", product_id, "--json"]
    assert main(prefix + delete + ["--mode", "agent"]) == 1
    assert "--confirm-permanent" in json.loads(capsys.readouterr().out)["error"]
    assert product_id in store
    assert main(prefix + delete) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + delete
            + ["--execute", "--reviewed-sha256", review["review_sha256"]]
        )
        == 1
    )
    assert "--confirm-permanent" in json.loads(capsys.readouterr().out)["error"]
    assert main(prefix + delete + ["--mode", "agent", "--confirm-permanent"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["deleted_id"] == product_id
    assert not store


def test_ontos_preserves_source_metadata_without_applying_controls():
    from open_data_products.integrations._ontos_mapping import map_odps_41_to_ontos

    doc = {
        "schema": "https://opendataproducts.org/v4.1/schema/odps.json",
        "version": "4.1",
        "product": {
            "details": {
                "en": {
                    "name": "Accounts",
                    "productID": "accounts",
                    "visibility": "private",
                    "status": "production",
                    "type": "dataset",
                    "valueProposition": "Useful account data",
                }
            }
        },
    }
    mapped = map_odps_41_to_ontos(doc)
    props = {p["property"]: p["value"] for p in mapped.payload["customProperties"]}
    assert props["odpSourceVisibility"] == "private"
    assert props["odpSourceStatus"] == "production"
    assert props["odpSourceType"] == "dataset"
    assert props["odpSourceValueProposition"] == "Useful account data"
    assert mapped.payload["status"] == "draft"
    assert "publication_scope" not in mapped.payload
    assert "product.details.en.visibility" in mapped.preserved


def test_ontos_roundtrip_preserves_rich_odps_and_rejects_missing_source():
    from open_data_products import OntosAdapter, map_odps_41_to_ontos
    from open_data_products.integrations._ontos_mapping import restore_odps_41
    from open_data_products.integrations.config import IntegrationError

    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    mapping = map_odps_41_to_ontos(doc)
    restored = restore_odps_41(mapping.payload)
    assert restored == doc
    adapter = object.__new__(OntosAdapter)
    adapter.get_product = lambda product_id: mapping.payload
    assert adapter.export_odps("a-product-id") == doc
    assert restored["product"]["pricingPlans"] == doc["product"]["pricingPlans"]
    assert restored["product"]["productStrategy"] == doc["product"]["productStrategy"]
    assert restored["product"]["contract"] == doc["product"]["contract"]
    native = dict(mapping.payload, name="Renamed in Ontos")
    assert (
        restore_odps_41(native)["product"]["details"]["en"]["name"]
        == "Renamed in Ontos"
    )
    conflicting = dict(mapping.payload)
    conflicting["customProperties"] = [
        (
            dict(prop, value="public")
            if prop["property"] == "odpSourceVisibility"
            else prop
        )
        for prop in mapping.payload["customProperties"]
    ]
    with pytest.raises(IntegrationError, match="source metadata differs"):
        restore_odps_41(conflicting)
    with pytest.raises(IntegrationError, match="No unique preserved ODPS source"):
        restore_odps_41({"id": "existing", "customProperties": []})
    corrupted = dict(
        mapping.payload,
        customProperties=[{"property": "odpSourceOdps41", "value": "not-json"}],
    )
    with pytest.raises(IntegrationError, match="Preserved ODPS source is invalid"):
        restore_odps_41(corrupted)


def test_ontos_roundtrips_odps_42_named_profiles():
    from open_data_products import OntosAdapter, map_odps_to_ontos
    from open_data_products.integrations._ontos_mapping import restore_odps

    doc = yaml.safe_load(
        (Path(__file__).parent / "fixtures/odps_v42_profiles.yaml").read_text()
    )
    mapping = map_odps_to_ontos(doc)
    assert any(
        p["property"] == "odpSourceOdps42" for p in mapping.payload["customProperties"]
    )
    assert restore_odps(mapping.payload) == doc
    adapter = object.__new__(OntosAdapter)
    adapter.get_product = lambda _: mapping.payload
    assert adapter.export_odps("id") == doc


def test_ontos_preserves_full_v42_source_without_model_reshaping():
    from open_data_products import map_odps_to_ontos, validate_document
    from open_data_products.integrations._ontos_mapping import restore_odps

    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    doc["version"] = "4.2"
    doc["schema"] = "https://opendataproducts.org/v4.2/schema/odps.yaml"
    doc["product"]["contract"] = {
        "default": {
            "id": "demo",
            "type": "ODCS",
            "contractVersion": "3.1.0",
            "contractURL": "https://example.org/contract",
        }
    }
    doc["product"]["paymentGateways"] = {
        "default": {"type": "Custom", "description": {"en": "Demo"}}
    }
    doc["product"]["license"] = {"scope": {"definition": "Demo"}}
    assert validate_document(doc).valid
    assert restore_odps(map_odps_to_ontos(doc).payload) == doc
    doc["product"]["details"]["en"]["visibility"] = "not-valid"
    assert not validate_document(doc).valid


@pytest.mark.parametrize(
    "fixture,other_fixture",
    [
        ("examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"),
        ("tests/fixtures/odps_v42_profiles.yaml", "examples/product.yaml"),
    ],
)
def test_ontos_cli_roundtrip_and_version_change_guard(
    tmp_path, monkeypatch, capsys, fixture, other_fixture
):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile

    ident = "034d89aa-4291-47fd-945c-f1b485b381ca"
    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    store = {}

    class Adapter:
        def __init__(self, value):
            self.profile = value

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return list(store.values())

        def get_product(self, product_id):
            return dict(store[product_id])

        def create_product(self, payload):
            store[ident] = dict(payload, id=ident)
            return store[ident]

        def update_product(self, product_id, payload):
            store[product_id] = payload
            return payload

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    source = tmp_path / "source.yaml"
    source.write_text((Path(__file__).parents[1] / fixture).read_text())
    prefix = ["databricks", "ontos", "products"]
    assert main(prefix + ["create", str(source), "--json"]) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + [
                "create",
                str(source),
                "--json",
                "--execute",
                "--reviewed-sha256",
                review["review_sha256"],
            ]
        )
        == 0
    )
    capsys.readouterr()
    result = tmp_path / "export.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                ident,
                "--format",
                "odps",
                "--output",
                str(result),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = yaml.safe_load(result.read_text())
    assert data == yaml.safe_load(source.read_text())
    data["product"]["details"]["en"]["description"] = "Edited in ODPS"
    result.write_text(yaml.safe_dump(data))
    update = ["update", "--id", ident, "--input", str(result), "--json"]
    assert main(prefix + update) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + update
            + ["--execute", "--reviewed-sha256", review["review_sha256"]]
        )
        == 0
    )
    capsys.readouterr()
    assert main(prefix + ["get", "--id", ident, "--format", "odps", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == data
    removed = tmp_path / "description-removed.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                ident,
                "--format",
                "odps",
                "--output",
                str(removed),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    data = yaml.safe_load(removed.read_text())
    del data["product"]["details"]["en"]["description"]
    removed.write_text(yaml.safe_dump(data))
    remove_update = ["update", "--id", ident, "--input", str(removed), "--json"]
    assert main(prefix + remove_update) == 1
    review = json.loads(capsys.readouterr().out)
    assert (
        main(
            prefix
            + remove_update
            + ["--execute", "--reviewed-sha256", review["review_sha256"]]
        )
        == 0
    )
    capsys.readouterr()
    assert main(prefix + ["get", "--id", ident, "--format", "odps", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == data
    fresh = tmp_path / "fresh.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                ident,
                "--format",
                "odps",
                "--output",
                str(fresh),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    old = yaml.safe_load((Path(__file__).parents[1] / other_fixture).read_text())
    old["product"]["details"]["en"]["productID"] = data["product"]["details"]["en"][
        "productID"
    ]
    fresh.write_text(yaml.safe_dump(old))
    assert (
        main(prefix + ["update", "--id", ident, "--input", str(fresh), "--json"]) == 1
    )
    assert (
        "Changing the preserved ODPS version"
        in json.loads(capsys.readouterr().out)["error"]
    )


def test_native_update_requires_a_matching_baseline(tmp_path):
    from open_data_products.integrations._ontos_cli import _fingerprint, _native_source
    from open_data_products.integrations.config import IntegrationError

    destination = "https://app.example.test"
    current = {
        "id": "id",
        "name": "before",
        "description": {"purpose": "old"},
        "status": "draft",
    }
    source = tmp_path / "product.json"
    source.write_text(json.dumps(dict(current, name="edited")))
    with pytest.raises(IntegrationError, match="baseline is missing"):
        _native_source(source, current, destination)
    baseline = Path(str(source) + ".baseline.json")
    baseline.write_text(
        json.dumps(
            {
                "product_id": "id",
                "destination": destination,
                "sha256": _fingerprint(current),
            }
        )
    )
    assert _native_source(source, current, destination)[1]["name"] == "edited"
    for changed in (
        dict(current, name="other"),
        dict(current, description={"purpose": "other"}),
        dict(current, status="active"),
    ):
        with pytest.raises(IntegrationError, match="changed since retrieval"):
            _native_source(source, changed, destination)
    with pytest.raises(IntegrationError, match="changed since retrieval"):
        _native_source(source, current, "https://other.example.test")


def test_ontos_odps_input_rejects_duplicate_yaml_keys(tmp_path):
    from open_data_products.integrations._ontos_cli import _source
    from open_data_products.integrations.config import IntegrationError

    source = tmp_path / "duplicate.yaml"
    source.write_text("version: '4.1'\nversion: '4.2'\nproduct: {}\n")
    with pytest.raises(IntegrationError):
        _source(source)


def test_ontos_rejects_oversized_source_instead_of_truncating():
    from open_data_products.integrations._ontos_mapping import map_odps_41_to_ontos
    from open_data_products.integrations.config import IntegrationError

    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    doc["product"]["details"]["en"]["description"] = "x" * (1024 * 1024 + 1)
    with pytest.raises(IntegrationError, match="preservation limit"):
        map_odps_41_to_ontos(doc)
    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    doc["product"]["contract"]["spec"] = {1: "would be coerced"}
    with pytest.raises(IntegrationError, match="cannot be safely preserved"):
        map_odps_41_to_ontos(doc)


@pytest.mark.parametrize(
    "case",
    [
        "campaign-eligibility",
        "customer-lifetime-value",
        "customer-vulnerability-profile",
        "financial-crime-risk-profile",
        "payment-delinquency-forecast",
        "product-holdings",
    ],
)
def test_banking_drafts_roundtrip_without_losing_fields(case):
    from open_data_products.integrations._ontos_mapping import (
        map_odps_to_ontos,
        restore_odps,
    )

    root = Path(__file__).parent / "fixtures/openmetadata_banking_poc"
    assert (root / "sources" / (case + ".md")).is_file()
    source = yaml.safe_load(
        (root / "products" / ("odps_product_" + case + ".yaml")).read_text()
    )
    native = map_odps_to_ontos(source).payload
    assert restore_odps(native) == source
    native["name"] += " — reviewed"
    expected = yaml.safe_load(yaml.safe_dump(source))
    expected["product"]["details"]["en"]["name"] = native["name"]
    assert restore_odps(native) == expected


@pytest.mark.parametrize(
    "version,fixture",
    [
        ("4.1", "examples/product.yaml"),
        ("4.2", "tests/fixtures/odps_v42_profiles.yaml"),
    ],
)
def test_ontos_preserves_empty_description_and_rejects_corrupt_source(version, fixture):
    from copy import deepcopy
    from open_data_products.integrations._ontos_mapping import (
        map_odps_to_ontos,
        restore_odps,
    )
    from open_data_products.integrations.config import IntegrationError

    source = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    source["product"]["details"]["en"]["description"] = ""
    native = map_odps_to_ontos(source).payload
    assert restore_odps(native) == source
    broken = deepcopy(native)
    prop = next(
        p
        for p in broken["customProperties"]
        if p["property"] == "odpSourceOdps" + version.replace(".", "")
    )
    prop["value"] = "{invalid json"
    with pytest.raises(IntegrationError):
        restore_odps(broken)
    broken = deepcopy(native)
    broken["customProperties"].append(deepcopy(prop))
    with pytest.raises(IntegrationError, match="unique"):
        restore_odps(broken)


def test_ontos_directory_create_reviews_and_creates_both_versions(
    tmp_path, monkeypatch, capsys
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile
    from open_data_products.integrations._ontos_mapping import restore_odps

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    products = {}

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return list(products.values())

        def create_product(self, payload):
            ident = "034d89aa-4291-47fd-945c-%012d" % (len(products) + 1)
            products[ident] = dict(deepcopy(payload), id=ident)
            return products[ident]

        def get_product(self, ident):
            return deepcopy(products[ident])

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    root = tmp_path / "products"
    root.mkdir()
    nested = root / "nested"
    nested.mkdir()
    fixtures = ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"]
    originals = []
    for path, fixture in zip([root / "first.yaml", nested / "second.yml"], fixtures):
        doc = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
        originals.append(doc)
        path.write_text(yaml.safe_dump(doc))
    prefix = ["databricks", "ontos", "products", "create", str(root), "--json"]
    assert main(prefix) == 1
    review = json.loads(capsys.readouterr().out)
    assert not products and len(review["products"]) == 2
    assert all(item["status"] == "eligible" for item in review["products"])
    assert main(prefix + ["--mode", "agent"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [item["status"] for item in report["products"]] == ["created", "created"]
    assert [restore_odps(p) for p in products.values()] == originals


def test_ontos_directory_create_rejects_duplicates_and_changed_review(
    tmp_path, monkeypatch, capsys
):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    writes = []

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return []

        def create_product(self, payload):
            writes.append(payload)

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    source = (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    (tmp_path / "a.yaml").write_text(source)
    (tmp_path / "b.yaml").write_text(source)
    prefix = ["databricks", "ontos", "products", "create", str(tmp_path), "--json"]
    assert main(prefix) == 1
    review = json.loads(capsys.readouterr().out)
    assert all(
        item["status"] == "skipped" and "same product identifier" in item["reason"]
        for item in review["products"]
    )
    (tmp_path / "b.yaml").write_text("invalid: [")
    assert (
        main(prefix + ["--execute", "--reviewed-sha256", review["review_sha256"]]) == 1
    )
    assert "digest does not match" in json.loads(capsys.readouterr().out)["error"]
    assert writes == []


def test_ontos_directory_stops_and_reports_unverified_write(
    tmp_path, monkeypatch, capsys
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import (
        ConnectionProfile,
        IntegrationError,
    )

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    stored = {}

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return list(stored.values())

        def create_product(self, payload):
            ident = "034d89aa-4291-47fd-945c-%012d" % (len(stored) + 1)
            stored[ident] = dict(deepcopy(payload), id=ident)
            return stored[ident]

        def get_product(self, ident):
            if len(stored) == 2:
                raise IntegrationError("Read unavailable")
            return deepcopy(stored[ident])

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    fixture = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    for index in range(3):
        fixture["product"]["details"]["en"]["productID"] = "batch-" + str(index)
        (tmp_path / (str(index) + ".yaml")).write_text(yaml.safe_dump(fixture))
    prefix = ["databricks", "ontos", "products", "create", str(tmp_path), "--json"]
    assert main(prefix) == 1
    digest = json.loads(capsys.readouterr().out)["review_sha256"]
    assert main(prefix + ["--execute", "--reviewed-sha256", digest]) == 1
    report = json.loads(capsys.readouterr().out)
    assert [p["status"] for p in report["products"]] == ["created", "failed", "skipped"]
    assert report["products"][1]["result"]["id"] in report["products"][1]["reason"]
    assert len(stored) == 2


@pytest.mark.parametrize("version", ["4.1", "4.2"])
def test_create_with_referenced_contract_reviews_import_and_links(
    tmp_path, monkeypatch, capsys, version
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    store = {}
    contract_id = "034d89aa-4291-47fd-945c-f1b485b381ca"
    product_id = "034d89aa-4291-47fd-945c-f1b485b381cb"

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return [v for k, v in store.items() if k == product_id]

        def import_odcs(self, doc):
            store[contract_id] = deepcopy(doc)
            return contract_id

        def create_product(self, payload):
            store[product_id] = dict(deepcopy(payload), id=product_id)
            return deepcopy(store[product_id])

        def get_product(self, ident):
            return deepcopy(store[ident])

        def get_product_contracts(self, ident):
            return [store[ident]["output_ports"][0]["contract_id"]]

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    contract = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "contract-example",
        "name": "Example",
        "version": "1.0.0",
        "status": "draft",
        "schema": [{"name": "events"}],
    }
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(yaml.safe_dump(contract))
    fixture = (
        "examples/product.yaml"
        if version == "4.1"
        else "tests/fixtures/odps_v42_profiles.yaml"
    )
    doc = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    binding = {
        "id": contract["id"],
        "type": "ODCS",
        "contractVersion": "3.1.0",
        "$ref": "contract.yaml",
    }
    doc["product"]["contract"] = binding if version == "4.1" else {"default": binding}
    if version == "4.2":
        for item in doc["product"].get("dataAccess", {}).values():
            if isinstance(item, dict) and "contract" in item:
                item["contract"] = {"$ref": "#/product/contract/default"}
    source = tmp_path / "product.yaml"
    source.write_text(yaml.safe_dump(doc))
    args = [
        "databricks",
        "ontos",
        "products",
        "create",
        str(source),
        "--with-contract",
        "--json",
    ]
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "create",
                str(tmp_path),
                "--with-contract",
                "--json",
            ]
        )
        == 1
    )
    directory_review = json.loads(capsys.readouterr().out)
    assert {item["status"] for item in directory_review["products"]} == {
        "eligible",
        "contract_source",
    }
    assert main(args) == 1
    review = json.loads(capsys.readouterr().out)
    assert review["contract"]["document"] == contract
    assert not store
    contract_file.write_text(yaml.safe_dump(dict(contract, name="Changed")))
    assert main(args + ["--execute", "--reviewed-sha256", review["review_sha256"]]) == 1
    assert "digest does not match" in json.loads(capsys.readouterr().out)["error"]
    assert not store
    contract_file.write_text(yaml.safe_dump(contract))
    assert main(args + ["--execute", "--reviewed-sha256", review["review_sha256"]]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["contract_id"] == contract_id
    assert store[product_id]["output_ports"][0]["contract_id"] == contract_id
    props = {p["property"]: p["value"] for p in store[product_id]["customProperties"]}
    assert json.loads(props["odpSourceOdcs31"]) == contract
    assert _ontos_cli.restore_odps(store[product_id]) == doc
    edited_path = tmp_path / "edit.yaml"
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "get",
                "--id",
                product_id,
                "--format",
                "odps",
                "--output",
                str(edited_path),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    edited = yaml.safe_load(edited_path.read_text())
    binding = edited["product"]["contract"]
    if version == "4.2":
        binding = binding["default"]
    binding["id"] = "different-contract"
    edited_path.write_text(yaml.safe_dump(edited))
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "update",
                "--id",
                product_id,
                "--input",
                str(edited_path),
                "--json",
            ]
        )
        == 1
    )
    assert (
        "linked contract reference cannot be changed"
        in json.loads(capsys.readouterr().out)["error"]
    )


def test_contract_import_reports_partial_product_failure():
    from open_data_products.integrations._ontos_cli import _execute_create
    from open_data_products.integrations.config import IntegrationError

    class Adapter:
        def import_odcs(self, doc):
            return "034d89aa-4291-47fd-945c-f1b485b381ca"

        def create_product(self, payload):
            raise IntegrationError(
                "Ontos request or authentication failed; write outcome may be unknown"
            )

    review = {
        "proposed": {"id": "test"},
        "contract": {
            "document": {"name": "test"},
            "deliverable": {"name": "test", "version": "1.0.0"},
        },
    }
    with pytest.raises(
        IntegrationError,
        match="034d89aa-4291-47fd-945c-f1b485b381ca.*Inspect both before retrying",
    ):
        _execute_create(Adapter(), review)


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("odps_version", ["4.1", "4.2"])
@pytest.mark.parametrize("command", ["version", "new-version"])
@pytest.mark.parametrize("choice", ["explicit", "major"])
def test_convert_native_product_to_new_ontos_version(
    tmp_path, monkeypatch, capsys, odps_version, resume, command, choice
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=False,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    original_id = "034d89aa-4291-47fd-945c-f1b485b381ca"
    new_id = "034d89aa-4291-47fd-945c-f1b485b381cb"
    original = {
        "id": original_id,
        "name": "Native product",
        "version": "1.0.0",
        "status": "draft",
        "description": {
            "purpose": "Existing native purpose",
            "usage": "Keep native usage",
        },
        "custom_properties": [{"property": "nativeNote", "value": "keep"}],
        "output_ports": [
            {
                "id": "port-1",
                "name": "events",
                "version": "1",
                "contract_id": "contract-1",
            }
        ],
    }
    store = {original_id: deepcopy(original)}

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_product(self, ident):
            return deepcopy(store[ident])

        def list_product_versions(self, ident):
            return [
                {"id": key, "version": value["version"]} for key, value in store.items()
            ]

        def create_product(self, payload):
            assert not resume
            clone = deepcopy(payload)
            clone["id"] = new_id
            store[new_id] = clone
            return deepcopy(clone)

        def update_product(self, ident, data):
            store[ident] = deepcopy(data)
            return deepcopy(data)

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    prefix = ["databricks", "ontos", "products"]
    draft = tmp_path / "draft.yaml"
    assert (
        main(
            prefix
            + [
                "get",
                "--id",
                original_id,
                "--format",
                "odps-draft",
                "--odps-version",
                odps_version,
                "--output",
                str(draft),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    doc = yaml.safe_load(draft.read_text())
    details = doc["product"]["details"]["en"]
    assert doc["version"] == odps_version and details["productID"] == original_id
    assert "visibility" not in details and "type" not in details
    args = (
        prefix
        + (["version", "create"] if command == "version" else [command])
        + [
            "--id",
            original_id,
            "--input",
            str(draft),
        ]
        + (["--version", "2.0.0"] if choice == "explicit" else ["--bump", "major"])
        + ["--json"]
    )
    assert main(args) == 1
    assert "valid OpenDataProducts.org" in json.loads(capsys.readouterr().out)["error"]
    details.update(visibility="private", type="dataset")
    draft.write_text(yaml.safe_dump(doc))
    doc["product"]["details"]["en"]["productVersion"] = "2.0.0"
    if resume:
        clone = deepcopy(original)
        clone.update(id=new_id, version="2.0.0", parentProductId=original_id)
        store[new_id] = clone
        args += ["--resume-id", new_id]
    assert main(args) == 1
    review = json.loads(capsys.readouterr().out)
    assert store[original_id] == original
    if command == "version" and not resume:
        assert main(args + ["--mode", "agent"]) == 0
    else:
        assert (
            main(args + ["--execute", "--reviewed-sha256", review["review_sha256"]])
            == 0
        )
    output = json.loads(capsys.readouterr().out)
    assert output["result"]["id"] == new_id
    assert store[original_id] == original
    assert _ontos_cli.restore_odps(store[new_id]) == doc
    assert store[new_id]["description"]["usage"] == "Keep native usage"
    assert store[new_id]["output_ports"][0]["contract_id"] == "contract-1"
    assert {"property": "nativeNote", "value": "keep"} in store[new_id][
        "customProperties"
    ]


def test_native_copy_checks_aliases_and_preserves_nested_identity():
    from open_data_products.integrations._ontos_cli import _copied_fields

    source = {
        "outputPorts": [
            {"id": "old-port", "name": "events", "contract": {"id": "contract-one"}}
        ],
        "customProperties": [
            {"id": "old-property", "property": "note", "value": "kept"}
        ],
    }
    clone = {
        "output_ports": [
            {"id": "new-port", "name": "events", "contract": {"id": "contract-one"}}
        ],
        "custom_properties": [
            {"id": "new-property", "property": "note", "value": "kept"}
        ],
    }
    assert _copied_fields(source) == _copied_fields(clone)
    clone["output_ports"][0]["contract"]["id"] = "contract-two"
    assert _copied_fields(source) != _copied_fields(clone)


def test_created_version_read_retries_only_not_found(monkeypatch):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import IntegrationError

    monkeypatch.setattr(_ontos_cli.time, "sleep", lambda _: None)

    class Adapter:
        calls = 0

        def get_product(self, ident):
            self.calls += 1
            if self.calls < 3:
                raise IntegrationError("Ontos returned HTTP 404")
            return {"id": ident}

    adapter = Adapter()
    assert _ontos_cli._get_created_version(adapter, "new-id") == {"id": "new-id"}
    assert adapter.calls == 3


@pytest.mark.parametrize(
    "bump,expected", [("major", "2.0.0"), ("minor", "1.3.0"), ("patch", "1.2.4")]
)
def test_ontos_semver_bumps(bump, expected):
    from open_data_products.integrations._ontos_cli import _target_version

    assert _target_version("1.2.3", None, bump) == expected


@pytest.mark.parametrize("version", [None, "1.2", "v1.2.3", "01.2.3", "1.2.3-rc.1"])
def test_ontos_semver_bumps_require_unambiguous_stable_version(version):
    from open_data_products.integrations._ontos_cli import _target_version
    from open_data_products.integrations.config import IntegrationError

    with pytest.raises(IntegrationError, match="MAJOR.MINOR.PATCH"):
        _target_version(version, None, "minor")


def test_ontos_odpc_search_and_export_cli(tmp_path, monkeypatch, capsys):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.ontos import OntosAdapter
    from open_data_products.integrations.config import ConnectionProfile
    from open_data_products.odpc import validate_catalog

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=True,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    ids = [
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222",
    ]
    products = [
        {
            "id": ids[0],
            "name": "Banking A",
            "version": None,
            "apiVersion": "v1.0.0",
            "description": {"purpose": "First product"},
            "customProperties": [
                {"property": "odpSourceProductId", "value": "business-product"},
                {"property": "odpSourceOdps41", "value": "{}"},
            ],
        },
        {
            "id": ids[1],
            "name": "Banking B",
            "version": "2.0.0",
            "apiVersion": "v1.0.0",
            "description": None,
        },
    ]

    class Adapter:
        list_products_odpc = OntosAdapter.list_products_odpc
        search_products_odpc = OntosAdapter.search_products_odpc

        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_products(self):
            return deepcopy(products)

        def search_products(self, query):
            return [
                {"type": "data-contract", "id": "contract::x"},
                {"type": "data-product", "id": "product::" + ids[0]},
                {"type": "data-product", "id": "product::" + ids[1]},
            ]

        def get_product(self, ident):
            return deepcopy(next(x for x in products if x["id"] == ident))

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    prefix = ["databricks", "ontos", "products"]
    assert main(prefix + ["list", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert validate_catalog(listing).valid
    assert [x["id"] for x in listing["catalog"]["productReferences"]] == ids
    assert main(prefix + ["list", "--format", "native", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == products
    assert (
        main(prefix + ["search", "Banking", "--offset", "1", "--limit", "1", "--json"])
        == 0
    )
    searched = json.loads(capsys.readouterr().out)
    assert validate_catalog(searched).valid
    assert [x["id"] for x in searched["catalog"]["productReferences"]] == ids[1:]
    meta = searched["catalog"]["metadata"]["x-source"]
    assert (
        meta["matchedCandidates"] == 2
        and "server candidate limits" in meta["searchScope"]
    )
    output = tmp_path / "catalog.yaml"
    assert main(prefix + ["export", "--output", str(output), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["products"] == 2
    catalog = yaml.safe_load(output.read_text())
    assert validate_catalog(catalog).valid
    first, second = catalog["catalog"]["productReferences"]
    assert first["productID"] == "business-product"
    assert (
        first["productVersion"] == "unknown"
        and "placeholder" in first["x-productVersion-source"]
    )
    assert first["x-odps-source-properties"] == ["4.1"]
    assert (
        second["productVersion"] == "2.0.0"
        and "placeholder" in second["x-description-source"]
    )
    assert (
        first["productModel"]["$ref"]
        == "https://app.example.test/api/data-products/" + ids[0]
    )
    original = output.read_text()
    assert main(prefix + ["export", "--output", str(output), "--json"]) == 1
    capsys.readouterr()
    assert output.read_text() == original


def test_ontos_search_rejects_bad_parameters_and_bad_hits():
    from open_data_products.integrations._ontos_catalog import search_odpc_catalog
    from open_data_products.integrations.config import IntegrationError

    class Adapter:
        def search_products(self, query):
            return [{"type": "data-product", "id": "bad"}]

    for query, offset, limit in [
        ("", 0, 20),
        ("a\n", 0, 20),
        ("a", -1, 20),
        ("a", 0, 101),
    ]:
        with pytest.raises(IntegrationError):
            search_odpc_catalog(Adapter(), query, offset=offset, limit=limit)
    with pytest.raises(IntegrationError, match="valid ID"):
        search_odpc_catalog(Adapter(), "ok")


def test_ontos_native_search_encodes_query_and_checks_response():
    from open_data_products.integrations.ontos import OntosAdapter
    from open_data_products.integrations.config import IntegrationError

    adapter = object.__new__(OntosAdapter)
    paths = []

    def request(method, path):
        paths.append((method, path))
        return []

    adapter._request = request
    assert adapter.search_products("A & B") == []
    assert paths == [("GET", "search?search_term=A+%26+B")]
    with pytest.raises(IntegrationError):
        adapter.search_products("\n")


def test_ontos_search_reports_unavailable_index_hits():
    from open_data_products.integrations._ontos_catalog import search_odpc_catalog
    from open_data_products.integrations.config import IntegrationError
    from open_data_products.odpc import validate_catalog
    from types import SimpleNamespace

    ids = [
        "11111111-1111-4111-8111-111111111111",
        "22222222-2222-4222-8222-222222222222",
    ]

    class Adapter:
        profile = SimpleNamespace(name="ontos", base_url="https://app.example.test")

        def search_products(self, query):
            return [
                {"type": "data-product", "id": "product::" + ident} for ident in ids
            ]

        def get_product(self, ident):
            if ident == ids[0]:
                raise IntegrationError("Ontos returned HTTP 404")
            return {"id": ident, "name": "Visible"}

    result = search_odpc_catalog(Adapter(), "Visible")
    assert validate_catalog(result).valid
    assert (
        result["catalog"]["metadata"]["x-source"]["unavailableCandidateIds"] == ids[:1]
    )
    assert [x["id"] for x in result["catalog"]["productReferences"]] == ids[1:]
    Adapter.get_product = lambda self, ident: (_ for _ in ()).throw(
        IntegrationError("Ontos returned HTTP 403")
    )
    with pytest.raises(IntegrationError, match="403"):
        search_odpc_catalog(Adapter(), "Visible")


def test_ontos_catalog_uses_valid_preserved_product_version_when_native_missing():
    from types import SimpleNamespace
    from open_data_products.integrations._ontos_catalog import _reference
    from open_data_products.integrations._ontos_mapping import map_odps_to_ontos

    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    item = map_odps_to_ontos(doc).payload
    item["id"] = "11111111-1111-4111-8111-111111111111"
    result = _reference(
        SimpleNamespace(profile=SimpleNamespace(base_url="https://app.example.test")),
        item,
    )
    assert result["productVersion"] == doc["product"]["details"]["en"]["productVersion"]
    assert "validated preserved ODPS" in result["x-productVersion-source"]
    item["version"] = "3.0.0"
    result = _reference(
        SimpleNamespace(profile=SimpleNamespace(base_url="https://app.example.test")),
        item,
    )
    assert result["productVersion"] == "3.0.0"
    assert result["x-productVersion-source"] == "Ontos product version"


@pytest.mark.parametrize(
    "fixture", ["examples/product.yaml", "tests/fixtures/odps_v42_profiles.yaml"]
)
def test_ontos_compare_reports_full_source_and_native_changes(
    tmp_path, monkeypatch, capsys, fixture
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.ontos import OntosAdapter
    from open_data_products.integrations._ontos_mapping import map_odps_to_ontos
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=True,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )
    ident = "11111111-1111-4111-8111-111111111111"
    original = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    native = map_odps_to_ontos(original).payload
    native["id"] = ident
    proposed = deepcopy(original)
    details = proposed["product"]["details"]["en"]
    details["name"] = "Edited name"
    details["description"] = "Edited purpose"
    details["versionNotes"] = "New version note"
    binding = proposed["product"]["contract"]
    contract_path = "/product/contract/spec"
    if proposed["version"] == "4.2":
        binding = binding["default"]
        contract_path = "/product/contract/default/spec"
    binding["spec"] = {"note": "Added illustrative value"}
    source = tmp_path / "product.yaml"
    source.write_text(yaml.safe_dump(proposed, sort_keys=False))

    class Adapter:
        compare_product = OntosAdapter.compare_product

        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_product(self, product_id):
            assert product_id == ident
            return deepcopy(native)

        def update_product(self, *args):
            pytest.fail("Comparison must not write")

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "compare",
                "--id",
                ident,
                "--source",
                str(source),
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert (
        report["source_validation"]["valid"]
        and report["target_source_status"] == "available"
    )
    fields = {x["path"]: x for x in report["fields"]}
    assert fields["/product/details/en/name"]["status"] == "changed"
    assert fields["/product/details/en/description"]["status"] in ("changed", "added")
    assert fields[contract_path]["status"] == "added"
    assert fields["/version"]["status"] == "preserved"
    natives = {x["evidence"]: x for x in report["native_fields"]}
    assert natives["native_name"]["status"] == "changed"
    assert natives["native_description_purpose"]["status"] in ("changed", "added")
    assert natives["source_id_property"]["status"] == "preserved"
    assert sum(report["summary"].values()) == len(report["fields"])


def test_ontos_compare_handles_missing_corrupt_and_other_version_sources():
    from copy import deepcopy
    from open_data_products.integrations._ontos_comparison import compare_product_source
    from open_data_products.integrations._ontos_mapping import map_odps_to_ontos

    doc = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    native = map_odps_to_ontos(doc).payload
    native["id"] = "11111111-1111-4111-8111-111111111111"

    class Adapter:
        def get_product(self, ident):
            return deepcopy(native)

    adapter = Adapter()
    other = deepcopy(doc)
    other["schema"] = "https://opendataproducts.org/v4.2/schema/odps.json"
    other["version"] = "4.2"
    report = compare_product_source(
        adapter, yaml.safe_dump(other), product_id=native["id"]
    )
    assert any("versions differ" in w for w in report["warnings"])
    empty = deepcopy(native)
    empty["customProperties"] = []
    adapter.get_product = lambda _: deepcopy(empty)
    report = compare_product_source(
        adapter, yaml.safe_dump(doc), product_id=native["id"]
    )
    assert (
        report["target_source_status"] == "missing"
        and report["fields"][0]["status"] == "unverified"
    )
    assert report["native_fields"][2]["status"] == "unverified"
    broken = deepcopy(native)
    next(p for p in broken["customProperties"] if p["property"] == "odpSourceOdps41")[
        "value"
    ] = "{invalid"
    adapter.get_product = lambda _: deepcopy(broken)
    report = compare_product_source(
        adapter, yaml.safe_dump(doc), product_id=native["id"]
    )
    assert (
        report["target_source_status"] == "invalid"
        and report["fields"][0]["status"] == "unverified"
    )


def test_ontos_compare_detects_removed_and_null_fields():
    from open_data_products.integrations._ontos_comparison import (
        _compare_values,
        _Fields,
    )

    results = _Fields()
    counts = {}
    _compare_values(
        {"foo": None, "add": 1}, {"foo": "value", "old": 2}, "", results, counts
    )
    fields = {x["path"]: x["status"] for x in results}
    assert fields == {"/add": "added", "/foo": "changed", "/old": "removed"}
    assert counts == {"added": 1, "changed": 1, "removed": 1}


def test_ontos_compare_prioritizes_changes_when_report_is_bounded(monkeypatch):
    from open_data_products.integrations import _ontos_comparison

    monkeypatch.setattr(_ontos_comparison, "_MAX_FIELDS", 2)
    result = _ontos_comparison._Fields()
    counts = {}
    _ontos_comparison._compare_values(
        {"a": 1, "b": 2, "z": 4}, {"a": 1, "b": 2, "z": 3}, "", result, counts
    )
    assert counts == {"preserved": 2, "changed": 1}
    assert any(x["path"] == "/z" and x["status"] == "changed" for x in result)
    missing = _ontos_comparison._field(
        "/missing", _ontos_comparison._MISSING, _ontos_comparison._MISSING, "native"
    )
    assert missing["status"] == "preserved"


def test_ontos_compare_reports_invalid_odps_without_writing(
    tmp_path, monkeypatch, capsys
):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.ontos import OntosAdapter
    from open_data_products.integrations.config import ConnectionProfile

    profile = ConnectionProfile(
        "ontos",
        "databricks",
        "https://app.example.test",
        "",
        read_only=True,
        workspace_url="https://workspace.example.test",
        databricks_auth="oauth_browser",
    )

    class Adapter:
        compare_product = OntosAdapter.compare_product

        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_product(self, ident):
            return {"id": ident, "name": "Native", "customProperties": []}

    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    source = tmp_path / "invalid.yaml"
    source.write_text(
        'schema: https://opendataproducts.org/v4.1/schema/odps.json\nversion: "4.1"\nproduct:\n  details:\n    en:\n      name: Example\n'
    )
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "compare",
                "--id",
                "11111111-1111-4111-8111-111111111111",
                "--source",
                str(source),
                "--json",
            ]
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    assert (
        not report["source_validation"]["valid"]
        and report["target_source_status"] == "missing"
    )
