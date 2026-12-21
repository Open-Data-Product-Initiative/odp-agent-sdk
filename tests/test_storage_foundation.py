"""File-backed foundation contract for optional SDK storage."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from open_data_products.persistence import StorageError, StorageProfile, StoreManager

pytestmark = pytest.mark.skipif(
    os.name != "posix",
    reason="Secure storage permissions not yet verified on this platform",
)


def profile(tmp_path, mode="delete"):
    return StorageProfile(
        path=tmp_path / "private" / "store.sqlite3", journal_mode=mode
    )


def test_status_and_import_do_not_create_database(tmp_path):
    p = profile(tmp_path)
    assert StoreManager(p).status()["initialized"] is False
    assert not p.path.exists()
    assert not p.path.parent.exists()


def test_initialize_is_idempotent_and_workspace_isolated(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    first = manager.initialize()
    assert manager.initialize()["store_id"] == first["store_id"]
    with manager.open(workspace="one") as one:
        one.cache.put("test.example", "key", {"candidates": []}, ttl_seconds=120)
        assert one.cache.get("test.example", "key")["candidates"] == []
    with manager.open(workspace="two") as two:
        assert two.cache.get("test.example", "key") is None
    if os.name == "posix":
        assert p.path.stat().st_mode & 0o077 == 0
        assert p.path.parent.stat().st_mode & 0o077 == 0


def test_unpatched_runtime_refuses_wal_without_creating_store(tmp_path, monkeypatch):
    import open_data_products.persistence as storage

    monkeypatch.setattr(storage, "_linked_version", lambda: (3, 50, 4))
    p = profile(tmp_path, "wal")
    with pytest.raises(StorageError) as exc:
        StoreManager(p).initialize()
    assert exc.value.code == "UNSAFE_RUNTIME"
    assert not p.path.exists()


def test_delete_mode_is_explicit_and_pragmas_apply(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    info = manager.initialize()
    assert info["journal_mode"] == "delete"
    with manager.open() as session:
        assert session._conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert session._conn.execute("PRAGMA synchronous").fetchone()[0] == 2
    with pytest.raises(StorageError) as exc:
        StoreManager(StorageProfile(path=p.path, journal_mode="wal")).open()
    assert exc.value.code in ("UNSAFE_RUNTIME", "STORE_INCOMPATIBLE")


def test_migration_checksum_tampering_is_refused(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with sqlite3.connect(str(p.path)) as conn:
        conn.execute("UPDATE sys_migrations SET checksum = 'wrong'")
    with pytest.raises(StorageError) as exc:
        manager.open()
    assert exc.value.code == "STORE_INCOMPATIBLE"


def test_expiry_and_invalid_scope_are_explicit(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as session:
        with pytest.raises(StorageError):
            session.cache.put("bad namespace", "key", {}, ttl_seconds=1)
        session.cache.put(
            "valid.namespace", "expired", {"candidates": []}, ttl_seconds=1, now_ms=1000
        )
        assert session.cache.get("valid.namespace", "expired", now_ms=2001) is None


def test_separate_interpreter_can_read_same_workspace(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open(workspace="shared") as session:
        session.cache.put("test.namespace", "a", {"value": 42}, ttl_seconds=120)
    program = "from open_data_products.persistence import *; import sys; p=StorageProfile(path=sys.argv[1],journal_mode='delete'); s=StoreManager(p).open(workspace='shared'); print(s.cache.get('test.namespace','a')['value']); s.close()"
    child = subprocess.run(
        [sys.executable, "-c", program, str(p.path)],
        text=True,
        capture_output=True,
        check=True,
    )
    assert child.stdout.strip() == "42"


def test_workspace_storage_configuration_is_lazy_and_scoped(tmp_path):
    from open_data_products import open_workspace

    shared = tmp_path / "private" / "shared.sqlite3"
    first = tmp_path / "project-one"
    second = tmp_path / "project-two"
    first.mkdir()
    second.mkdir()
    for root in (first, second):
        (root / "connections.yaml").write_text(
            "version: 1\nstorage:\n  path: "
            + str(shared)
            + "\n  journal_mode: delete\n"
        )
    one = open_workspace(first).storage
    two = open_workspace(second).storage
    assert not shared.exists()
    one.initialize()
    with one.open() as session:
        session.cache.put("test.namespace", "example", {"value": 3}, ttl_seconds=60)
    with two.open() as session:
        assert session.cache.get("test.namespace", "example") is None


def test_status_refuses_symlink_database(tmp_path):
    p = profile(tmp_path)
    p.path.parent.mkdir(mode=0o700)
    target = tmp_path / "target"
    target.write_text("not a database")
    p.path.symlink_to(target)
    with pytest.raises(StorageError) as exc:
        StoreManager(p).status()
    assert exc.value.code == "INVALID_SCOPE"


def test_invalidation_fences_inflight_provider_result(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as first, manager.open() as second:

        def provider():
            second.cache.invalidate("test.namespace", "same")
            return {"value": "stale"}

        with pytest.raises(StorageError) as exc:
            first.cache.get_or_fetch("test.namespace", "same", provider, ttl_seconds=60)
        assert exc.value.code == "LEASE_LOST"
        assert second.cache.get("test.namespace", "same") is None


def test_provider_failure_does_not_cache_empty_or_strand_lease(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as session:

        def failure():
            raise ValueError("provider unavailable")

        with pytest.raises(ValueError):
            session.cache.get_or_fetch(
                "test.namespace", "item", failure, ttl_seconds=60
            )
        assert session.cache.get("test.namespace", "item") is None
        assert session.cache.get_or_fetch(
            "test.namespace", "item", lambda: {"value": 2}, ttl_seconds=60
        ) == {"value": 2}


@pytest.mark.parametrize("workers_count", [4, 8])
@pytest.mark.parametrize("journal", ["delete", "wal"])
def test_processes_coalesce_twenty_same_misses(tmp_path, workers_count, journal):
    from open_data_products.persistence import _wal_safe

    if journal == "wal" and not _wal_safe():
        pytest.skip("linked SQLite does not meet the WAL runtime policy")
    p = profile(tmp_path, journal)
    StoreManager(p).initialize()
    # Pre-create the workspace before starting simultaneous cache operations.
    with StoreManager(p).open():
        pass
    calls = tmp_path / "provider-calls.txt"
    script = """
import os,sys,time
from open_data_products.persistence import StorageProfile,StoreManager
p=StorageProfile(path=sys.argv[1],journal_mode=sys.argv[3])
s=StoreManager(p).open()
print("READY",flush=True)
sys.stdin.read(1)
for i in range(20):
 def fetch(i=i):
  fd=os.open(sys.argv[2],os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600)
  try: os.write(fd,(str(i)+"\\n").encode())
  finally: os.close(fd)
  time.sleep(.04)
  return {"value":i}
 assert s.cache.get_or_fetch("test.namespace",str(i),fetch,ttl_seconds=60,wait_seconds=15)=={"value":i}
s.close()
"""
    workers = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(p.path), str(calls), journal],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(workers_count)
    ]
    try:
        for worker in workers:
            assert worker.stdout.readline().strip() == "READY"
        for worker in workers:
            worker.stdin.write("x")
            worker.stdin.flush()
        for worker in workers:
            out, err = worker.communicate(timeout=40)
            assert worker.returncode == 0, err
    finally:
        for worker in workers:
            if worker.poll() is None:
                worker.kill()
                worker.wait()
    assert sorted(map(int, calls.read_text().splitlines())) == list(range(20))


def test_cache_quota_evicts_expired_then_oldest_only(tmp_path):
    p = StorageProfile(
        path=tmp_path / "private" / "store.sqlite3",
        journal_mode="delete",
        max_cache_entries=2,
        max_cache_bytes=4096,
    )
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as session:
        session.cache.put(
            "test.namespace", "old", {"value": 1}, ttl_seconds=60, now_ms=1000
        )
        session.cache.put(
            "test.namespace", "middle", {"value": 2}, ttl_seconds=60, now_ms=1001
        )
        session.cache.put(
            "test.namespace", "new", {"value": 3}, ttl_seconds=60, now_ms=1002
        )
        assert session.cache.get("test.namespace", "old", now_ms=1003) is None
        assert session.cache.get("test.namespace", "middle", now_ms=1003) == {
            "value": 2
        }
        assert session.cache.get("test.namespace", "new", now_ms=1003) == {"value": 3}


def test_cache_quota_rejects_record_larger_than_budget(tmp_path):
    p = StorageProfile(
        path=tmp_path / "private" / "store.sqlite3",
        journal_mode="delete",
        max_cache_bytes=64,
    )
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as session:
        with pytest.raises(StorageError) as exc:
            session.cache.put(
                "test.namespace", "large", {"data": "x" * 100}, ttl_seconds=60
            )
        assert exc.value.code == "QUOTA_EXCEEDED"
        assert session.cache.get("test.namespace", "large") is None


def test_direct_cache_write_fences_an_inflight_fetch(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open() as first, manager.open() as second:

        def provider():
            second.cache.put("test.namespace", "same", {"value": "new"}, ttl_seconds=60)
            return {"value": "stale"}

        with pytest.raises(StorageError) as exc:
            first.cache.get_or_fetch("test.namespace", "same", provider, ttl_seconds=60)
        assert exc.value.code == "LEASE_LOST"
        assert second.cache.get("test.namespace", "same") == {"value": "new"}


def test_initialization_refuses_unverified_platform_permissions(tmp_path, monkeypatch):
    import open_data_products.persistence as storage

    monkeypatch.setattr(storage, "_secure_permissions_supported", lambda: False)
    p = profile(tmp_path)
    with pytest.raises(StorageError) as exc:
        StoreManager(p).initialize()
    assert exc.value.code == "UNSUPPORTED_CAPABILITY"
    assert not p.path.exists()


def test_crashed_lease_owner_is_recovered_after_expiry(tmp_path):
    p = profile(tmp_path)
    manager = StoreManager(p)
    manager.initialize()
    with manager.open():
        pass
    script = """
import sys,time
from open_data_products.persistence import StorageProfile,StoreManager
s=StoreManager(StorageProfile(path=sys.argv[1],journal_mode="delete")).open()
def fetch():
 print("ACQUIRED",flush=True)
 time.sleep(60)
 return {"value":"old"}
s.cache.get_or_fetch("test.namespace","key",fetch,ttl_seconds=60,lease_seconds=.5)
"""
    owner = subprocess.Popen(
        [sys.executable, "-c", script, str(p.path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert owner.stdout.readline().strip() == "ACQUIRED"
        owner.kill()
        owner.wait(timeout=5)
        with manager.open() as session:
            assert session.cache.get_or_fetch(
                "test.namespace",
                "key",
                lambda: {"value": "new"},
                ttl_seconds=60,
                wait_seconds=5,
                lease_seconds=2,
            ) == {"value": "new"}
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait()


def test_explicit_workspace_key_is_stable_across_directories(tmp_path):
    from open_data_products import open_workspace

    path = tmp_path / "private" / "db.sqlite3"
    managers = []
    for name in ("first", "second"):
        root = tmp_path / name
        root.mkdir()
        (root / "connections.yaml").write_text(
            "version: 1\nstorage:\n  path: "
            + str(path)
            + "\n  journal_mode: delete\n  workspace: stable-id\n"
        )
        managers.append(open_workspace(root).storage)
    managers[0].initialize()
    with managers[0].open() as one:
        one.cache.put("test.namespace", "field", {"value": 1}, ttl_seconds=60)
    with managers[1].open() as two:
        assert two.cache.get("test.namespace", "field") == {"value": 1}


def test_cache_rejects_non_string_object_keys_without_mutating_store(tmp_path):
    manager = StoreManager(profile(tmp_path))
    manager.initialize()
    with manager.open() as session:
        with pytest.raises(StorageError) as exc:
            session.cache.put(
                "test.namespace", "key", {"nested": {1: "value"}}, ttl_seconds=10
            )
        assert exc.value.code == "INVALID_RECORD"
        assert session.cache.get("test.namespace", "key") is None


def test_cache_lookup_exposes_creation_expiry_and_empty_status(tmp_path):
    manager = StoreManager(profile(tmp_path))
    manager.initialize()
    with manager.open() as session:
        assert (
            session.cache.lookup("test.namespace", "key", now_ms=1000)["status"]
            == "missing"
        )
        session.cache.put(
            "test.namespace", "key", {"candidates": []}, ttl_seconds=2, now_ms=1000
        )
        record = session.cache.lookup("test.namespace", "key", now_ms=1500)
        assert record["status"] == "fresh"
        assert record["created_at"] == "1970-01-01T00:00:01Z"
        assert record["expires_at"] == "1970-01-01T00:00:03Z"
        assert record["value"] == {"candidates": []}
        assert (
            session.cache.lookup("test.namespace", "key", now_ms=3000)["status"]
            == "expired"
        )


def test_expired_lease_owner_cannot_overwrite_takeover(tmp_path):
    manager = StoreManager(profile(tmp_path))
    manager.initialize()
    with manager.open() as first, manager.open() as second:

        def late_provider():
            second._conn.execute("UPDATE cache_leases SET lease_until_ms=0")
            second._conn.commit()
            assert second.cache.get_or_fetch(
                "test.namespace", "key", lambda: {"value": "new"}, ttl_seconds=60
            ) == {"value": "new"}
            return {"value": "old"}

        with pytest.raises(StorageError) as exc:
            first.cache.get_or_fetch(
                "test.namespace", "key", late_provider, ttl_seconds=60
            )
        assert exc.value.code == "LEASE_LOST"
        assert second.cache.get("test.namespace", "key") == {"value": "new"}
