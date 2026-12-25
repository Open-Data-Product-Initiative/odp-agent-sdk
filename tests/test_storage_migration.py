"""Schema upgrades preserve active workspace data."""

import json
import os
import sqlite3

import pytest

from open_data_products.cli import main

from open_data_products.persistence import StorageError, StorageProfile, StoreManager

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX storage permissions")

# Exact schema and ledger checksum from the shipped version 2.
_DDL_V2 = (
    "CREATE TABLE sys_imports (workspace_id TEXT NOT NULL, fingerprint TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('staging','quarantined')), imported INTEGER NOT NULL DEFAULT 0, updated_ms INTEGER NOT NULL, PRIMARY KEY(workspace_id,fingerprint), FOREIGN KEY(workspace_id) REFERENCES sys_workspaces(workspace_id))",
    "CREATE TABLE legacy_import_entries (workspace_id TEXT NOT NULL, fingerprint TEXT NOT NULL, legacy_digest TEXT NOT NULL, stored_ms INTEGER NOT NULL, response_json TEXT NOT NULL, PRIMARY KEY(workspace_id,fingerprint,legacy_digest), FOREIGN KEY(workspace_id,fingerprint) REFERENCES sys_imports(workspace_id,fingerprint))",
)

_V2_CHECKSUM = "9c2524c14f09a2326b7592c5a6a20ee635ee068bac5a9489f100dbd852a07723"
_CURRENT_TABLES = {
    "sys_store",
    "sys_migrations",
    "sys_workspaces",
    "cache_entries",
    "cache_leases",
    "cache_usage",
}


def tables(conn):
    return {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }


def historical_store(tmp_path, version):
    profile = StorageProfile(
        path=tmp_path / "private" / "store.db", journal_mode="delete"
    )
    manager = StoreManager(profile)
    store_id = manager.initialize()["store_id"]
    with manager.open() as session:
        session.cache.put("example", "item", {"value": 7}, ttl_seconds=120)
    with manager.open("other-workspace") as other:
        other_id = other._workspace_id
    with sqlite3.connect(str(profile.path)) as conn:
        assert tables(conn) == _CURRENT_TABLES
        conn.execute("DELETE FROM sys_migrations WHERE owner='sdk' AND version=3")
        if version == 2:
            for statement in _DDL_V2:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO sys_migrations VALUES ('sdk',2,'core-0002',?,0)",
                (_V2_CHECKSUM,),
            )
    return manager, store_id, other_id


def migrate_cli(tmp_path, profile, *flags):
    return main(
        [
            "storage",
            "migrate",
            "--workspace",
            str(tmp_path),
            "--path",
            str(profile.path),
            "--journal-mode",
            profile.journal_mode,
            "--json",
            *flags,
        ]
    )


@pytest.mark.parametrize("version", [1, 2])
def test_empty_legacy_tables_upgrade_without_discard(tmp_path, capsys, version):
    manager, store_id, _ = historical_store(tmp_path, version)
    assert manager.status()["schema_version"] == version
    assert manager.status()["migration_required"]
    with pytest.raises(StorageError) as exc:
        manager.open()
    assert exc.value.code == "MIGRATION_REQUIRED"
    with pytest.raises(StorageError):
        manager.migrate()
    for _ in range(2):
        assert migrate_cli(tmp_path, manager.profile, "--quiesced") == 0
        status = json.loads(capsys.readouterr().out)
        assert status["schema_version"] == 3
        assert status["store_id"] == store_id
        assert not status["migration_required"]
    with manager.open() as session:
        assert tables(session._conn) == _CURRENT_TABLES
        assert session.cache.get("example", "item") == {"value": 7}
        session.cache.put("example", "second", {"value": 8}, ttl_seconds=60)
        assert session.cache.get("example", "second") == {"value": 8}


@pytest.mark.parametrize(("batches", "entries"), [(1, 0), (1, 2), (0, 1)])
def test_populated_store_requires_database_wide_consent(
    tmp_path, capsys, batches, entries
):
    manager, store_id, other_id = historical_store(tmp_path, 2)
    with sqlite3.connect(manager.profile.path) as conn:
        # An entries-only case covers databases written without FK enforcement.
        if batches:
            conn.execute(
                "INSERT INTO sys_imports VALUES (?, 'batch', 'quarantined', 99, 0)",
                (other_id,),
            )
        conn.executemany(
            "INSERT INTO legacy_import_entries VALUES (?, 'batch', ?, 0, '{}')",
            [(other_id, str(i)) for i in range(entries)],
        )
    assert migrate_cli(tmp_path, manager.profile, "--discard-legacy-imports") == 1
    assert json.loads(capsys.readouterr().err)["error"] == "INVALID_RECORD"
    assert migrate_cli(tmp_path, manager.profile, "--quiesced") == 1
    refusal = json.loads(capsys.readouterr().err)
    assert refusal["error"] == "LEGACY_IMPORTS_PRESENT"
    assert refusal["legacy_imports"] == {"batches": batches, "entries": entries}
    assert "--discard-legacy-imports" in refusal["message"]
    assert manager.status()["schema_version"] == 2
    with sqlite3.connect(manager.profile.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sys_imports").fetchone() == (batches,)
        assert conn.execute(
            "SELECT COUNT(*) FROM legacy_import_entries"
        ).fetchone() == (entries,)
    assert (
        migrate_cli(tmp_path, manager.profile, "--quiesced", "--discard-legacy-imports")
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["discarded_legacy_imports"] == {
        "batches": batches,
        "entries": entries,
    }
    assert result["schema_version"] == 3
    assert result["store_id"] == store_id
    with manager.open() as session:
        assert tables(session._conn) == _CURRENT_TABLES
        assert session.cache.get("example", "item") == {"value": 7}
    assert manager.migrate(quiesced=True)["schema_version"] == 3
