"""Controlled OpenMetadata ODPS custom-property publication."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations import _openmetadata_extensions as ext

PRODUCT_ID = "11111111-1111-4111-8111-111111111111"
ENTITY_ID = "22222222-2222-4222-8222-222222222222"
TYPE_ID = "33333333-3333-4333-8333-333333333333"
ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT
    / "tests/fixtures/openmetadata_banking_poc/products/odps_product_product-holdings.yaml"
).read_text()
SOURCE42 = (ROOT / "tests/fixtures/odps_v42_profiles.yaml").read_text()
FIELDS = ["/product/details/en/status", "/product/details/en/name"]


class FakeAdapter:
    def __init__(self, name="product-holdings", read_only=False):
        self.profile = SimpleNamespace(
            name="om", base_url="https://example.test", read_only=read_only
        )
        self.product = {"name": name, "version": 0.1, "extension": {"other": "keep"}}
        self.definitions = []
        self.calls = []

    def _json(self, path):
        if path == "system/version":
            return {"version": "2.1.0"}
        if path == "metadata/types/name/dataProduct?fields=customProperties":
            return {"id": ENTITY_ID, "customProperties": deepcopy(self.definitions)}
        if path == "metadata/types/name/string":
            return {"id": TYPE_ID}
        raise AssertionError(path)

    def get_product(self, product_id, *, include_extensions=False):
        assert product_id == PRODUCT_ID and include_extensions
        return SimpleNamespace(
            data=deepcopy(self.product),
            provenance=SimpleNamespace(revision=str(self.product["version"])),
        )

    def review_odps_fields(self, source_yaml, *, product_id, fields):
        return ext.review_extensions(
            self, source_yaml, product_id=product_id, fields=fields
        )

    def publish_odps_fields(self, source_yaml, *, product_id, fields, reviewed_sha256):
        return ext.execute_extensions(
            self,
            source_yaml,
            product_id=product_id,
            fields=fields,
            reviewed_sha256=reviewed_sha256,
        )

    def require_write_access(self):
        if self.profile.read_only:
            raise IntegrationError("read-only")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def fake_write(adapter, method, path, data, *, revision=None):
    adapter.calls.append((method, path, deepcopy(data), revision))
    if method == "PUT":
        assert path == "metadata/types/" + ENTITY_ID
        adapter.definitions.append(deepcopy(data))
    else:
        assert method == "PATCH" and revision == "0.1"
        assert data[0] == {"op": "test", "path": "/version", "value": 0.1}
        adapter.product["extension"] = deepcopy(data[1]["value"])
        adapter.product["version"] = 0.2


def test_review_is_opt_in_and_publish_preserves_other_properties(monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr(ext, "_write", fake_write)
    review = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )
    assert not adapter.calls and review.executable
    assert len(review.definitions_to_create) == 2
    assert json.loads(review.fields[0]["json_value"]) == "draft"
    result = ext.execute_extensions(
        adapter,
        SOURCE,
        product_id=PRODUCT_ID,
        fields=FIELDS,
        reviewed_sha256=review.review_sha256,
    )
    assert result["status"] == "verified"
    assert [call[0] for call in adapter.calls] == ["PUT", "PUT", "PATCH"]
    assert adapter.product["extension"]["other"] == "keep"
    assert (
        json.loads(adapter.product["extension"][review.fields[0]["property"]])
        == "draft"
    )
    assert all(d["propertyType"]["id"] == TYPE_ID for d in adapter.definitions)


def test_existing_definitions_reused_and_selection_is_bound(monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr(ext, "_write", fake_write)
    first = ext.review_extensions(adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS)
    with pytest.raises(IntegrationError, match="changed since review"):
        ext.execute_extensions(
            adapter,
            SOURCE,
            product_id=PRODUCT_ID,
            fields=FIELDS[:1],
            reviewed_sha256=first.review_sha256,
        )
    assert not adapter.calls
    adapter.definitions.append(
        {
            "name": first.fields[0]["property"],
            "description": ext._description(FIELDS[0]),
            "propertyType": {"id": TYPE_ID},
        }
    )
    second = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )
    assert len(second.definitions_to_create) == 1
    ext.execute_extensions(
        adapter,
        SOURCE,
        product_id=PRODUCT_ID,
        fields=FIELDS,
        reviewed_sha256=second.review_sha256,
    )
    assert [call[0] for call in adapter.calls] == ["PUT", "PATCH"]


def test_42_complex_selected_field_is_lossless():
    adapter = FakeAdapter(name="airport-operations")
    review = ext.review_extensions(
        adapter, SOURCE42, product_id=PRODUCT_ID, fields=["/product/dataAccess/default"]
    )
    assert json.loads(review.fields[0]["json_value"])["outputPortType"] == "API"
    assert not adapter.calls


def test_invalid_identity_missing_fields_and_existing_conflict():
    adapter = FakeAdapter()
    with pytest.raises(IntegrationError, match="does not exist"):
        ext.review_extensions(
            adapter, SOURCE, product_id=PRODUCT_ID, fields=["/missing"]
        )
    with pytest.raises(IntegrationError, match="distinct"):
        ext.review_extensions(
            adapter, SOURCE, product_id=PRODUCT_ID, fields=[FIELDS[0], FIELDS[0]]
        )
    adapter.product["name"] = "unrelated"
    with pytest.raises(IntegrationError, match="does not match"):
        ext.review_extensions(adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS)
    adapter.product["name"] = "product-holdings"
    adapter.definitions = [
        {
            "name": ext._property_name(FIELDS[0]),
            "description": "different",
            "propertyType": {"id": TYPE_ID},
        }
    ]
    with pytest.raises(IntegrationError, match="conflicts"):
        ext.review_extensions(adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS)
    assert not adapter.calls


def test_read_only_and_partial_failure(monkeypatch):
    adapter = FakeAdapter(read_only=True)
    review = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )
    assert not review.executable
    with pytest.raises(IntegrationError, match="read-only"):
        ext.execute_extensions(
            adapter,
            SOURCE,
            product_id=PRODUCT_ID,
            fields=FIELDS,
            reviewed_sha256=review.review_sha256,
        )
    adapter.profile.read_only = False
    review = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )

    def partial(adapter, method, path, data, *, revision=None):
        if adapter.calls:
            raise IntegrationError("unavailable")
        fake_write(adapter, method, path, data, revision=revision)

    monkeypatch.setattr(ext, "_write", partial)
    with pytest.raises(IntegrationError, match="partially applied"):
        ext.execute_extensions(
            adapter,
            SOURCE,
            product_id=PRODUCT_ID,
            fields=FIELDS,
            reviewed_sha256=review.review_sha256,
        )
    assert len(adapter.definitions) == 1 and adapter.product["extension"] == {
        "other": "keep"
    }


def test_cli_requires_explicit_fields_and_reviews(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products.integrations import _guided_cli
    from open_data_products_openmetadata import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    config = tmp_path / "connections.yaml"
    config.write_text("unused")
    source = tmp_path / "source.yaml"
    source.write_text(SOURCE)
    adapter = FakeAdapter()
    monkeypatch.setattr(_guided_cli, "_select", lambda *args: (None, None))
    monkeypatch.setattr(cli, "OpenMetadataAdapter", lambda *args: adapter)
    args = [
        "openmetadata",
        "api",
        "products",
        "publish-fields",
        "om",
        "--config",
        str(config),
        "--id",
        PRODUCT_ID,
        "--source",
        str(source),
        "--field",
        FIELDS[0],
        "--json",
    ]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["fields"][0]["source_pointer"] == FIELDS[0]
    assert not adapter.calls
    assert main(args + ["--execute"]) == 1
    assert "reviewed-sha256" in json.loads(capsys.readouterr().out)["error"]


def test_stale_product_is_blocked_after_definitions(monkeypatch):
    adapter = FakeAdapter()
    review = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )

    def write_with_change(adapter, method, path, data, *, revision=None):
        fake_write(adapter, method, path, data, revision=revision)
        if method == "PUT":
            adapter.product["extension"]["other"] = "changed elsewhere"

    monkeypatch.setattr(ext, "_write", write_with_change)
    with pytest.raises(IntegrationError, match="partially applied"):
        ext.execute_extensions(
            adapter,
            SOURCE,
            product_id=PRODUCT_ID,
            fields=FIELDS,
            reviewed_sha256=review.review_sha256,
        )
    assert all(call[0] == "PUT" for call in adapter.calls)


def test_transport_uses_reviewed_revision_and_never_retries():
    from urllib.error import URLError

    adapter = FakeAdapter()
    adapter.profile.token = lambda: "token"
    adapter.profile.timeout_seconds = 4

    class Opener:
        calls = []

        def open(self, req, timeout):
            self.calls.append((req, timeout))
            raise URLError("private failure")

    adapter._opener = Opener()
    with pytest.raises(IntegrationError, match="outcome is unknown") as failure:
        ext._write(
            adapter,
            "PATCH",
            "dataProducts/" + PRODUCT_ID,
            [{"op": "test", "path": "/version", "value": 0.1}],
            revision="0.1",
        )
    assert "token" not in str(failure.value) and "private" not in str(failure.value)
    assert len(adapter._opener.calls) == 1
    request, timeout = adapter._opener.calls[0]
    assert (
        request.get_method() == "PATCH" and request.get_header("If-match") == 'W/"0.1"'
    )
    assert (
        request.get_header("Content-type") == "application/json-patch+json"
        and timeout == 4
    )


def test_adapter_emits_openmetadata_requests_and_reads_back(monkeypatch):
    from open_data_products.integrations.config import ConnectionProfile
    from open_data_products.integrations.openmetadata import OpenMetadataAdapter

    monkeypatch.setenv("TEST_OM_TOKEN", "example-token")
    profile = ConnectionProfile(
        name="om",
        platform="openmetadata",
        base_url="https://example.test/api",
        token_env="TEST_OM_TOKEN",
        read_only=False,
    )
    adapter = OpenMetadataAdapter(profile)
    definitions = []
    native = {
        "id": PRODUCT_ID,
        "name": "product-holdings",
        "version": 0.1,
        "extension": {"existing": "retained"},
    }
    requests = []

    def get_json(path):
        if path == "system/version":
            return {"version": "2.1.0"}
        if path == "metadata/types/name/dataProduct?fields=customProperties":
            return {"id": ENTITY_ID, "customProperties": deepcopy(definitions)}
        if path == "metadata/types/name/string":
            return {"id": TYPE_ID}
        if path.startswith("dataProducts/" + PRODUCT_ID + "?"):
            assert "fields=extension" in path
            return deepcopy(native)
        raise AssertionError(path)

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class Opener:
        def open(self, request, timeout):
            body = json.loads(request.data)
            requests.append((request, body, timeout))
            if request.get_method() == "PUT":
                definitions.append(body)
            else:
                assert body[0] == {"op": "test", "path": "/version", "value": 0.1}
                native["extension"] = body[1]["value"]
                native["version"] = 0.2
            return Response()

    monkeypatch.setattr(adapter, "_json", get_json)
    adapter._opener = Opener()
    review = adapter.review_odps_fields(
        SOURCE, product_id=PRODUCT_ID, fields=FIELDS[:1]
    )
    result = adapter.publish_odps_fields(
        SOURCE,
        product_id=PRODUCT_ID,
        fields=FIELDS[:1],
        reviewed_sha256=review.review_sha256,
    )
    assert result["status"] == "verified"
    assert [r[0].get_method() for r in requests] == ["PUT", "PATCH"]
    assert requests[0][0].full_url.endswith("/api/v1/metadata/types/" + ENTITY_ID)
    assert requests[1][0].full_url.endswith("/api/v1/dataProducts/" + PRODUCT_ID)
    assert requests[1][0].get_header("If-match") == 'W/"0.1"'
    assert native["extension"]["existing"] == "retained"


@pytest.mark.parametrize("change", ["source", "extension", "revision", "definition"])
def test_review_blocks_changes_before_any_write(change, monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr(ext, "_write", fake_write)
    review = ext.review_extensions(
        adapter, SOURCE, product_id=PRODUCT_ID, fields=FIELDS
    )
    source = SOURCE
    if change == "source":
        source += "\n# changed\n"
    elif change == "extension":
        adapter.product["extension"]["other"] = "changed"
    elif change == "revision":
        adapter.product["version"] = 0.2
    else:
        adapter.definitions.append(
            {
                "name": "unrelated",
                "description": "another",
                "propertyType": {"id": TYPE_ID},
            }
        )
    with pytest.raises(IntegrationError, match="changed since review"):
        ext.execute_extensions(
            adapter,
            source,
            product_id=PRODUCT_ID,
            fields=FIELDS,
            reviewed_sha256=review.review_sha256,
        )
    assert not adapter.calls
