"""CLI tests for Ontos review guards and native edit recovery."""

import json
from types import SimpleNamespace

import pytest

from open_data_products.cli import main


@pytest.fixture
def ontos_adapter(monkeypatch):
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    current = {
        "id": "p1",
        "name": "Original",
        "version": "1.2.3",
        "status": "draft",
        "description": {"purpose": "Initial"},
        "customProperties": [],
    }

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_product(self, ident):
            return dict(current)

        def list_products(self):
            return []

        def __getattr__(self, name):
            pytest.fail("unexpected remote operation: " + name)

    monkeypatch.setattr(
        _ontos_cli, "_select", lambda *args: ("connections.yaml", profile)
    )
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    return current, profile


def test_ontos_agent_refuses_digest_without_execute_before_connect(monkeypatch, capsys):
    from open_data_products.integrations import _ontos_cli

    monkeypatch.setattr(
        _ontos_cli, "_select", lambda *a: pytest.fail("should not select")
    )
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "delete",
                "--id",
                "p1",
                "--mode",
                "agent",
                "--reviewed-sha256",
                "abc",
            ]
        )
        == 1
    )
    assert "requires --execute" in json.loads(capsys.readouterr().out)["error"]


def test_ontos_agent_delete_requires_permanent_confirmation(ontos_adapter, capsys):
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "delete",
                "--id",
                "p1",
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    assert (
        "requires --confirm-permanent" in json.loads(capsys.readouterr().out)["error"]
    )


def test_ontos_wrong_connection_is_rejected_before_open(monkeypatch, capsys):
    from open_data_products.integrations import _ontos_cli

    monkeypatch.setattr(
        _ontos_cli,
        "_select",
        lambda *a: (None, SimpleNamespace(platform="openmetadata")),
    )
    monkeypatch.setattr(
        _ontos_cli, "open_integration", lambda *a: pytest.fail("unexpected connection")
    )
    assert main(["databricks", "ontos", "products", "list", "--json"]) == 1
    assert "not an Ontos connection" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("format_name", ["native", "odps-draft"])
def test_ontos_get_does_not_overwrite_existing_baseline(
    ontos_adapter, tmp_path, capsys, format_name
):
    target = tmp_path / "product.yaml"
    baseline = tmp_path / "product.yaml.baseline.json"
    baseline.write_text("existing baseline")
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "get",
                "--id",
                "p1",
                "--format",
                format_name,
                "--output",
                str(target),
                "--json",
            ]
        )
        == 1
    )
    assert "baseline already exists" in json.loads(capsys.readouterr().out)["error"]
    assert baseline.read_text() == "existing baseline" and not target.exists()


@pytest.mark.parametrize(
    "kind",
    [
        "missing",
        "malformed",
        "other_id",
        "missing_baseline",
        "stale_baseline",
        "other_field",
        "empty_name",
        "bad_description",
    ],
)
def test_ontos_native_update_rejects_invalid_or_stale_input_before_mutation(
    ontos_adapter, tmp_path, capsys, kind
):
    from open_data_products.integrations import _ontos_cli

    current, profile = ontos_adapter
    target = tmp_path / "edit.json"
    edit = dict(current)
    if kind == "other_id":
        edit["id"] = "different"
    if kind == "other_field":
        edit["version"] = "9.0.0"
    if kind == "empty_name":
        edit["name"] = " "
    if kind == "bad_description":
        edit["description"] = "not an object"
    if kind != "missing":
        target.write_text("{" if kind == "malformed" else json.dumps(edit))
    if kind not in ("missing_baseline", "missing", "malformed", "other_id"):
        (tmp_path / "edit.json.baseline.json").write_text(
            json.dumps(
                {
                    "product_id": current["id"],
                    "destination": profile.base_url,
                    "sha256": (
                        "old"
                        if kind == "stale_baseline"
                        else _ontos_cli._fingerprint(current)
                    ),
                }
            )
        )
    args = [
        "databricks",
        "ontos",
        "products",
        "update",
        "--id",
        "p1",
        "--native-input",
        str(target),
        "--mode",
        "agent",
    ]
    assert main(args) == 1
    error = json.loads(capsys.readouterr().out)["error"]
    if kind == "missing":
        assert "regular file" in error
    if kind == "malformed":
        assert "Cannot read native Ontos JSON" in error
    if kind == "other_id":
        assert "does not match the target product" in error
    if kind == "other_field":
        assert "changes fields other than" in error
    if kind == "stale_baseline":
        assert "changed since retrieval" in error
    if kind == "missing_baseline":
        assert "baseline is missing" in error
    if kind == "empty_name":
        assert "name is required" in error
    if kind == "bad_description":
        assert "description must be an object" in error


@pytest.mark.parametrize(
    "current,version,bump,expected",
    [
        ("1.0.0", " ", None, "nonempty"),
        ("1.0.0", "v" * 129, None, "nonempty"),
        ("1.0.0", None, None, "version or bump"),
    ],
)
def test_ontos_version_rejects_invalid_target(current, version, bump, expected):
    from open_data_products.integrations._ontos_cli import _target_version
    from open_data_products.integrations.config import IntegrationError

    with pytest.raises(IntegrationError, match=expected):
        _target_version(current, version, bump)


@pytest.mark.parametrize(
    "case,expected",
    [
        ("not_draft", "Only draft ODCS contracts"),
        ("missing_name", "ODCS contract must have an ID, name and version"),
        ("id_mismatch", "contract ID does not match"),
        ("version_mismatch", "contract version does not match"),
        ("missing_contract", "no resolvable inline spec or link"),
    ],
)
def test_ontos_contract_import_rejects_unreviewable_contract_before_creation(
    ontos_adapter, tmp_path, capsys, case, expected
):
    from pathlib import Path
    import yaml

    product = yaml.safe_load(
        (Path(__file__).parents[1] / "examples/product.yaml").read_text()
    )
    contract = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "contract-1",
        "name": "Orders",
        "version": "1.0.0",
        "status": "draft",
        "schema": [{"name": "orders"}],
    }
    binding = {
        "id": "contract-1",
        "type": "ODCS",
        "contractVersion": "3.1.0",
        "$ref": "contract.yaml",
    }
    if case == "not_draft":
        contract["status"] = "active"
    if case == "missing_name":
        contract["name"] = ""
    if case == "id_mismatch":
        binding["id"] = "different"
    if case == "version_mismatch":
        binding["contractVersion"] = "3.0.0"
    if case == "missing_contract":
        binding.pop("$ref")
    product["product"]["contract"] = binding
    source = tmp_path / "product.yaml"
    source.write_text(yaml.safe_dump(product))
    (tmp_path / "contract.yaml").write_text(yaml.safe_dump(contract))
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "create",
                str(source),
                "--with-contract",
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    assert expected in json.loads(capsys.readouterr().out)["error"]


def test_ontos_native_product_draft_refuses_existing_odps_snapshot(
    ontos_adapter, capsys
):
    current, _ = ontos_adapter
    current["customProperties"] = [{"property": "odpSourceOdps41", "value": "{}"}]
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "get",
                "--id",
                "p1",
                "--format",
                "odps-draft",
                "--json",
            ]
        )
        == 1
    )
    assert "already has an ODPS source" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("action", ["create", "compare"])
def test_ontos_rejects_symbolic_link_source_before_writing(
    ontos_adapter, tmp_path, capsys, action
):
    source = tmp_path / "source.yaml"
    source.write_text("product: {}\n")
    link = tmp_path / "link.yaml"
    link.symlink_to(source)
    args = ["databricks", "ontos", "products", action]
    args += [str(link)] if action == "create" else ["--id", "p1", "--source", str(link)]
    assert main(args + ["--json"]) == 1
    assert "regular file" in json.loads(capsys.readouterr().out)["error"]


def test_ontos_export_rejects_unknown_extension_without_write(
    ontos_adapter, tmp_path, capsys
):
    target = tmp_path / "catalog.txt"
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "export",
                "--output",
                str(target),
                "--json",
            ]
        )
        == 1
    )
    assert "extension" in json.loads(capsys.readouterr().out)["error"]
    assert not target.exists()


@pytest.mark.parametrize(
    "failure,expected",
    [
        ("transport", "may have succeeded; inspect candidate"),
        ("no_id", "did not return a distinct version ID"),
        ("lineage", "did not confirm the requested version lineage"),
        ("snapshot", "No unique preserved ODPS source"),
        ("native", "did not preserve all checked native fields"),
        ("family", "did not list the product in the version family"),
    ],
)
def test_ontos_version_creation_reports_uncertain_or_unverified_outcome_without_retry(
    tmp_path, monkeypatch, capsys, failure, expected
):
    from copy import deepcopy
    from pathlib import Path
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import IntegrationError

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    source = Path(__file__).parents[1] / "examples/product.yaml"
    _, mapped = _ontos_cli._source(source)
    current = {
        "id": "p1",
        "name": "Native",
        "status": "draft",
        "version": "1.0.0",
        "output_ports": [{"name": "orders"}],
    }
    review = {
        "review_sha256": "digest",
        "current": current,
        "proposed_odps": mapped.payload,
        "new_version": "2.0.0",
        "resume_target": None,
    }
    monkeypatch.setattr(_ontos_cli, "_version_review", lambda *a: deepcopy(review))
    writes = []

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def create_product(self, payload):
            writes.append(deepcopy(payload))
            if failure == "transport":
                raise OSError("connection lost")
            if failure == "no_id":
                return {}
            return {"id": payload["id"]}

        def get_product(self, ident):
            clone = deepcopy(writes[0])
            if failure == "lineage":
                clone["parent_product_id"] = "wrong"
            if failure == "snapshot":
                clone["customProperties"] = [
                    p
                    for p in clone["customProperties"]
                    if p["property"]
                    not in _ontos_cli.SOURCE_DOCUMENT_PROPERTIES.values()
                ]
            if failure == "native":
                clone["output_ports"] = []
            return clone

        def list_product_versions(self, ident):
            return [] if failure == "family" else [{"id": writes[0]["id"]}]

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    args = [
        "databricks",
        "ontos",
        "products",
        "version",
        "create",
        "--id",
        "p1",
        "--input",
        str(source),
        "--bump",
        "major",
        "--mode",
        "agent",
    ]
    assert main(args) == 1
    error = json.loads(capsys.readouterr().out)["error"]
    assert expected in error
    assert len(writes) == 1
    if failure != "transport":
        assert "inspect it before retrying" in error


@pytest.mark.parametrize(
    "case,expected",
    [
        ("readonly", "read-only"),
        ("digest", "digest does not match"),
        ("changed", "Source or target changed"),
    ],
)
def test_ontos_version_blocks_write_if_review_is_not_authorized_or_changes(
    monkeypatch, capsys, case, expected
):
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=case == "readonly",
    )
    calls = []

    def review(*args):
        calls.append(1)
        return {
            "review_sha256": (
                "changed" if case == "changed" and len(calls) > 1 else "approved"
            )
        }

    monkeypatch.setattr(_ontos_cli, "_version_review", review)

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def create_product(self, payload):
            pytest.fail("must not write")

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    args = [
        "databricks",
        "ontos",
        "products",
        "version",
        "create",
        "--id",
        "p1",
        "--input",
        "draft.yaml",
        "--bump",
        "major",
        "--mode",
        "agent",
    ]
    if case == "digest":
        args += ["--execute", "--reviewed-sha256", "wrong"]
    assert main(args) == 1
    assert expected in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize(
    "case,expected",
    [
        ("id", "product ID must match"),
        ("product_version", "productVersion must match"),
        ("reserved", "reserved ODPS metadata"),
        ("duplicate", "already uses that version"),
        ("resume_parent", "Resume target must be"),
        ("resume_version", "Resume target must be"),
        ("resume_status", "Resume target must be"),
        ("resume_reserved", "Resume target already has reserved ODPS metadata"),
    ],
)
def test_ontos_version_review_rejects_conflicting_source_or_resume_before_write(
    monkeypatch, capsys, tmp_path, case, expected
):
    import yaml
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    current = {
        "id": "p1",
        "name": "Native",
        "status": "draft",
        "version": "1.0.0",
        "customProperties": [],
    }
    if case == "reserved":
        current["customProperties"].append(
            {"property": "odpSourceProductId", "value": "other"}
        )
    draft = _ontos_cli._native_odps_draft(current, "4.1")
    details = draft["product"]["details"]["en"]
    details.update(visibility="private", type="dataset")
    if case == "id":
        details["productID"] = "other"
    if case == "product_version":
        details["productVersion"] = "9.0.0"
    source = tmp_path / "draft.yaml"
    source.write_text(yaml.safe_dump(draft))
    (tmp_path / "draft.yaml.baseline.json").write_text(
        json.dumps(
            {
                "product_id": "p1",
                "destination": profile.base_url,
                "sha256": _ontos_cli._fingerprint(current),
            }
        )
    )
    resume = {
        "id": "p2",
        "parentProductId": "p1",
        "status": "draft",
        "version": "2.0.0",
        "customProperties": [],
    }
    if case == "resume_parent":
        resume["parentProductId"] = "other"
    if case == "resume_version":
        resume["version"] = "3.0.0"
    if case == "resume_status":
        resume["status"] = "active"
    if case == "resume_reserved":
        resume["customProperties"].append(
            {"property": "odpSourceProductId", "value": "p1"}
        )

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get_product(self, ident):
            return deepcopy(current if ident == "p1" else resume)

        def list_product_versions(self, ident):
            return [{"id": "other", "version": "2.0.0"}] if case == "duplicate" else []

        def create_product(self, *a):
            pytest.fail("must not create")

        def update_product(self, *a):
            pytest.fail("must not update")

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    args = [
        "databricks",
        "ontos",
        "products",
        "version",
        "create",
        "--id",
        "p1",
        "--input",
        str(source),
        "--bump",
        "major",
        "--mode",
        "agent",
    ]
    if case.startswith("resume"):
        args += ["--resume-id", "p2"]
    assert main(args) == 1
    assert expected in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize(
    "failure,expected",
    [
        ("no_id", "distinct version ID"),
        ("lineage", "requested parent and version"),
        ("status", "version must be a draft"),
        ("native_before", "did not preserve all checked native fields"),
        ("update", "Failed while updating the version"),
        ("verify", "Failed while verifying the version"),
        ("native_after", "updated version did not preserve"),
    ],
)
def test_ontos_resume_reports_partial_version_failures_without_retry(
    tmp_path, monkeypatch, capsys, failure, expected
):
    from copy import deepcopy
    from pathlib import Path
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    source = Path(__file__).parents[1] / "examples/product.yaml"
    _, mapped = _ontos_cli._source(source)
    current = {
        "id": "p1",
        "name": "Native",
        "status": "draft",
        "version": "1.0.0",
        "output_ports": [{"name": "orders"}],
    }
    clone = {
        "id": "p2",
        "name": "Native",
        "parentProductId": "p1",
        "status": "draft",
        "version": "2.0.0",
        "output_ports": [{"name": "orders"}],
        "customProperties": [],
    }
    resume = {} if failure == "no_id" else {"id": "p2"}
    review = {
        "review_sha256": "digest",
        "current": current,
        "proposed_odps": mapped.payload,
        "new_version": "2.0.0",
        "resume_target": resume,
    }
    monkeypatch.setattr(_ontos_cli, "_version_review", lambda *a: deepcopy(review))
    calls = []

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get_product(self, ident):
            reads = sum(1 for name in calls if name == "read")
            calls.append("read")
            result = deepcopy(
                clone if not any(name == "update" for name in calls) else self.updated
            )
            if failure == "lineage":
                result["parentProductId"] = "wrong"
            if failure == "status":
                result["status"] = "active"
            if failure == "native_before" or (failure == "native_after" and reads >= 2):
                result["output_ports"] = []
            if failure == "verify" and reads >= 1:
                result["customProperties"] = []
            return result

        def update_product(self, ident, payload):
            calls.append("update")
            if failure == "update":
                raise OSError("connection lost")
            self.updated = deepcopy(payload)
            return {"id": ident}

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    args = [
        "databricks",
        "ontos",
        "products",
        "version",
        "create",
        "--id",
        "p1",
        "--input",
        str(source),
        "--bump",
        "major",
        "--resume-id",
        "p2",
        "--mode",
        "agent",
    ]
    assert main(args) == 1
    error = json.loads(capsys.readouterr().out)["error"]
    assert expected in error and "inspect it before retrying" in error
    assert calls.count("update") <= 1


@pytest.mark.parametrize(
    "case,expected",
    [
        ("readonly", "read-only"),
        ("empty", "No eligible"),
        ("decline", "cancel"),
        ("eof", "cancel"),
        ("changed_batch", "Sources or destination changed"),
        ("changed_item", "Source or destination changed"),
        ("write_failure", "failed"),
    ],
)
def test_ontos_batch_creation_stops_on_review_or_write_failure(
    tmp_path, monkeypatch, capsys, case, expected
):
    from copy import deepcopy
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import IntegrationError

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=case == "readonly",
    )
    folder = tmp_path / "products"
    folder.mkdir()
    one = folder / "one.yaml"
    two = folder / "two.yaml"
    one.write_text("first")
    two.write_text("second")
    entries = [
        {
            "file": str(one),
            "status": "eligible",
            "review": {"review_sha256": "item1", "proposed": {"id": "one"}},
        },
        {
            "file": str(two),
            "status": "eligible",
            "review": {"review_sha256": "item2", "proposed": {"id": "two"}},
        },
    ]
    if case == "empty":
        entries = [{"file": str(one), "status": "skipped", "reason": "bad source"}]
    batch_calls = []

    def batch(*args):
        batch_calls.append(1)
        return {
            "review_sha256": (
                "changed"
                if case == "changed_batch" and len(batch_calls) > 1
                else "batch"
            ),
            "products": deepcopy(entries),
        }

    monkeypatch.setattr(_ontos_cli, "_directory_review", batch)
    monkeypatch.setattr(
        _ontos_cli,
        "_review",
        lambda adapter, args: {
            "review_sha256": (
                "changed"
                if case == "changed_item"
                else ("item1" if args.input == str(one) else "item2")
            )
        },
    )
    writes = []

    def execute(adapter, review):
        writes.append(review["proposed"]["id"])
        if case == "write_failure":
            raise IntegrationError("write may have succeeded")
        return {"id": "created"}, None

    monkeypatch.setattr(_ontos_cli, "_execute_create", execute)
    monkeypatch.setattr(_ontos_cli, "_verify_write", lambda *args: None)

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    if case in ("empty", "decline", "eof"):
        monkeypatch.setattr(_ontos_cli.sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr(_ontos_cli.sys.stdout, "isatty", lambda: True)

        def confirm(prompt):
            if case == "eof":
                raise EOFError
            return "n"

        monkeypatch.setattr("builtins.input", confirm)
        extra = []
    else:
        extra = ["--mode", "agent"]
    assert main(["databricks", "ontos", "products", "create", str(folder)] + extra) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    if case == "empty":
        assert '"skipped"' in text
    elif case in ("decline", "eof"):
        assert not writes
    else:
        assert expected in text
    if case in ("changed_item", "write_failure"):
        assert "Batch stopped after a previous failure" in text
        assert len(writes) == (1 if case == "write_failure" else 0)
    else:
        assert not writes


@pytest.mark.parametrize(
    "failure,expected",
    [
        ("product_write", "product unknown may exist"),
        ("preservation", "ODPS preservation could not be verified"),
        ("link", "did not confirm the product-contract link"),
        ("odcs", "ODCS source preservation could not be verified"),
    ],
)
def test_ontos_contract_import_partial_failure_reports_inspection_ids_without_retry(
    monkeypatch, capsys, failure, expected
):
    from copy import deepcopy
    from pathlib import Path
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    source = Path(__file__).parents[1] / "examples/product.yaml"
    _, mapped = _ontos_cli._source(source)
    contract = {"id": "contract-source", "name": "Orders", "version": "1.0.0"}
    proposed = deepcopy(mapped.payload)
    proposed["customProperties"].append(
        {"property": "odpSourceOdcs31", "value": json.dumps(contract)}
    )
    review = {
        "review_sha256": "digest",
        "action": "create",
        "proposed": proposed,
        "contract": {"document": contract, "deliverable": {"name": "contract"}},
    }
    monkeypatch.setattr(_ontos_cli, "_review", lambda *a: deepcopy(review))
    calls = []

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def import_odcs(self, document):
            calls.append("contract")
            return "contract-id"

        def create_product(self, payload):
            calls.append("create")
            self.product = deepcopy(payload)
            if failure == "product_write":
                raise OSError("connection lost")
            return {"id": "product-id"}

        def get_product(self, ident):
            result = deepcopy(self.product)
            if failure == "preservation":
                result["customProperties"] = []
            if failure == "odcs":
                for prop in result["customProperties"]:
                    if prop.get("property") == "odpSourceOdcs31":
                        prop["value"] = "{}"
            return result

        def get_product_contracts(self, ident):
            return [] if failure == "link" else ["contract-id"]

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "create",
                str(source),
                "--with-contract",
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    error = json.loads(capsys.readouterr().out)["error"]
    assert (
        expected in error
        and "Contract contract-id" in error
        and "Inspect both before retrying" in error
    )
    assert calls == ["contract", "create"]


@pytest.mark.parametrize(
    "version,profile,expected",
    [
        ("4.1", "custom", "Contract profiles are only supported for ODPS 4.2"),
        ("4.2", "missing", "Requested ODPS 4.2 contract profile is missing"),
    ],
)
def test_ontos_contract_profile_must_match_odps_version(
    ontos_adapter, tmp_path, capsys, version, profile, expected
):
    from pathlib import Path
    import yaml

    fixture = (
        "examples/product.yaml"
        if version == "4.1"
        else "tests/fixtures/odps_v42_profiles.yaml"
    )
    doc = yaml.safe_load((Path(__file__).parents[1] / fixture).read_text())
    binding = {
        "id": "c1",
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
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "create",
                str(source),
                "--with-contract",
                "--contract-profile",
                profile,
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    assert expected in json.loads(capsys.readouterr().out)["error"]


def test_ontos_version_read_stops_after_four_not_found_responses(monkeypatch):
    from open_data_products.integrations import _ontos_cli
    from open_data_products.integrations.config import IntegrationError

    attempts = []

    def get(ident):
        attempts.append(ident)
        raise IntegrationError("Ontos returned HTTP 404")

    monkeypatch.setattr(_ontos_cli.time, "sleep", lambda _: None)
    with pytest.raises(IntegrationError, match="HTTP 404"):
        _ontos_cli._get_created_version(SimpleNamespace(get_product=get), "p2")
    assert attempts == ["p2"] * 4


def test_ontos_native_draft_includes_only_present_source_fields(ontos_adapter, capsys):
    current, _ = ontos_adapter
    current.update(status="active", description=None, version=None)
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "get",
                "--id",
                "p1",
                "--format",
                "odps-draft",
                "--json",
            ]
        )
        == 0
    )
    details = json.loads(capsys.readouterr().out)["product"]["details"]["en"]
    assert details == {"productID": "p1", "name": "Original"}


def test_ontos_create_rejects_non_mapping_odps_input(ontos_adapter, tmp_path, capsys):
    source = tmp_path / "product.yaml"
    source.write_text("- not\n- a mapping\n")
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "create",
                str(source),
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    assert (
        "ODPS input must be a mapping" in json.loads(capsys.readouterr().out)["error"]
    )


@pytest.mark.parametrize("answer", ["no", "eof"])
def test_ontos_interactive_version_decline_or_eof_never_writes(
    monkeypatch, capsys, answer
):
    from open_data_products.integrations import _ontos_cli

    profile = SimpleNamespace(
        platform="databricks",
        name="ontos",
        base_url="https://ontos.example.test",
        read_only=False,
    )
    monkeypatch.setattr(
        _ontos_cli, "_version_review", lambda *a: {"review_sha256": "digest"}
    )
    monkeypatch.setattr(_ontos_cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(_ontos_cli.sys.stdout, "isatty", lambda: True)

    def confirm(prompt):
        if answer == "eof":
            raise EOFError
        return "no"

    monkeypatch.setattr("builtins.input", confirm)

    class Adapter:
        def __init__(self, p):
            self.profile = p

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def create_product(self, payload):
            pytest.fail("must not create")

    monkeypatch.setattr(_ontos_cli, "_select", lambda *a: ("connections.yaml", profile))
    monkeypatch.setattr(_ontos_cli, "open_integration", Adapter)
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "version",
                "create",
                "--id",
                "p1",
                "--input",
                "draft.yaml",
                "--bump",
                "major",
            ]
        )
        == 1
    )
    assert "digest" in capsys.readouterr().out


def test_ontos_update_rejects_symlink_retrieval_baseline(
    ontos_adapter, tmp_path, capsys
):
    current, _ = ontos_adapter
    source = tmp_path / "native.json"
    source.write_text(json.dumps(current))
    external = tmp_path / "baseline.json"
    external.write_text("{}")
    (tmp_path / "native.json.baseline.json").symlink_to(external)
    assert (
        main(
            [
                "databricks",
                "ontos",
                "products",
                "update",
                "--id",
                "p1",
                "--native-input",
                str(source),
                "--mode",
                "agent",
            ]
        )
        == 1
    )
    assert (
        "baseline is missing or invalid" in json.loads(capsys.readouterr().out)["error"]
    )
    assert external.read_text() == "{}"
