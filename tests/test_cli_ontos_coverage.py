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


@pytest.mark.parametrize("action", ["compare"])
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
