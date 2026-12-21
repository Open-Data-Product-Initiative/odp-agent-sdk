"""Legacy Semantics import remains explicit, scoped and quarantined."""

import pytest

from open_data_products.persistence import StorageError, StorageProfile, StoreManager

pytestmark = pytest.mark.skipif(
    __import__("os").name != "posix",
    reason="Private storage ACL verification not yet supported on this platform",
)


def _profile(tmp_path):
    return StorageProfile(
        path=tmp_path / "private" / "storage.sqlite3", journal_mode="delete"
    )


def test_schema_upgrade_is_explicit_and_preserves_v1_data(tmp_path):
    from open_data_products import persistence as store

    p = _profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as s:
        s.cache.put("test.namespace", "existing", {"value": 7}, ttl_seconds=60)
    # Recreate the previously shipped development v1 state; v2 is additive.
    import sqlite3

    with sqlite3.connect(str(p.path)) as conn:
        conn.execute("DROP TABLE legacy_import_entries")
        conn.execute("DROP TABLE sys_imports")
        conn.execute("DELETE FROM sys_migrations WHERE owner=? AND version=2", ("sdk",))
    assert manager.status()["migration_required"] is True
    with pytest.raises(StorageError) as exc:
        manager.open()
    assert exc.value.code == "MIGRATION_REQUIRED"
    with pytest.raises(StorageError):
        manager.migrate(quiesced=False)
    assert manager.migrate(quiesced=True)["schema_version"] == 2
    assert manager.migrate(quiesced=True)["schema_version"] == 2
    with manager.open() as s:
        assert s.cache.get("test.namespace", "existing") == {"value": 7}
