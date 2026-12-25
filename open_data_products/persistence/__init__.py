"""Explicit, workspace-scoped local persistence foundation.

No file is created on import, workspace opening, or a status check. This
initial API stores disposable cache records only; it is not a review store.
"""

from dataclasses import dataclass
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import random

try:
    import sqlite3
except ImportError:
    sqlite3 = None
import sys
import time
from urllib.parse import quote
import uuid

_API_VERSION = 1
_SCHEMA_VERSION = 3
_FORMAT_VERSION = 1
_IDENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
_MAX_VALUE = 1024 * 1024
_DDL = (
    "CREATE TABLE sys_store (singleton INTEGER PRIMARY KEY CHECK(singleton=1), store_id TEXT NOT NULL UNIQUE, format_version INTEGER NOT NULL CHECK(format_version=1), journal_mode TEXT NOT NULL CHECK(journal_mode IN ('wal','delete')), created_ms INTEGER NOT NULL)",
    "CREATE TABLE sys_workspaces (workspace_id TEXT PRIMARY KEY, workspace_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL CHECK(status IN ('active','archived')), created_ms INTEGER NOT NULL, updated_ms INTEGER NOT NULL)",
    "CREATE TABLE sys_migrations (owner TEXT NOT NULL, version INTEGER NOT NULL, migration_id TEXT NOT NULL, checksum TEXT NOT NULL, applied_ms INTEGER NOT NULL, PRIMARY KEY(owner,version))",
    "CREATE TABLE cache_usage (workspace_id TEXT PRIMARY KEY, entry_count INTEGER NOT NULL CHECK(entry_count>=0), value_bytes INTEGER NOT NULL CHECK(value_bytes>=0), FOREIGN KEY(workspace_id) REFERENCES sys_workspaces(workspace_id))",
    "CREATE TABLE cache_entries (workspace_id TEXT NOT NULL, namespace TEXT NOT NULL, key_digest TEXT NOT NULL, value_json TEXT NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes>=0), created_ms INTEGER NOT NULL, expires_ms INTEGER NOT NULL, PRIMARY KEY(workspace_id,namespace,key_digest), FOREIGN KEY(workspace_id) REFERENCES sys_workspaces(workspace_id))",
    "CREATE TRIGGER cache_entries_insert AFTER INSERT ON cache_entries BEGIN UPDATE cache_usage SET entry_count=entry_count+1, value_bytes=value_bytes+NEW.size_bytes WHERE workspace_id=NEW.workspace_id; END",
    "CREATE TRIGGER cache_entries_delete AFTER DELETE ON cache_entries BEGIN UPDATE cache_usage SET entry_count=entry_count-1, value_bytes=value_bytes-OLD.size_bytes WHERE workspace_id=OLD.workspace_id; END",
    "CREATE TRIGGER cache_entries_update AFTER UPDATE OF value_json,size_bytes ON cache_entries BEGIN UPDATE cache_usage SET value_bytes=value_bytes-OLD.size_bytes+NEW.size_bytes WHERE workspace_id=NEW.workspace_id; END",
    "CREATE INDEX cache_entries_expiry ON cache_entries(workspace_id,namespace,expires_ms)",
    "CREATE TABLE cache_leases (workspace_id TEXT NOT NULL, namespace TEXT NOT NULL, key_digest TEXT NOT NULL, owner_token TEXT NOT NULL, lease_until_ms INTEGER NOT NULL, PRIMARY KEY(workspace_id,namespace,key_digest), FOREIGN KEY(workspace_id) REFERENCES sys_workspaces(workspace_id))",
    "CREATE INDEX cache_leases_expiry ON cache_leases(workspace_id,namespace,lease_until_ms)",
)
_CHECKSUM = hashlib.sha256("\n".join(_DDL).encode("utf-8")).hexdigest()

# Keep the shipped v2 ledger signature for upgrades without creating its tables.
_CHECKSUM_V2 = "9c2524c14f09a2326b7592c5a6a20ee635ee068bac5a9489f100dbd852a07723"
_DDL_V3 = (
    "DROP TABLE legacy_import_entries",
    "DROP TABLE sys_imports",
)
_CHECKSUM_V3 = hashlib.sha256("\n".join(_DDL_V3).encode("utf-8")).hexdigest()


class StorageError(Exception):
    """A stable storage failure without backend details."""

    def __init__(self, code, message, *, details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _linked_version():
    if sqlite3 is None:
        raise StorageError(
            "UNSUPPORTED_CAPABILITY", "Python SQLite support is unavailable"
        )
    return tuple(sqlite3.sqlite_version_info)


def _wal_safe():
    version = _linked_version()
    # Conservative policy: accept upstream fixed release series; vendor
    # backports are not accepted without a separately verified source identity.
    return version >= (3, 51, 3)


def default_storage_path():
    """Return the default local user data location without creating it."""
    if sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    if not root.is_absolute():
        raise StorageError("INVALID_SCOPE", "Storage data location must be absolute")
    return root / "open-data-products" / "storage" / "default.sqlite3"


@dataclass(frozen=True)
class StorageProfile:
    """Select one local database and an explicit SQLite journal mode."""

    path: object = None
    journal_mode: str = "wal"
    busy_timeout_ms: int = 5000
    max_cache_entries: int = 100000
    max_cache_bytes: int = 104857600

    def __post_init__(self):
        try:
            path = Path(self.path) if self.path is not None else default_storage_path()
        except (TypeError, ValueError):
            raise StorageError(
                "INVALID_SCOPE", "Storage path must be an absolute file path"
            ) from None
        if not path.is_absolute() or path.name in ("", ".", "..") or ".." in path.parts:
            raise StorageError(
                "INVALID_SCOPE", "Storage path must be an absolute file path"
            )
        if self.journal_mode not in ("wal", "delete"):
            raise StorageError("INVALID_RECORD", "Unsupported SQLite journal mode")
        if (
            type(self.busy_timeout_ms) is not int
            or not 1 <= self.busy_timeout_ms <= 30000
        ):
            raise StorageError("INVALID_RECORD", "Invalid SQLite busy timeout")
        if (
            type(self.max_cache_entries) is not int
            or not 1 <= self.max_cache_entries <= 10000000
            or type(self.max_cache_bytes) is not int
            or not 1 <= self.max_cache_bytes <= 10737418240
        ):
            raise StorageError("INVALID_RECORD", "Invalid cache quota")
        object.__setattr__(self, "path", path)


def _identity(value):
    if not isinstance(value, str) or not _IDENT.fullmatch(value):
        raise StorageError("INVALID_SCOPE", "Invalid workspace or namespace identifier")
    return value


def _secure_permissions_supported():
    return os.name == "posix"


def _secure_path(path, creating=False):
    try:
        return _secure_path_impl(path, creating=creating)
    except OSError:
        raise StorageError(
            "PERMISSION_DENIED", "Cannot access the private storage location"
        ) from None


def _secure_path_impl(path, creating=False):
    if not _secure_permissions_supported():
        raise StorageError(
            "UNSUPPORTED_CAPABILITY",
            "Secure storage permissions are not verified on this platform",
        )
    # Refuse a symlink for the database or its immediate private directory.
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise StorageError(
            "INVALID_SCOPE", "Storage location must not contain symbolic links"
        )
    if creating:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.exists() and os.name == "posix":
        info = path.parent.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise StorageError(
                "PERMISSION_DENIED",
                "Storage directory must be private to the current user",
            )
    if path.exists() and os.name == "posix":
        info = path.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise StorageError(
                "PERMISSION_DENIED", "Storage file must be private to the current user"
            )


def _connection(profile, read_only=False):
    _linked_version()
    _secure_path(profile.path)
    if not profile.path.is_file():
        raise StorageError("MIGRATION_REQUIRED", "Initialize the storage profile first")
    if profile.journal_mode == "wal" and not _wal_safe():
        raise StorageError(
            "UNSAFE_RUNTIME", "This SQLite runtime is not approved for concurrent WAL"
        )
    conn = None
    try:
        uri = (
            "file:"
            + quote(str(profile.path), safe="/:")
            + ("?mode=ro" if read_only else "?mode=rw")
        )
        conn = sqlite3.connect(uri, uri=True, timeout=profile.busy_timeout_ms / 1000)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=" + str(profile.busy_timeout_ms))
        if not read_only:
            conn.execute("PRAGMA synchronous=FULL")
        return conn
    except sqlite3.Error:
        if conn is not None:
            conn.close()
        raise StorageError(
            "STORE_UNAVAILABLE", "Cannot open the storage profile"
        ) from None


def _verify(conn, profile, allow_pending=False):
    try:
        row = conn.execute(
            "SELECT store_id,format_version,journal_mode FROM sys_store"
        ).fetchall()
        migrations = conn.execute(
            "SELECT version,migration_id,checksum FROM sys_migrations WHERE owner=? ORDER BY version",
            ("sdk",),
        ).fetchall()
        expected = {
            1: ("core-0001", _CHECKSUM),
            2: ("core-0002", _CHECKSUM_V2),
            3: ("core-0003", _CHECKSUM_V3),
        }
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
        if (
            len(row) != 1
            or row[0][1:] != (_FORMAT_VERSION, profile.journal_mode)
            or journal != profile.journal_mode
            or not migrations
            or migrations[0][0] != 1
            or any(expected.get(v) != (name, digest) for v, name, digest in migrations)
        ):
            raise StorageError(
                "STORE_INCOMPATIBLE", "Storage format or journal mode is incompatible"
            )
        version = migrations[-1][0]
        if version < _SCHEMA_VERSION and not allow_pending:
            raise StorageError(
                "MIGRATION_REQUIRED", "Storage schema migration is required"
            )
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise StorageError(
                "STORE_INCOMPATIBLE", "Storage foreign keys are unavailable"
            )
        return row[0][0], version
    except sqlite3.Error:
        raise StorageError(
            "STORE_INCOMPATIBLE", "Storage schema is missing or unreadable"
        ) from None


class StoreManager:
    """Manage one explicitly initialized local storage profile."""

    def __init__(self, profile=None, workspace="default"):
        self._workspace = _identity(workspace)
        self.profile = profile or StorageProfile()
        if not isinstance(self.profile, StorageProfile):
            raise StorageError("INVALID_RECORD", "Invalid storage profile")

    def initialize(self):
        """Initialize once; never replace an existing or incompatible database."""
        p = self.profile
        if _linked_version() < (3, 24, 0):
            raise StorageError(
                "UNSUPPORTED_CAPABILITY", "SQLite 3.24 or newer is required"
            )
        if p.journal_mode == "wal" and not _wal_safe():
            raise StorageError(
                "UNSAFE_RUNTIME",
                "This SQLite runtime is not approved for concurrent WAL",
            )
        try:
            _secure_path(p.path, creating=True)
            created = False
            try:
                fd = os.open(str(p.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
                created = True
            except FileExistsError:
                pass
            _secure_path(p.path)
            conn = _connection(p)
            try:
                if not created:
                    store_id, _ = _verify(conn, p)
                    return {
                        "initialized": True,
                        "store_id": store_id,
                        "journal_mode": p.journal_mode,
                    }
                actual = (
                    conn.execute("PRAGMA journal_mode=" + p.journal_mode.upper())
                    .fetchone()[0]
                    .lower()
                )
                if actual != p.journal_mode:
                    raise StorageError(
                        "STORE_INCOMPATIBLE", "Requested journal mode is unavailable"
                    )
                conn.execute("BEGIN IMMEDIATE")
                for statement in _DDL:
                    conn.execute(statement)
                now = int(time.time() * 1000)
                store_id = str(uuid.uuid4())
                conn.execute(
                    "INSERT INTO sys_store VALUES (1,?,?,?,?)",
                    (store_id, _FORMAT_VERSION, p.journal_mode, now),
                )
                conn.execute(
                    "INSERT INTO sys_migrations VALUES (?,?,?,?,?)",
                    ("sdk", 1, "core-0001", _CHECKSUM, now),
                )
                conn.execute(
                    "INSERT INTO sys_migrations VALUES (?,?,?,?,?)",
                    ("sdk", 3, "core-0003", _CHECKSUM_V3, now),
                )
                conn.commit()
                _verify(conn, p)
                return {
                    "initialized": True,
                    "store_id": store_id,
                    "journal_mode": p.journal_mode,
                }
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()
        except StorageError:
            raise
        except (OSError, sqlite3.Error):
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot initialize the storage profile"
            ) from None

    def status(self):
        """Inspect an initialized store without creating a file."""
        _secure_path(self.profile.path)
        if not self.profile.path.exists():
            return {"initialized": False}
        conn = _connection(self.profile, read_only=True)
        try:
            store_id, version = _verify(conn, self.profile, allow_pending=True)
            return {
                "initialized": True,
                "store_id": store_id,
                "schema_version": version,
                "migration_required": version < _SCHEMA_VERSION,
                "journal_mode": self.profile.journal_mode,
                "sqlite_version": sqlite3.sqlite_version,
            }
        finally:
            conn.close()

    def migrate(self, quiesced=False, *, discard_legacy_imports=False):
        """Upgrade the schema after the operator stops other clients."""
        if quiesced is not True:
            raise StorageError(
                "INVALID_RECORD", "Stop other storage clients before migration"
            )
        discarded = None
        conn = _connection(self.profile)
        try:
            conn.execute("BEGIN IMMEDIATE")
            _, version = _verify(conn, self.profile, allow_pending=True)
            if version == 2:
                batches, entries = conn.execute(
                    "SELECT (SELECT COUNT(*) FROM sys_imports), "
                    "(SELECT COUNT(*) FROM legacy_import_entries)"
                ).fetchone()
                if batches or entries:
                    counts = {"batches": batches, "entries": entries}
                    if discard_legacy_imports is not True:
                        raise StorageError(
                            "LEGACY_IMPORTS_PRESENT",
                            f"Database contains {batches} legacy import batches and "
                            f"{entries} staged entries across all workspaces. "
                            "To permanently discard them, rerun with "
                            "--quiesced --discard-legacy-imports.",
                            details={"legacy_imports": counts},
                        )
                    discarded = counts
                for statement in _DDL_V3:
                    conn.execute(statement)
            if version < _SCHEMA_VERSION:
                conn.execute(
                    "INSERT INTO sys_migrations VALUES (?,?,?,?,?)",
                    ("sdk", 3, "core-0003", _CHECKSUM_V3, int(time.time() * 1000)),
                )
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot migrate the storage profile"
            ) from None
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
        status = self.status()
        if discarded is not None:
            status["discarded_legacy_imports"] = discarded
        return status

    def open(self, workspace=None):
        """Open a process-owned scoped session for an initialized store."""
        workspace = _identity(self._workspace if workspace is None else workspace)
        conn = _connection(self.profile)
        try:
            _verify(conn, self.profile)
            now = int(time.time() * 1000)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT workspace_id,status FROM sys_workspaces WHERE workspace_key=?",
                (workspace,),
            ).fetchone()
            if row is None:
                workspace_id = str(uuid.uuid4())
                conn.execute(
                    "INSERT INTO sys_workspaces VALUES (?,?,?,?,?)",
                    (workspace_id, workspace, "active", now, now),
                )
            elif row[1] != "active":
                raise StorageError("INVALID_SCOPE", "Workspace is unavailable")
            else:
                workspace_id = row[0]
            conn.execute(
                "INSERT OR IGNORE INTO cache_usage VALUES (?,0,0)", (workspace_id,)
            )
            conn.commit()
            return StorageSession(conn, workspace_id, self.profile)
        except sqlite3.Error:
            conn.rollback()
            conn.close()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot open the storage workspace"
            ) from None
        except BaseException:
            conn.rollback()
            conn.close()
            raise


class StorageSession:
    """A scoped, process-owned storage session."""

    def __init__(self, conn, workspace_id, profile):
        self._profile = profile
        self._conn = conn
        self._pid = os.getpid()
        self.cache = CacheRepository(self)
        self._workspace_id = workspace_id

    def _check(self):
        if self._conn is None or self._pid != os.getpid():
            raise StorageError(
                "STORE_UNAVAILABLE",
                "Storage session is closed or belongs to another process",
            )

    def close(self):
        if self._conn is not None and self._pid == os.getpid():
            self._conn.close()
        self._conn = None

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *args):
        self.close()


def _encode_cache_value(value):
    """Encode a bounded JSON object without coercing object keys."""
    if not isinstance(value, dict):
        raise StorageError("INVALID_RECORD", "Cache value must be an object")
    remaining = [10000]

    def validate(node, depth):
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 32:
            raise StorageError(
                "INVALID_RECORD", "Cache value exceeds structural limits"
            )
        if isinstance(node, dict):
            if any(not isinstance(k, str) for k in node):
                raise StorageError(
                    "INVALID_RECORD", "Cache object keys must be strings"
                )
            for child in node.values():
                validate(child, depth + 1)
        elif isinstance(node, list):
            for child in node:
                validate(child, depth + 1)

    validate(value, 0)
    try:
        data = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError):
        raise StorageError("INVALID_RECORD", "Cache value is not valid JSON") from None
    if len(data.encode("utf-8")) > _MAX_VALUE:
        raise StorageError("INVALID_RECORD", "Cache value exceeds the limit")
    return data


class CacheRepository:
    """Bounded, workspace-scoped disposable cache entries."""

    def __init__(self, session):
        self._session = session

    @staticmethod
    def _key(key):
        if (
            not isinstance(key, str)
            or not 1 <= len(key) <= 512
            or any(ord(c) < 32 for c in key)
        ):
            raise StorageError("INVALID_RECORD", "Invalid cache key")
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def lookup(self, namespace, key, now_ms=None):
        """Return a cache state with creation and expiry times in UTC."""
        self._session._check()
        namespace, digest = _identity(namespace), self._key(key)
        now = int(time.time() * 1000) if now_ms is None else now_ms
        if type(now) is not int or now < 0:
            raise StorageError("INVALID_RECORD", "Invalid cache lookup time")
        try:
            row = self._session._conn.execute(
                "SELECT value_json,created_ms,expires_ms FROM cache_entries WHERE workspace_id=? AND namespace=? AND key_digest=?",
                (self._session._workspace_id, namespace, digest),
            ).fetchone()
        except sqlite3.Error:
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot read the cache entry"
            ) from None
        if row is None:
            return {"status": "missing"}
        try:
            created = (
                datetime.fromtimestamp(row[1] / 1000, tz=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )
            expiry = (
                datetime.fromtimestamp(row[2] / 1000, tz=timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )
            if row[2] <= now:
                return {
                    "status": "expired",
                    "created_at": created,
                    "expires_at": expiry,
                }
            value = json.loads(row[0])
            if not isinstance(value, dict):
                raise ValueError("Invalid cached object")
            return {
                "status": "fresh",
                "created_at": created,
                "expires_at": expiry,
                "value": value,
            }
        except (ValueError, TypeError, OSError, OverflowError):
            raise StorageError(
                "STORE_INCOMPATIBLE", "Stored cache entry is invalid"
            ) from None

    def get(self, namespace, key, now_ms=None):
        """Return a fresh cached object or None."""
        result = self.lookup(namespace, key, now_ms=now_ms)
        return result.get("value") if result["status"] == "fresh" else None

    def put(self, namespace, key, value, ttl_seconds, now_ms=None):
        self._session._check()
        namespace, digest = _identity(namespace), self._key(key)
        if (
            not isinstance(value, dict)
            or type(ttl_seconds) is not int
            or not 1 <= ttl_seconds <= 315360000
        ):
            raise StorageError("INVALID_RECORD", "Cache value or lifetime is invalid")
        data = _encode_cache_value(value)
        now = int(time.time() * 1000) if now_ms is None else now_ms
        conn = self._session._conn
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=?",
                (self._session._workspace_id, namespace, digest),
            )
            self._write_bounded(namespace, digest, data, now, ttl_seconds)
            conn.commit()
        except StorageError:
            conn.rollback()
            raise
        except sqlite3.Error:
            conn.rollback()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot write the cache entry"
            ) from None

    def _write_bounded(self, namespace, digest, data, now, ttl_seconds):
        """Write under caller's transaction, evicting only disposable cache."""
        conn, workspace = self._session._conn, self._session._workspace_id
        profile = self._session._profile
        size = len(data.encode("utf-8"))
        if size > profile.max_cache_bytes:
            raise StorageError(
                "QUOTA_EXCEEDED", "Cache entry exceeds the configured quota"
            )
        conn.execute(
            "DELETE FROM cache_entries WHERE workspace_id=? AND (namespace,key_digest) IN (SELECT namespace,key_digest FROM cache_entries WHERE workspace_id=? AND expires_ms<=? ORDER BY expires_ms LIMIT 1000)",
            (workspace, workspace, now),
        )
        previous = conn.execute(
            "SELECT size_bytes FROM cache_entries WHERE workspace_id=? AND namespace=? AND key_digest=?",
            (workspace, namespace, digest),
        ).fetchone()
        previous_size = previous[0] if previous else 0
        for _ in range(1001):
            count, used = conn.execute(
                "SELECT entry_count,value_bytes FROM cache_usage WHERE workspace_id=?",
                (workspace,),
            ).fetchone()
            if (
                count + (0 if previous else 1) <= profile.max_cache_entries
                and used - previous_size + size <= profile.max_cache_bytes
            ):
                break
            victim = conn.execute(
                "SELECT namespace,key_digest FROM cache_entries WHERE workspace_id=? AND NOT(namespace=? AND key_digest=?) ORDER BY created_ms,namespace,key_digest LIMIT 1",
                (workspace, namespace, digest),
            ).fetchone()
            if victim is None:
                raise StorageError("QUOTA_EXCEEDED", "Cache quota is exhausted")
            if _ == 1000:
                raise StorageError(
                    "QUOTA_EXCEEDED", "Cache quota requires bounded cleanup"
                )
            conn.execute(
                "DELETE FROM cache_entries WHERE workspace_id=? AND namespace=? AND key_digest=?",
                (workspace, *victim),
            )
        conn.execute(
            "INSERT INTO cache_entries VALUES (?,?,?,?,?,?,?) ON CONFLICT(workspace_id,namespace,key_digest) DO UPDATE SET value_json=excluded.value_json,size_bytes=excluded.size_bytes,created_ms=excluded.created_ms,expires_ms=excluded.expires_ms",
            (workspace, namespace, digest, data, size, now, now + ttl_seconds * 1000),
        )

    def invalidate(self, namespace, key):
        """Invalidate a cache key and revoke any in-flight lease atomically."""
        self._session._check()
        namespace, digest = _identity(namespace), self._key(key)
        conn, workspace = self._session._conn, self._session._workspace_id
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "DELETE FROM cache_entries WHERE workspace_id=? AND namespace=? AND key_digest=?",
                (workspace, namespace, digest),
            )
            conn.execute(
                "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=?",
                (workspace, namespace, digest),
            )
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot invalidate the cache entry"
            ) from None

    def clear_namespace(self, namespace):
        """Clear only this workspace's namespace and revoke in-flight leases."""
        self._session._check()
        namespace = _identity(namespace)
        conn, workspace = self._session._conn, self._session._workspace_id
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "DELETE FROM cache_entries WHERE workspace_id=? AND namespace=?",
                (workspace, namespace),
            )
            conn.execute(
                "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=?",
                (workspace, namespace),
            )
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise StorageError(
                "STORE_UNAVAILABLE", "Cannot clear the cache namespace"
            ) from None

    @contextlib.contextmanager
    def lease(self, namespace, key, wait_seconds=100, lease_seconds=90):
        """Acquire a process-scoped fenced lease without holding a transaction."""
        self._session._check()
        namespace, digest = _identity(namespace), self._key(key)
        if (
            type(wait_seconds) not in (int, float)
            or not 0 < wait_seconds <= 600
            or type(lease_seconds) not in (int, float)
            or not 0 < lease_seconds <= 300
        ):
            raise StorageError("INVALID_RECORD", "Invalid cache lease policy")
        conn, workspace = self._session._conn, self._session._workspace_id
        deadline, token = time.monotonic() + wait_seconds, str(uuid.uuid4())
        acquired = False
        pause = 0.02
        try:
            while not acquired:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise StorageError(
                        "STORE_BUSY", "Timed out waiting for a cache lease"
                    )
                now = int(time.time() * 1000)
                try:
                    conn.execute(
                        "PRAGMA busy_timeout="
                        + str(max(1, min(5000, int(remaining * 1000))))
                    )
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT lease_until_ms FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=?",
                        (workspace, namespace, digest),
                    ).fetchone()
                    if row is None or row[0] <= now:
                        conn.execute(
                            "INSERT OR REPLACE INTO cache_leases VALUES (?,?,?,?,?)",
                            (
                                workspace,
                                namespace,
                                digest,
                                token,
                                now + int(lease_seconds * 1000),
                            ),
                        )
                        acquired = True
                    conn.commit()
                except sqlite3.Error:
                    conn.rollback()
                    raise StorageError(
                        "STORE_BUSY", "Cannot acquire a cache lease"
                    ) from None
                if not acquired:
                    time.sleep(
                        min(
                            pause * random.uniform(0.8, 1.2),
                            max(0, deadline - time.monotonic()),
                        )
                    )
                    pause = min(0.25, pause * 1.5)
            yield
        finally:
            if acquired:
                try:
                    conn.execute(
                        "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=? AND owner_token=?",
                        (workspace, namespace, digest, token),
                    )
                    conn.commit()
                except sqlite3.Error:
                    conn.rollback()
            if self._session._conn is not None and self._session._pid == os.getpid():
                conn.execute(
                    "PRAGMA busy_timeout=" + str(self._session._profile.busy_timeout_ms)
                )

    def get_or_fetch(
        self,
        namespace,
        key,
        fetch,
        ttl_seconds,
        wait_seconds=45,
        lease_seconds=30,
        is_valid=None,
        ttl_for_value=None,
        return_source=False,
    ):
        """Coalesce safe fetches across processes using an expiring fenced lease."""
        try:
            return self._get_or_fetch(
                namespace,
                key,
                fetch,
                ttl_seconds,
                wait_seconds,
                lease_seconds,
                is_valid,
                ttl_for_value,
                return_source,
            )
        finally:
            if self._session._conn is not None and self._session._pid == os.getpid():
                self._session._conn.execute(
                    "PRAGMA busy_timeout=" + str(self._session._profile.busy_timeout_ms)
                )

    def _get_or_fetch(
        self,
        namespace,
        key,
        fetch,
        ttl_seconds,
        wait_seconds=45,
        lease_seconds=30,
        is_valid=None,
        ttl_for_value=None,
        return_source=False,
    ):
        self._session._check()
        namespace, digest = _identity(namespace), self._key(key)
        if (
            not callable(fetch)
            or (is_valid is not None and not callable(is_valid))
            or (ttl_for_value is not None and not callable(ttl_for_value))
            or type(return_source) is not bool
            or type(ttl_seconds) is not int
            or not 1 <= ttl_seconds <= 315360000
            or type(wait_seconds) not in (int, float)
            or not 0 < wait_seconds <= 600
            or type(lease_seconds) not in (int, float)
            or not 0 < lease_seconds <= 300
        ):
            raise StorageError("INVALID_RECORD", "Invalid cache fetch policy")
        conn, workspace = self._session._conn, self._session._workspace_id
        deadline = time.monotonic() + wait_seconds
        pause = 0.02
        while True:
            value = self.get(namespace, key)
            if value is not None and (is_valid is None or is_valid(value)):
                return (value, "cache") if return_source else value
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise StorageError("STORE_BUSY", "Timed out waiting for a cache result")
            token = str(uuid.uuid4())
            now = int(time.time() * 1000)
            try:
                conn.execute(
                    "PRAGMA busy_timeout="
                    + str(max(1, min(5000, int(remaining * 1000))))
                )
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT value_json,expires_ms FROM cache_entries WHERE workspace_id=? AND namespace=? AND key_digest=?",
                    (workspace, namespace, digest),
                ).fetchone()
                if row and row[1] > now:
                    cached = json.loads(row[0])
                    if is_valid is None or is_valid(cached):
                        conn.commit()
                        return (cached, "cache") if return_source else cached
                lease = conn.execute(
                    "SELECT lease_until_ms FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=?",
                    (workspace, namespace, digest),
                ).fetchone()
                won = lease is None or lease[0] <= now
                if won:
                    conn.execute(
                        "INSERT OR REPLACE INTO cache_leases VALUES (?,?,?,?,?)",
                        (
                            workspace,
                            namespace,
                            digest,
                            token,
                            now + int(lease_seconds * 1000),
                        ),
                    )
                conn.commit()
            except (sqlite3.Error, ValueError, TypeError):
                conn.rollback()
                raise StorageError(
                    "STORE_BUSY", "Cannot acquire the cache lease"
                ) from None
            except BaseException:
                conn.rollback()
                raise
            if not won:
                time.sleep(
                    min(
                        pause * random.uniform(0.8, 1.2),
                        max(0, deadline - time.monotonic()),
                    )
                )
                pause = min(0.25, pause * 1.5)
                continue
            try:
                value = fetch()
                encoded = _encode_cache_value(value)
                completed = int(time.time() * 1000)
                conn.execute("BEGIN IMMEDIATE")
                lease = conn.execute(
                    "SELECT owner_token,lease_until_ms FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=?",
                    (workspace, namespace, digest),
                ).fetchone()
                if lease is None or lease[0] != token or lease[1] <= completed:
                    conn.rollback()
                    raise StorageError(
                        "LEASE_LOST", "Cache lease was invalidated or expired"
                    )
                lifetime = (
                    ttl_for_value(value) if ttl_for_value is not None else ttl_seconds
                )
                if type(lifetime) is not int or not 1 <= lifetime <= 315360000:
                    raise StorageError(
                        "INVALID_RECORD", "Invalid cache result lifetime"
                    )
                self._write_bounded(namespace, digest, encoded, completed, lifetime)
                conn.execute(
                    "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=? AND owner_token=?",
                    (workspace, namespace, digest, token),
                )
                conn.commit()
                return (value, "service") if return_source else value
            except BaseException as exc:
                conn.rollback()
                try:
                    conn.execute(
                        "DELETE FROM cache_leases WHERE workspace_id=? AND namespace=? AND key_digest=? AND owner_token=?",
                        (workspace, namespace, digest, token),
                    )
                    conn.commit()
                except sqlite3.Error:
                    conn.rollback()
                if isinstance(exc, sqlite3.Error):
                    raise StorageError(
                        "STORE_UNAVAILABLE", "Cannot store the cache result"
                    ) from None
                raise
