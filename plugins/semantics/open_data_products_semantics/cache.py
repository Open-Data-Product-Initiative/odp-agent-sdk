"""Persistent, best-effort cache for vocabulary searches."""

import base64
import contextlib
import datetime
import hashlib
import hmac
import json
import math
import os
import tempfile
import time
import stat
from pathlib import Path


def _windows_private_cache():
    return os.name == "nt"


def _windows_protect(data, entropy, decrypt=False):
    """Protect bytes for the current Windows user with DPAPI."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    def blob(value):
        buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
        return Blob(len(value), buffer), buffer

    source, source_buffer = blob(data)
    extra, extra_buffer = blob(entropy)
    output = Blob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    function.restype = wintypes.BOOL
    if not function(
        ctypes.byref(source),
        None,
        ctypes.byref(extra),
        None,
        None,
        1,
        ctypes.byref(output),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel32.LocalFree(output.data)


def _valid_entry(entry):
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("stored_at"), (int, float))
        and math.isfinite(entry["stored_at"])
        and isinstance(entry.get("response"), dict)
        and isinstance(entry["response"].get("candidates"), list)
    )


class OfflineCacheMiss(ValueError):
    """A required search is unavailable without network access."""

    def __init__(self, status):
        super().__init__("Offline vocabulary search: " + status)
        self.cache_info = {"source": "offline", "status": status}


def authenticated(profile):
    """Conservatively identify connections that may send credentials."""
    if profile.token_source == "none":
        return False
    if profile.token_source == "env" and not profile.token_required:
        return bool(os.environ.get(profile.token_env))
    return True


class CredentialSnapshot:
    """Resolve a credential once so the cache key and request use the same value."""

    def __init__(self, profile):
        self.profile = profile
        self._token = None
        self.token_source = profile.token_source
        self.token_required = profile.token_required
        if profile.token_source == "env" and not profile.token_required:
            if os.environ.get(profile.token_env):
                self.token_required = True
            else:
                self.token_source = "none"

    def __getattr__(self, name):
        return getattr(self.profile, name)

    def token(self):
        if self._token is None:
            self._token = self.profile.token()
        return self._token


def default_directory():
    return Path(
        os.environ.get("ODP_SEMANTICS_CACHE_DIR")
        or (
            Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
            / "open-data-products"
            / "semantics"
        )
    )


class VocabularyCache:
    """Cache successful vocabulary responses, never credentials or payload values."""

    def __init__(self, directory=None, ttl=604800, empty_ttl=3600, mode="normal"):
        if ttl <= 0 or empty_ttl <= 0 or empty_ttl >= ttl:
            raise ValueError(
                "Cache TTLs must be positive and empty TTL must be shorter"
            )
        self.directory = Path(directory) if directory else default_directory()
        self.path = self.directory / "search-cache.json"
        self.ttl = ttl
        self.empty_ttl = empty_ttl
        self.mode = mode
        self.warnings = []

    def _warning(self):
        message = "Persistent vocabulary cache unavailable or invalid"
        if message not in self.warnings:
            self.warnings.append(message)

    @contextlib.contextmanager
    def _lock(self, private=False):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if private and not _windows_private_cache():
            self._require_private(self.directory, directory=True)
            if self.path.exists():
                self._require_private(self.path)
        fd = os.open(
            str(self.directory / "search-cache.lock"), os.O_RDWR | os.O_CREAT, 0o600
        )
        try:
            if os.name == "nt":
                import msvcrt

                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    @staticmethod
    def _require_private(path, directory=False):
        if os.name != "posix":
            raise OSError("Cannot verify private cache permissions")
        info = path.lstat()
        if (
            info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or not (
                stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
            )
        ):
            raise OSError("Cache is not private to the current user")

    def _read(self):
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return {"version": 1, "entries": {}}
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or not isinstance(data.get("entries"), dict)
        ):
            raise ValueError("Invalid cache format")
        for entry in data["entries"].values():
            if not _valid_entry(entry) and not (
                isinstance(entry, dict)
                and set(entry) == {"protected"}
                and isinstance(entry["protected"], str)
            ):
                raise ValueError("Invalid cache entry")
        return data

    def _write(self, data):
        name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=str(self.directory), delete=False
            ) as handle:
                name = handle.name
                json.dump(
                    data,
                    handle,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    allow_nan=False,
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)

    def clear(self):
        with self._lock():
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass

    def search_many(
        self, terms, profile, language, method, kind, fetch_many, fetch_one
    ):
        """Resolve cached terms and batch only misses, retrying failed batches."""

        class Missing(Exception):
            pass

        def missing():
            raise Missing()

        results, pending = {}, []
        for term in dict.fromkeys(terms):
            try:
                results[term] = self.search(
                    term, profile, language, method, kind, missing
                )
            except Missing:
                pending.append(term)
            except OfflineCacheMiss as exc:
                results[term] = OfflineCacheMiss(exc.cache_info["status"])
            except (ValueError, OSError):
                results[term] = ValueError("Vocabulary search failed")
        for start in range(0, len(pending), 10):
            batch = pending[start : start + 10]
            try:
                fetched = fetch_many(batch)
                if not isinstance(fetched, dict) or set(fetched) != set(batch):
                    raise ValueError("Invalid batch response")
                fetched = {
                    term: result
                    for term, result in fetched.items()
                    if isinstance(result, dict)
                    and isinstance(result.get("candidates"), list)
                }
            except (ValueError, OSError):
                fetched = {}
            for term in batch:
                try:
                    results[term] = self.search(
                        term,
                        profile,
                        language,
                        method,
                        kind,
                        lambda term=term: (
                            fetched[term] if term in fetched else fetch_one(term)
                        ),
                    )
                except OfflineCacheMiss as exc:
                    results[term] = OfflineCacheMiss(exc.cache_info["status"])
                except (ValueError, OSError):
                    results[term] = ValueError("Vocabulary search failed")
        return results

    def search(self, term, profile, language, method, kind, fetch, limit=50):
        private = authenticated(profile)
        key_data = [
            1,
            kind,
            profile.base_url,
            term,
            language,
            method,
            limit,
            profile.verify_tls,
            profile.allow_insecure_http,
            profile.ca_bundle,
        ]
        key_bytes = json.dumps(
            key_data, ensure_ascii=False, separators=(",", ":")
        ).encode()
        key = None
        if self.mode != "bypass":
            key = (
                hmac.new(
                    profile.token().encode(), key_bytes, hashlib.sha256
                ).hexdigest()
                if private
                else hashlib.sha256(key_bytes).hexdigest()
            )
        status = "bypassed" if self.mode == "bypass" else "miss"
        if self.mode not in ("bypass", "refresh"):
            try:
                with self._lock(private=private):
                    entry = self._read()["entries"].get(key)
                if entry and private and _windows_private_cache():
                    if set(entry) != {"protected"}:
                        raise ValueError("Unprotected authenticated cache entry")
                    encrypted = base64.b64decode(entry["protected"], validate=True)
                    entry = json.loads(
                        _windows_protect(encrypted, key.encode(), decrypt=True)
                    )
                    if not _valid_entry(entry):
                        raise ValueError("Invalid protected cache entry")
                elif entry and not _valid_entry(entry):
                    raise ValueError("Protected cache entry unavailable")
                if entry:
                    age = max(0, time.time() - entry["stored_at"])
                    ttl = (
                        self.ttl if entry["response"]["candidates"] else self.empty_ttl
                    )
                    if age < ttl:
                        response = dict(entry["response"])
                        response["cache"] = {
                            "source": "cache",
                            "status": "hit",
                            "retrieved_at": response.get("retrieved_at"),
                            "age_seconds": int(age),
                        }
                        return response
                    status = "expired"
            except (OSError, ValueError, TypeError, RecursionError, OverflowError):
                status = "unavailable"
                self._warning()
        if self.mode == "offline":
            raise OfflineCacheMiss(status)
        response = dict(fetch())
        if not isinstance(response.get("candidates"), list):
            raise ValueError("Invalid vocabulary response")
        response.setdefault(
            "retrieved_at", datetime.datetime.now(datetime.timezone.utc).isoformat()
        )
        if self.mode != "bypass" and status != "unavailable":
            try:
                with self._lock(private=private):
                    data = self._read()
                    entry = {"stored_at": time.time(), "response": response}
                    if private and _windows_private_cache():
                        plaintext = json.dumps(
                            entry, ensure_ascii=False, allow_nan=False
                        ).encode("utf-8")
                        encrypted = _windows_protect(plaintext, key.encode())
                        entry = {
                            "protected": base64.b64encode(encrypted).decode("ascii")
                        }
                    data["entries"][key] = entry
                    self._write(data)
                status = "stored"
            except (OSError, ValueError, TypeError, RecursionError, OverflowError):
                status = "unavailable"
                self._warning()
        response["cache"] = {
            "source": "service",
            "status": status,
            "retrieved_at": response["retrieved_at"],
        }
        return response
