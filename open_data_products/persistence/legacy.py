"""Remove previously staged legacy cache records without affecting active cache."""

import re
from . import StorageError, StoreManager, sqlite3

_KEY = re.compile(r"^[0-9a-f]{64}$")


def purge_legacy_import(manager, fingerprint, confirmed=False):
    """Permanently remove one quarantined import; never touch the JSON source."""
    if (
        not isinstance(manager, StoreManager)
        or confirmed is not True
        or not isinstance(fingerprint, str)
        or not _KEY.fullmatch(fingerprint)
    ):
        raise StorageError(
            "INVALID_RECORD", "A fingerprint and explicit confirmation are required"
        )
    with manager.open() as session:
        conn, workspace = session._conn, session._workspace_id
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                "DELETE FROM legacy_import_entries WHERE workspace_id=? AND fingerprint=?",
                (workspace, fingerprint),
            )
            count = result.rowcount
            conn.execute(
                "DELETE FROM sys_imports WHERE workspace_id=? AND fingerprint=?",
                (workspace, fingerprint),
            )
            conn.commit()
            return {"purged": count}
        except sqlite3.Error:
            conn.rollback()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot purge the staged legacy import"
            ) from None
        except BaseException:
            conn.rollback()
            raise


def list_legacy_imports(manager):
    """List staged-import identifiers and counts for the selected workspace."""
    if not isinstance(manager, StoreManager):
        raise StorageError("INVALID_RECORD", "Invalid storage manager")
    with manager.open() as session:
        try:
            rows = session._conn.execute(
                "SELECT fingerprint,status,imported FROM sys_imports WHERE workspace_id=? ORDER BY fingerprint LIMIT 1000",
                (session._workspace_id,),
            ).fetchall()
        except sqlite3.Error:
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot list staged legacy imports"
            ) from None
    return {
        "imports": [
            {"fingerprint": row[0], "status": row[1], "entries": row[2]} for row in rows
        ],
        "limit": 1000,
    }
