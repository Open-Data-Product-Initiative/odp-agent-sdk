"""Opt-in DataHub integration checks against a user-supplied environment."""

import hashlib
import json
import os
from pathlib import Path
import time
import warnings
from urllib.parse import quote
from uuid import uuid4

import pytest
import yaml

from open_data_products import (
    load_integration_config,
    open_integration,
    validate_document,
)
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations.openmetadata import PlatformError
from open_data_products.odpc.catalog import validate_catalog

_FIXTURES = Path(__file__).parent / "fixtures"
_PRODUCT_FIXTURES = {
    "4.1": _FIXTURES
    / "openmetadata_banking_poc/products/odps_product_campaign-eligibility.yaml",
    "4.2": _FIXTURES / "odps_v42_profiles.yaml",
}
_CONTRACT_FIXTURE = (
    _FIXTURES
    / "external_contract_sources/datacontract-cli/tests/fixtures/lint/valid-3.1.0.odcs.yaml"
)


def _configured_profile(*, write=False):
    if write and os.environ.get("ODPS_DATAHUB_LIVE_WRITE") != "1":
        pytest.skip("Set ODPS_DATAHUB_LIVE_WRITE=1 for disposable DataHub write tests")
    config = os.environ.get("ODPS_DATAHUB_LIVE_CONFIG")
    if not config:
        if write:
            pytest.fail("Write tests require ODPS_DATAHUB_LIVE_CONFIG")
        pytest.skip("Set ODPS_DATAHUB_LIVE_CONFIG to enable live DataHub reads")
    profile = load_integration_config(config).select(
        os.environ.get("ODPS_DATAHUB_LIVE_CONNECTION")
    )
    if profile.platform != "datahub":
        pytest.fail("Selected live profile is not DataHub")
    if write and profile.read_only:
        pytest.fail("Write tests require a write-enabled DataHub profile")
    return profile


def _write_domain():
    domain = os.environ.get("ODPS_DATAHUB_LIVE_DOMAIN")
    if not domain or not domain.startswith("urn:li:domain:"):
        pytest.fail("Write tests require a disposable ODPS_DATAHUB_LIVE_DOMAIN URN")
    return domain


def _synthetic_source(version, identifier):
    document = yaml.safe_load(_PRODUCT_FIXTURES[version].read_text(encoding="utf-8"))
    details = document["product"]["details"]["en"]
    details["productID"] = identifier
    details["name"] = "SDK DataHub test " + identifier
    details["description"] = "Synthetic SDK integration test metadata."
    result = validate_document(document)
    assert result.valid and result.version == version, result.errors
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)


def _product_aspects(adapter, urn):
    return adapter.get_native(urn)["aspects"]


def _assert_source_identity(adapter, urn, identifier):
    """Refuse cleanup unless the native source proves this fixture owns the product."""
    props = _product_aspects(adapter, urn)["dataProductProperties"]["value"]
    custom = props["customProperties"]
    source = custom["odpsSdkSource"]
    if (
        hashlib.sha256(source.encode("utf-8")).hexdigest()
        != custom["odpsSdkSourceSha256"]
    ):
        pytest.fail("Refusing cleanup: preserved source hash does not match " + urn)
    document = json.loads(source)
    if document["product"]["details"]["en"]["productID"] != identifier:
        pytest.fail("Refusing cleanup: preserved source identifies another product")
    return props


def _verify_absence(adapter, urn):
    try:
        result = adapter._get(
            "/openapi/entities/v1/latest",
            {"urns": urn, "aspectNames": ["dataProductProperties"]},
        )
    except PlatformError as exc:
        if exc.status == 404:
            warnings.warn(
                "Product lookup returned HTTP 404 after deletion; absence and hidden access cannot be distinguished."
            )
            return
        raise
    responses = result.get("responses")
    if not isinstance(responses, dict):
        pytest.fail("Deletion read-back has an unexpected shape; inspect " + urn)
    entity = responses.get(urn)
    if entity is None:
        return
    if not isinstance(entity, dict) or not isinstance(entity.get("aspects"), dict):
        pytest.fail("Deletion read-back is ambiguous; inspect " + urn)
    assert "dataProductProperties" not in entity["aspects"], (
        "Product still exists: " + urn
    )


@pytest.fixture
def live_product(request):
    """Create and clean only an identity-checked disposable product."""
    if os.environ.get("ODPS_DATAHUB_LIVE_DELETE") != "1":
        pytest.skip(
            "Set ODPS_DATAHUB_LIVE_DELETE=1 to allow disposable product cleanup"
        )
    profile = _configured_profile(write=True)
    domain = _write_domain()
    version = getattr(request, "param", "4.1")
    identifier = "sdk-test-" + uuid4().hex
    urn = "urn:li:dataProduct:" + identifier
    source = _synthetic_source(version, identifier)
    with open_integration(profile) as adapter:
        review = adapter.review_create(source, domain=domain)
        assert review["product_id"] == urn
        print("DataHub disposable product target:", urn, flush=True)
        try:
            created = adapter.create_product(
                source, domain=domain, reviewed_sha256=review["review_sha256"]
            )
        except IntegrationError as exc:
            pytest.fail(
                "Create failed or may be partial; inspect " + urn + ": " + str(exc)
            )
        assert created["product_id"] == urn and created["status"] == "created"
        try:
            yield adapter, urn, identifier, source, domain
        finally:
            # Only a confirmed create with matching preserved source is ours to delete.
            _assert_source_identity(adapter, urn, identifier)
            review = adapter.review_delete(urn)
            assert review["product_id"] == urn
            adapter.delete_product(
                urn, reviewed_sha256=review["review_sha256"], confirm_permanent=True
            )
            _verify_absence(adapter, urn)


def test_datahub_live_read():
    with open_integration(_configured_profile()) as adapter:
        assert adapter.check_connection()["status"] == "connected"
        assert isinstance(adapter.list_products_page(limit=1)["products"], list)
        assert isinstance(adapter.list_domains_page(limit=1)["domains"], list)
        assert isinstance(adapter.search_products_page("*", limit=1)["products"], list)


def test_datahub_live_selected_product_and_lineage():
    profile = _configured_profile()
    product = os.environ.get("ODPS_DATAHUB_LIVE_PRODUCT")
    dataset = os.environ.get("ODPS_DATAHUB_LIVE_DATASET")
    if not product or not dataset:
        pytest.skip("Set ODPS_DATAHUB_LIVE_PRODUCT and ODPS_DATAHUB_LIVE_DATASET")
    with open_integration(profile) as adapter:
        assert adapter.get_product(product).data["urn"] == product
        evidence = adapter.discover_context(product_id=product, limit=5)
        assert evidence["product"]["id"] == product
        lineage = adapter.get_lineage(dataset, limit=5)
        assert isinstance(lineage["upstream"], list)
        assert isinstance(lineage["downstream"], list)


@pytest.mark.parametrize("live_product", ["4.1", "4.2"], indirect=True)
def test_datahub_live_odps_roundtrip_and_custom_properties(live_product):
    adapter, urn, identifier, source, domain = live_product
    props = _assert_source_identity(adapter, urn, identifier)
    assert props["customProperties"]["odpsSdkLanguage"] == "en"
    assert props["name"] == "SDK DataHub test " + identifier
    exported = adapter.export_odps(urn)
    assert exported["product"]["details"]["en"]["productID"] == identifier
    assert (
        exported["product"]["details"]["en"]["description"]
        == "Synthetic SDK integration test metadata."
    )
    assert adapter.compare_product(source, product_id=urn)["matches"]
    native = _product_aspects(adapter, urn)
    assert domain in native["domains"]["value"]["domains"]


def test_datahub_live_reviewed_update_and_stale_review(live_product):
    adapter, urn, identifier, _, _ = live_product
    review = adapter.review_update(urn, title="Updated " + identifier)
    with pytest.raises(IntegrationError, match="review"):
        adapter.update_product(
            urn, title="Another title", reviewed_sha256=review["review_sha256"]
        )
    result = adapter.update_product(
        urn, title="Updated " + identifier, reviewed_sha256=review["review_sha256"]
    )
    assert result["verification"] == "matched"
    assert (
        _assert_source_identity(adapter, urn, identifier)["name"]
        == "Updated " + identifier
    )
    with pytest.raises(IntegrationError, match="review"):
        adapter.update_product(
            urn, title="Updated " + identifier, reviewed_sha256=review["review_sha256"]
        )


def test_datahub_live_server_rejects_stale_aspect_version(live_product):
    adapter, urn, identifier, _, _ = live_product
    path = (
        "/openapi/v3/entity/dataProduct/"
        + quote(urn, safe="")
        + "/dataProductProperties"
    )
    before = adapter._get(path, {"systemMetadata": "true"})
    old_version = str(before["systemMetadata"]["version"])
    review = adapter.review_update(urn, title="Current " + identifier)
    assert (
        adapter.update_product(
            urn, title="Current " + identifier, reviewed_sha256=review["review_sha256"]
        )["verification"]
        == "matched"
    )
    stale_value = dict(before["value"])
    stale_value["name"] = "Stale overwrite " + identifier
    try:
        adapter._write(
            path,
            {"async": "false", "createIfNotExists": "false"},
            {"value": stale_value, "headers": {"If-Version-Match": old_version}},
        )
    except PlatformError as exc:
        assert exc.status in (400, 409, 412, 422), "Unexpected stale-write response"
    else:
        pytest.fail("Server accepted a stale aspect-version write")
    assert (
        _assert_source_identity(adapter, urn, identifier)["name"]
        == "Current " + identifier
    )


@pytest.mark.skipif(
    not os.environ.get("ODPS_DATAHUB_LIVE_OWNER")
    or not os.environ.get("ODPS_DATAHUB_LIVE_TAG"),
    reason="Set existing ODPS_DATAHUB_LIVE_OWNER and ODPS_DATAHUB_LIVE_TAG URNs",
)
def test_datahub_live_owner_and_tag_assignments(live_product):
    owner = os.environ.get("ODPS_DATAHUB_LIVE_OWNER")
    tag = os.environ.get("ODPS_DATAHUB_LIVE_TAG")
    if not owner or not tag:
        pytest.skip(
            "Set existing ODPS_DATAHUB_LIVE_OWNER and ODPS_DATAHUB_LIVE_TAG URNs"
        )
    adapter, urn, identifier, _, _ = live_product
    review = adapter.review_assignments(urn, owners=[owner], tags=[tag])
    adapter.assign_metadata(
        urn, owners=[owner], tags=[tag], reviewed_sha256=review["review_sha256"]
    )
    aspects = _product_aspects(adapter, urn)
    assert any(
        item["owner"] == owner for item in aspects["ownership"]["value"]["owners"]
    )
    assert any(item["tag"] == tag for item in aspects["globalTags"]["value"]["tags"])
    _assert_source_identity(adapter, urn, identifier)


def test_datahub_live_catalog_and_search(live_product):
    adapter, urn, identifier, _, _ = live_product
    # Indexing can lag behind synchronous entity writes.
    deadline = time.monotonic() + 30
    while True:
        page = adapter.search_products_page(identifier, limit=20)
        if any(item["id"] == urn for item in page["products"]):
            break
        if time.monotonic() >= deadline:
            pytest.fail("Created product was not searchable within 30 seconds: " + urn)
        time.sleep(1)
    catalog = adapter.search_products_odpc(identifier, limit=20)
    assert validate_catalog(catalog).valid
    assert any(item["id"] == urn for item in catalog["catalog"]["productReferences"])


def test_datahub_live_custom_property_integrity_detection(live_product):
    adapter, urn, identifier, _, _ = live_product
    path = (
        "/openapi/v3/entity/dataProduct/"
        + quote(urn, safe="")
        + "/dataProductProperties"
    )
    before = adapter._get(path, {"systemMetadata": "true"})
    original = before["value"]["customProperties"]["odpsSdkSourceSha256"]
    altered = dict(before["value"])
    altered["customProperties"] = dict(altered["customProperties"])
    altered["customProperties"]["odpsSdkSourceSha256"] = "0" * 64
    try:
        adapter._write(
            path,
            {"async": "false", "createIfNotExists": "false"},
            {
                "value": altered,
                "headers": {
                    "If-Version-Match": str(before["systemMetadata"]["version"])
                },
            },
        )
        with pytest.raises(IntegrationError, match="integrity"):
            adapter.export_odps(urn)
    finally:
        # Repair only the exact hash changed by this test; leave any other
        # unexpected edit untouched and fail closed for manual inspection.
        current = adapter._get(path, {"systemMetadata": "true"})
        value = current["value"]
        props = value["customProperties"]
        source = props["odpsSdkSource"]
        actual = hashlib.sha256(source.encode("utf-8")).hexdigest()
        if actual != original or props["odpsSdkSourceSha256"] not in (
            original,
            "0" * 64,
        ):
            pytest.fail("Refusing to repair changed test product; inspect " + urn)
        if props["odpsSdkSourceSha256"] != original:
            repaired = dict(value)
            repaired["customProperties"] = dict(props)
            repaired["customProperties"]["odpsSdkSourceSha256"] = original
            adapter._write(
                path,
                {"async": "false", "createIfNotExists": "false"},
                {
                    "value": repaired,
                    "headers": {
                        "If-Version-Match": str(current["systemMetadata"]["version"])
                    },
                },
            )
    _assert_source_identity(adapter, urn, identifier)


@pytest.mark.skipif(
    not os.environ.get("ODPS_DATAHUB_LIVE_SECOND_DOMAIN"),
    reason="Set ODPS_DATAHUB_LIVE_SECOND_DOMAIN to an existing disposable domain",
)
def test_datahub_live_domain_replacement(live_product):
    second_domain = os.environ.get("ODPS_DATAHUB_LIVE_SECOND_DOMAIN")
    if not second_domain:
        pytest.skip(
            "Set ODPS_DATAHUB_LIVE_SECOND_DOMAIN to an existing disposable domain"
        )
    adapter, urn, identifier, _, domain = live_product
    assert second_domain != domain
    review = adapter.review_assignments(urn, domain=second_domain)
    adapter.assign_metadata(
        urn, domain=second_domain, reviewed_sha256=review["review_sha256"]
    )
    aspect = _product_aspects(adapter, urn)["domains"]["value"]
    assert aspect["domains"] == [second_domain]
    assert not aspect.get("domainAssociations") or all(
        item["domain"] == second_domain for item in aspect["domainAssociations"]
    )
    _assert_source_identity(adapter, urn, identifier)


def test_datahub_live_domain_creation():
    if os.environ.get("ODPS_DATAHUB_LIVE_DOMAIN_CREATE") != "1":
        pytest.skip(
            "Set ODPS_DATAHUB_LIVE_DOMAIN_CREATE=1 to create a persistent test domain"
        )
    profile = _configured_profile(write=True)
    domain_id = "sdk-test-" + uuid4().hex
    domain_urn = "urn:li:domain:" + domain_id
    name = "SDK DataHub domain " + domain_id
    with open_integration(profile) as adapter:
        review = adapter.review_domain_create(
            name=name,
            domain_id=domain_id,
            description="Synthetic SDK integration test domain.",
        )
        assert review["domain_id"] == domain_urn
        try:
            result = adapter.create_domain(
                name=name,
                domain_id=domain_id,
                description="Synthetic SDK integration test domain.",
                reviewed_sha256=review["review_sha256"],
            )
            assert result["domain_id"] == domain_urn
            data = adapter._get(
                "/openapi/entities/v1/latest",
                {"urns": domain_urn, "aspectNames": ["domainProperties"]},
            )
            assert (
                data["responses"][domain_urn]["aspects"]["domainProperties"]["value"][
                    "name"
                ]
                == name
            )
        finally:
            # Domain deletion is not implemented; record this URN for manual cleanup.
            print("DataHub test domain may remain:", domain_urn, flush=True)


@pytest.fixture
def live_odcs_product(request):
    """Check local ODCS tools before creating any live product."""
    import shutil
    from open_data_products.contracts.datacontract_cli_adapter import (
        detect_datacontract_cli,
    )

    if not shutil.which("datahub") or not detect_datacontract_cli().available:
        pytest.skip("DataHub ODCS CLI and datacontract-cli must already be available")
    return request.getfixturevalue("live_product")


@pytest.mark.skipif(
    os.environ.get("ODPS_DATAHUB_LIVE_ODCS") != "1",
    reason="Set ODPS_DATAHUB_LIVE_ODCS=1 to permit persistent ODCS dataset artifacts",
)
def test_datahub_live_odcs_import(live_odcs_product):
    adapter, urn, _, _, _ = live_odcs_product
    document = yaml.safe_load(_CONTRACT_FIXTURE.read_text(encoding="utf-8"))
    document["id"] = "sdk-test-" + uuid4().hex
    source = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    review = adapter.review_contract_import(source, product_id=urn)
    print(
        "DataHub ODCS datasets may remain:",
        ", ".join(review["logical_datasets"]),
        flush=True,
    )
    result = adapter.import_contract(
        source, product_id=urn, reviewed_sha256=review["review_sha256"]
    )
    assert result["status"] == "ingested_and_linked"
    preserved = adapter.get_preserved_contract_source(urn)
    assert preserved["source"] == source
    assert preserved["sha256"] == hashlib.sha256(source.encode("utf-8")).hexdigest()
    props = _product_aspects(adapter, urn)["dataProductProperties"]["value"]
    assets = {item["destinationUrn"] for item in props.get("assets") or []}
    assert set(review["logical_datasets"]) <= assets
    for dataset in review["logical_datasets"]:
        native = adapter.get_native(dataset)
        assert "datasetProperties" in native["aspects"]
        assert "schemaMetadata" in native["aspects"]


def test_disposable_source_fixtures_validate_offline():
    for version in ("4.1", "4.2"):
        document = yaml.safe_load(_synthetic_source(version, "sdk-test-unit"))
        assert document["product"]["details"]["en"]["productID"] == "sdk-test-unit"
        assert validate_document(document).valid


def test_write_profile_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("ODPS_DATAHUB_LIVE_WRITE", raising=False)
    monkeypatch.delenv("ODPS_DATAHUB_LIVE_CONFIG", raising=False)
    with pytest.raises(pytest.skip.Exception):
        _configured_profile(write=True)


def test_cleanup_identity_rejects_unrelated_product():
    class FakeAdapter:
        def get_native(self, urn):
            source = json.dumps(
                {"product": {"details": {"en": {"productID": "unrelated"}}}}
            )
            return {
                "aspects": {
                    "dataProductProperties": {
                        "value": {
                            "customProperties": {
                                "odpsSdkSource": source,
                                "odpsSdkSourceSha256": hashlib.sha256(
                                    source.encode()
                                ).hexdigest(),
                            }
                        }
                    }
                }
            }

    with pytest.raises(pytest.fail.Exception, match="another product"):
        _assert_source_identity(
            FakeAdapter(), "urn:li:dataProduct:other", "sdk-test-unit"
        )


def test_datahub_live_structured_property_read():
    """Inspect a caller-supplied property without claiming SDK publishing support."""
    profile = _configured_profile()
    product = os.environ.get("ODPS_DATAHUB_LIVE_PRODUCT")
    property_urn = os.environ.get("ODPS_DATAHUB_LIVE_STRUCTURED_PROPERTY")
    if not product or not property_urn:
        pytest.skip(
            "Set ODPS_DATAHUB_LIVE_PRODUCT and ODPS_DATAHUB_LIVE_STRUCTURED_PROPERTY"
        )
    if not product.startswith("urn:li:dataProduct:") or not property_urn.startswith(
        "urn:li:structuredProperty:"
    ):
        pytest.fail(
            "Structured-property test requires DataHub product and property URNs"
        )
    with open_integration(profile) as adapter:
        data = adapter._get(
            "/openapi/entities/v1/latest",
            {"urns": product, "aspectNames": ["structuredProperties"]},
        )
        aspects = data["responses"][product]["aspects"]
        properties = aspects["structuredProperties"]["value"]["properties"]
        assert any(item.get("propertyUrn") == property_urn for item in properties)


def test_datahub_live_full_catalog_pagination():
    profile = _configured_profile()
    if os.environ.get("ODPS_DATAHUB_LIVE_CATALOG") != "1":
        pytest.skip("Set ODPS_DATAHUB_LIVE_CATALOG=1 to enumerate the product catalog")
    with open_integration(profile) as adapter:
        catalog = adapter.list_products_odpc(limit=50, max_pages=20)
        assert validate_catalog(catalog).valid
        assert catalog["catalog"]["metadata"]["x-source"]["complete"] is True
        ids = [ref["id"] for ref in catalog["catalog"]["productReferences"]]
        assert len(ids) == len(set(ids))


def test_datahub_live_readonly_guard(live_product):
    from dataclasses import replace

    adapter, urn, _, _, _ = live_product
    profile = replace(adapter.profile, read_only=True)
    with open_integration(profile) as read_only:
        with pytest.raises(IntegrationError, match="read-only"):
            read_only.update_product(
                urn, title="Must not be applied", reviewed_sha256="not-a-review"
            )


def test_datahub_live_denied_connection():
    config = os.environ.get("ODPS_DATAHUB_LIVE_CONFIG")
    name = os.environ.get("ODPS_DATAHUB_LIVE_DENIED_CONNECTION")
    if not config or not name:
        pytest.skip("Set ODPS_DATAHUB_LIVE_CONFIG and a deliberately denied connection")
    profile = load_integration_config(config).select(name)
    if profile.platform != "datahub":
        pytest.fail("Denied test connection is not DataHub")
    with open_integration(profile) as adapter:
        with pytest.raises(PlatformError) as exc:
            adapter.check_connection()
        assert exc.value.status in (401, 403)


def test_deletion_readback_rejects_denied_access():
    class FakeAdapter:
        def _get(self, path, params):
            raise PlatformError("denied", 403)

    with pytest.raises(PlatformError) as exc:
        _verify_absence(FakeAdapter(), "urn:li:dataProduct:sdk-test-unit")
    assert exc.value.status == 403
