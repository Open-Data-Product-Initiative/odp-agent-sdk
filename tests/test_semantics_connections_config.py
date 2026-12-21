"""Shared storage settings use the explicitly selected connections file."""

import os
from pathlib import Path

import pytest

from open_data_products.integrations.config import load_integration_config
from open_data_products.plugins import open_workspace
from open_data_products.persistence import StorageError

pytestmark = pytest.mark.skipif(
    os.name != "posix", reason="SQLite storage permissions are not verified on Windows"
)


def test_storage_settings_are_read_from_selected_connection_file(tmp_path):
    db = tmp_path / "private" / "cache.sqlite3"
    config = tmp_path / "selected.yaml"
    config.write_text(
        "version: 1\ndefault_connection: semantics\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\nstorage:\n  path: "
        + str(db)
        + "\n  journal_mode: delete\n"
    )
    before = config.read_bytes()
    assert load_integration_config(config).select().platform == "semantics"
    workspace = open_workspace(tmp_path, connections_file=config)
    assert workspace.connections.select().name == "semantics"
    assert workspace.storage.profile.path == db
    assert not db.exists()
    assert config.read_bytes() == before


def test_old_workspace_storage_settings_are_not_silently_ignored(tmp_path):
    marker = tmp_path / ".open-data-products"
    marker.mkdir()
    (marker / "workspace.yaml").write_text(
        "version: 1\nstorage:\n  journal_mode: delete\n"
    )
    with pytest.raises(StorageError) as exc:
        open_workspace(tmp_path).storage
    assert exc.value.code == "MIGRATION_REQUIRED"


def test_storage_connection_config_cannot_be_a_symlink(tmp_path):
    actual = tmp_path / "real.yaml"
    actual.write_text("version: 1\nstorage: {}\n")
    (tmp_path / "connections.yaml").symlink_to(actual)
    with pytest.raises(StorageError):
        open_workspace(tmp_path).storage


def test_semantics_plugin_config_isolated_and_validated(tmp_path):
    from open_data_products_semantics.sqlite_cache import SQLiteVocabularyCache

    db = tmp_path / "private" / "cache.sqlite3"
    (tmp_path / "connections.yaml").write_text(
        "version: 1\nstorage:\n  path: " + str(db) + "\n  journal_mode: delete\n"
    )
    workspace = open_workspace(tmp_path)
    workspace.storage.initialize()
    assert SQLiteVocabularyCache.from_workspace(workspace).rest_workers == 1
    config = workspace.plugin_data("semantics").path("config.yaml")
    assert not config.exists()
    config.parent.mkdir(parents=True)
    config.write_text("version: 1\nplugin_id: other\nsettings: {}\n")
    with pytest.raises(ValueError, match="plugin configuration"):
        SQLiteVocabularyCache.from_workspace(workspace)
    config.write_text(
        "version: 1\nplugin_id: semantics\nsettings:\n  search:\n    rest_workers: 3\n"
    )
    assert SQLiteVocabularyCache.from_workspace(workspace).rest_workers == 3
    assert not workspace.plugin_data("reference-plugin").path("config.yaml").exists()


def test_cli_uses_one_selected_connection_file_and_plugin_settings(
    tmp_path, monkeypatch, capsys
):
    import json
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    db = tmp_path / "private" / "store.sqlite3"
    config = tmp_path / "connections.yaml"
    config.write_text(
        "version: 1\ndefault_connection: semantics\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\nstorage:\n  path: "
        + str(db)
        + "\n  journal_mode: delete\n"
    )
    plugin = workspace / ".open-data-products" / "plugins" / "semantics"
    plugin.mkdir(parents=True)
    (plugin / "config.yaml").write_text(
        "version: 1\nplugin_id: semantics\nsettings:\n  cache:\n    ttl_seconds: 100\n    empty_ttl_seconds: 10\n"
    )
    assert (
        main(
            [
                "storage",
                "init",
                "--workspace",
                str(workspace),
                "--config",
                str(config),
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    calls = []

    def fetch(term, endpoint, **kwargs):
        calls.append(term)
        return {"candidates": []}

    monkeypatch.setattr(cli, "search_concepts", fetch)
    args = [
        "semantics",
        "search",
        "--term",
        "wind",
        "--config",
        str(config),
        "--cache-workspace",
        str(workspace),
        "--json",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["cache"]["source"] == "service"
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["cache"]["source"] == "cache"
    assert calls == ["wind"]
    assert not (workspace / "connections.yaml").exists()
