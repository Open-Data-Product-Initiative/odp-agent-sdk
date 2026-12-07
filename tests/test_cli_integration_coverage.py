"""CLI checks for safe OpenMetadata API requests and local output."""

import pytest

from open_data_products.cli import main


@pytest.fixture
def isolated_adapter(monkeypatch, tmp_path):
    from open_data_products.integrations import _guided_cli
    from open_data_products_openmetadata import cli

    config = tmp_path / "connections.yaml"
    config.write_text("version: 1\nconnections: {}\n")

    class Adapter:
        def __init__(self, profile):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def __getattr__(self, name):
            pytest.fail("unexpected remote operation: " + name)

    monkeypatch.setattr(_guided_cli, "_select", lambda *args: ("test", object()))
    monkeypatch.setattr(cli, "OpenMetadataAdapter", Adapter)
    return config


@pytest.mark.parametrize(
    "action,extra",
    [
        ("create", ["--source", "source.yaml", "--domain", "Banking", "--execute"]),
        ("contract-import", ["--source", "source.yaml", "--id", "123", "--execute"]),
        ("delete", ["--id", "123", "--execute", "--confirm-permanent"]),
        ("update", ["--id", "123", "--title", "Updated", "--execute"]),
    ],
)
def test_openmetadata_api_write_requires_review_digest_before_mutation(
    isolated_adapter, tmp_path, monkeypatch, capsys, action, extra
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "source.yaml").write_text("product: {}\n")
    args = [
        "openmetadata",
        "api",
        "products",
        action,
        "test",
        "--config",
        str(isolated_adapter),
    ] + extra
    assert main(args) == 1
    assert "requires --reviewed-sha256" in capsys.readouterr().err


def test_openmetadata_api_domain_creation_requires_review_digest(
    isolated_adapter, capsys
):
    args = [
        "openmetadata",
        "api",
        "domain-create",
        "test",
        "--config",
        str(isolated_adapter),
        "--name",
        "Banking",
        "--description",
        "Banking domain",
        "--type",
        "Aggregate",
        "--execute",
    ]
    assert main(args) == 1
    assert "requires --reviewed-sha256" in capsys.readouterr().err


def test_openmetadata_api_rejects_conflicting_owner_options(
    isolated_adapter, tmp_path, capsys
):
    source = tmp_path / "source.yaml"
    source.write_text("product: {}\n")
    args = [
        "openmetadata",
        "api",
        "products",
        "create",
        "test",
        "--config",
        str(isolated_adapter),
        "--source",
        str(source),
        "--domain",
        "Banking",
        "--owner",
        "user:alice",
        "--no-owner",
    ]
    assert main(args) == 1
    assert "--no-owner cannot be combined" in capsys.readouterr().err


@pytest.mark.parametrize(
    "extra,expected",
    [
        (["--include-extensions"], "--include-extensions requires native format"),
        (["--include-domains"], "--include-domains requires native format"),
        (["--provenance", "provenance.json"], "--provenance requires --output"),
        (["--normalize-updated-timestamps"], "Timestamp normalization requires"),
    ],
)
def test_openmetadata_api_get_rejects_incompatible_output_options(
    isolated_adapter, capsys, extra, expected
):
    args = [
        "openmetadata",
        "api",
        "products",
        "get",
        "test",
        "--config",
        str(isolated_adapter),
        "--id",
        "12345678-1234-1234-1234-123456789abc",
    ] + extra
    assert main(args) == 1
    assert expected in capsys.readouterr().err


@pytest.mark.parametrize(
    "config_text,expected",
    [
        ("version: [", "Cannot read connection configuration"),
        ("version: 3\nconnections: {}\n", "Invalid connection configuration"),
        (
            "version: 1\nconnections:\n  strange:\n    platform: unsupported\n",
            "Connection adapter is unavailable",
        ),
    ],
)
def test_openmetadata_api_list_reports_bad_configuration(
    tmp_path, capsys, config_text, expected
):
    config = tmp_path / "connections.yaml"
    config.write_text(config_text)
    assert main(["openmetadata", "api", "list", "--config", str(config)]) == 1
    assert expected in capsys.readouterr().err
