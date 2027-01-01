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
        ("4.3", "tests/fixtures/odps_v43_profiles.yaml"),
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


def test_ontos_v43_validates_the_annotation_before_preserving_it(tmp_path):
    from open_data_products.agent import load_document, validate_document
    from open_data_products_databricks.mapping import map_odps_to_ontos, restore_odps
    from open_data_products.integrations.config import IntegrationError

    source = yaml.safe_load(
        (Path(__file__).parent / "fixtures/odps_v43_profiles.yaml").read_text()
    )
    semantics = {
        "generatedAt": "2026-12-01T09:00:00Z",
        "payloads": {
            "default": {
                "artifact": {"format": "application/json", "spec": '{"field":"wind"}'},
                "report": {"$ref": "report.json"},
            }
        },
    }
    source["product"]["semantics"] = semantics
    path = tmp_path / "annotated.yaml"
    path.write_text(yaml.safe_dump(source))
    assert load_document(path) == source
    assert validate_document(path).valid
    assert restore_odps(map_odps_to_ontos(source).payload) == source
    semantics["generatedAt"] = "yesterday"
    assert not validate_document(source).valid
    with pytest.raises(IntegrationError):
        map_odps_to_ontos(source)


def test_ontos_yaml_export_preserves_timestamp_string(tmp_path, monkeypatch):
    import subprocess
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace
    from unittest.mock import Mock

    from open_data_products_databricks import _ontos_cli
    from open_data_products_databricks.mapping import map_odps_to_ontos

    source = yaml.safe_load(
        (Path(__file__).parent / "fixtures/odps_v43_profiles.yaml").read_text()
    )
    source["product"]["semantics"] = {
        "generatedAt": "2027-01-01T03:15:47.237368+00:00",
        "payloads": {
            "default": {"artifact": {"format": "application/json", "spec": "{}"}}
        },
    }
    native = map_odps_to_ontos(source).payload
    adapter = Mock()
    adapter.get_product.return_value = native
    profile = SimpleNamespace(
        platform="databricks", base_url="https://app.example.test"
    )
    monkeypatch.setattr(_ontos_cli, "_select", lambda *_: (None, profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", lambda _: nullcontext(adapter))

    output = tmp_path / "export.yaml"
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "get",
                "--id",
                native["id"],
                "--format",
                "odps",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    # Use the reader an SDK consumer sees, with PyYAML's stock scalar resolution.
    parsed = subprocess.check_output(
        [
            sys.executable,
            "-I",
            "-c",
            "import json, sys, yaml; print(json.dumps(yaml.safe_load(sys.stdin)))",
        ],
        input=output.read_bytes(),
    )
    assert json.loads(parsed) == source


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
