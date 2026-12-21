"""Storage must fail closed when private file protection is unavailable."""

import pytest
from open_data_products.persistence import StorageError, StorageProfile, StoreManager


def test_unverified_permissions_never_create_storage(tmp_path, monkeypatch):
    import open_data_products.persistence as storage

    monkeypatch.setattr(storage, "_secure_permissions_supported", lambda: False)
    path = tmp_path / "private" / "store.sqlite3"
    profile = StorageProfile(path=path, journal_mode="delete")
    with pytest.raises(StorageError) as exc:
        StoreManager(profile).initialize()
    assert exc.value.code == "UNSUPPORTED_CAPABILITY"
    assert not path.exists()


def test_sdk_import_still_works_without_sqlite(tmp_path):
    import subprocess
    import sys

    code = """
import importlib.abc,sys
class BlockSQLite(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname == "sqlite3": raise ModuleNotFoundError("blocked",name="sqlite3")
sys.meta_path.insert(0,BlockSQLite())
import open_data_products
exec("from open_data_products import *")
print("ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
