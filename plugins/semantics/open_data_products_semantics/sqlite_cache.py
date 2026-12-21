"""Workspace SQLite cache for Semantics vocabulary responses."""

import contextlib
import datetime
import threading
import time

from open_data_products.persistence import StorageError
from .cache import OfflineCacheMiss, search_key


class SQLiteVocabularyCache:
    """Use scoped SDK storage for vocabulary responses."""

    namespace = "semantics.vocabulary.v1"

    def __init__(self, manager, ttl=604800, empty_ttl=3600, mode="normal"):
        if (
            type(ttl) is not int
            or type(empty_ttl) is not int
            or not 1 <= empty_ttl < ttl <= 315360000
        ):
            raise ValueError(
                "Cache TTLs must be positive and empty TTL must be shorter"
            )
        self.ttl, self.empty_ttl, self.mode = ttl, empty_ttl, mode
        self.rest_workers = 1
        self.warnings = []
        self._lease_local = threading.local()
        self.manager = manager
        status = manager.status() if mode != "bypass" else {"initialized": True}
        if not status.get("initialized") or status.get("migration_required"):
            raise StorageError(
                "MIGRATION_REQUIRED",
                "Initialize or migrate storage before selecting SQLite",
            )

    @classmethod
    def from_workspace(cls, workspace, ttl=None, empty_ttl=None, mode="normal"):
        """Read plugin-owned settings from its workspace configuration."""
        from open_data_products.configuration import read_configuration_file
        from open_data_products.plugins import load_unambiguous_yaml

        path = workspace.plugin_data("semantics").path("config.yaml")
        try:
            exists = path.exists()
            raw = read_configuration_file(path)
            data = load_unambiguous_yaml(raw.decode("utf-8")) if exists else None
        except Exception:
            raise ValueError("Invalid Semantics plugin configuration") from None
        if data is None and not exists:
            settings = {}
        elif (
            not isinstance(data, dict)
            or set(data) != {"version", "plugin_id", "settings"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or data["plugin_id"] != "semantics"
            or not isinstance(data["settings"], dict)
            or set(data["settings"]) - {"cache", "search"}
        ):
            raise ValueError("Invalid Semantics plugin configuration")
        else:
            settings = data["settings"]
        cache_settings = settings.get("cache", {})
        search_settings = settings.get("search", {})
        if (
            not isinstance(cache_settings, dict)
            or set(cache_settings) - {"ttl_seconds", "empty_ttl_seconds"}
            or not isinstance(search_settings, dict)
            or set(search_settings) - {"rest_workers"}
        ):
            raise ValueError("Invalid Semantics plugin configuration")
        workers = search_settings.get("rest_workers", 1)
        if type(workers) is not int or not 1 <= workers <= 8:
            raise ValueError("REST search worker count must be between 1 and 8")
        cache = cls(
            workspace.storage,
            cache_settings.get("ttl_seconds", 604800) if ttl is None else ttl,
            (
                cache_settings.get("empty_ttl_seconds", 3600)
                if empty_ttl is None
                else empty_ttl
            ),
            mode,
        )
        cache.rest_workers = workers
        return cache

    def _warning(self):
        message = "Persistent vocabulary cache unavailable or invalid"
        if message not in self.warnings:
            self.warnings.append(message)

    def clear(self):
        with self.manager.open() as session:
            session.cache.clear_namespace(self.namespace)

    @contextlib.contextmanager
    def exact_guard(self, profile):
        """Serialize exact batches sharing an endpoint and credential scope."""
        if self.mode in ("bypass", "offline") or getattr(
            self._lease_local, "held", False
        ):
            yield
            return
        key = search_key("__exact_batch_gate__", profile, "en", "exact", "gate", 50)
        try:
            with self.manager.open() as session:
                with session.cache.lease("semantics.exact.gate.v1", key):
                    self._lease_local.held = True
                    try:
                        yield
                    finally:
                        self._lease_local.held = False
        except StorageError as exc:
            self._warning()
            raise ValueError(
                "Vocabulary cache coordination unavailable: " + exc.code
            ) from None

    def search_many(
        self,
        terms,
        profile,
        language,
        method,
        kind,
        fetch_many,
        fetch_one,
        deadline=None,
    ):
        """Resolve cached terms and coordinate bounded exact batches."""

        class Missing(Exception):
            pass

        def missing():
            raise Missing()

        results, pending = {}, []
        for term in dict.fromkeys(terms):
            if deadline is not None and time.monotonic() >= deadline:
                break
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
            if deadline is not None and time.monotonic() >= deadline:
                break
            original = pending[start : start + 10]
            guard = (
                self.exact_guard(profile)
                if kind == "exact"
                else contextlib.nullcontext()
            )
            try:
                with guard:
                    if deadline is not None and time.monotonic() >= deadline:
                        break
                    batch = []
                    for term in original:
                        try:
                            results[term] = self.search(
                                term, profile, language, method, kind, missing
                            )
                        except Missing:
                            batch.append(term)
                    if not batch:
                        continue
                    try:
                        fetched = fetch_many(batch)
                        if not isinstance(fetched, dict) or set(fetched) != set(batch):
                            raise ValueError("Invalid batch response")
                        fetched = {
                            term: value
                            for term, value in fetched.items()
                            if isinstance(value, dict)
                            and isinstance(value.get("candidates"), list)
                        }
                    except (ValueError, OSError):
                        fetched = {}
                    for term in batch:
                        if (
                            deadline is not None
                            and time.monotonic() >= deadline
                            and term not in fetched
                        ):
                            break
                        try:
                            results[term] = self.search(
                                term,
                                profile,
                                language,
                                method,
                                kind,
                                lambda term=term: (
                                    fetched[term]
                                    if term in fetched
                                    else fetch_one(term)
                                ),
                            )
                        except OfflineCacheMiss as exc:
                            results[term] = OfflineCacheMiss(exc.cache_info["status"])
                        except (ValueError, OSError):
                            results[term] = ValueError("Vocabulary search failed")
            except (ValueError, OSError):
                for term in original:
                    results.setdefault(term, ValueError("Vocabulary search failed"))
        return results

    def search(self, term, profile, language, method, kind, fetch, limit=50):
        if kind == "exact" and self.mode not in ("bypass", "offline"):
            with self.exact_guard(profile):
                return self._search(term, profile, language, method, kind, fetch, limit)
        return self._search(term, profile, language, method, kind, fetch, limit)

    def _search(self, term, profile, language, method, kind, fetch, limit):
        key = search_key(
            term, profile, language, method, kind, limit, bypass=self.mode == "bypass"
        )
        started = time.time()

        def valid(entry):
            if not isinstance(entry, dict):
                return False
            response, stored_at = entry.get("response"), entry.get("stored_at")
            if (
                not isinstance(response, dict)
                or not isinstance(response.get("candidates"), list)
                or type(stored_at) not in (int, float)
            ):
                return False
            ttl = self.ttl if response["candidates"] else self.empty_ttl
            return max(0, time.time() - stored_at) < ttl and (
                self.mode != "refresh" or stored_at >= started
            )

        def as_cached(entry):
            response = dict(entry["response"])
            response["cache"] = {
                "source": "cache",
                "status": "hit",
                "retrieved_at": response.get("retrieved_at"),
                "age_seconds": int(max(0, time.time() - entry["stored_at"])),
            }
            return response

        def produce():
            response = dict(fetch())
            if not isinstance(response.get("candidates"), list):
                raise ValueError("Invalid vocabulary response")
            response.setdefault(
                "retrieved_at", datetime.datetime.now(datetime.timezone.utc).isoformat()
            )
            return {"stored_at": time.time(), "response": response}

        if self.mode == "bypass":
            entry = produce()
            response = entry["response"]
            response["cache"] = {
                "source": "service",
                "status": "bypassed",
                "retrieved_at": response["retrieved_at"],
            }
            return response
        if self.mode == "offline":
            try:
                with self.manager.open() as session:
                    item = session.cache.lookup(self.namespace, key)
                if item["status"] == "fresh" and valid(item["value"]):
                    return as_cached(item["value"])
                raise OfflineCacheMiss(
                    "expired" if item["status"] in ("expired", "fresh") else "miss"
                )
            except StorageError:
                self._warning()
                raise OfflineCacheMiss("unavailable") from None
        produced = []

        def fetch_once():
            entry = produce()
            produced.append(entry)
            return entry

        try:
            with self.manager.open() as session:
                entry, source = session.cache.get_or_fetch(
                    self.namespace,
                    key,
                    fetch_once,
                    self.ttl,
                    wait_seconds=100,
                    lease_seconds=90,
                    is_valid=valid,
                    ttl_for_value=lambda value: (
                        self.ttl if value["response"]["candidates"] else self.empty_ttl
                    ),
                    return_source=True,
                )
        except StorageError as exc:
            self._warning()
            if produced:
                response = produced[0]["response"]
                response["cache"] = {
                    "source": "service",
                    "status": "unavailable",
                    "retrieved_at": response["retrieved_at"],
                }
                return response
            raise ValueError(
                "Vocabulary cache coordination unavailable: " + exc.code
            ) from None
        if source == "cache":
            return as_cached(entry)
        response = entry["response"]
        response["cache"] = {
            "source": "service",
            "status": "stored",
            "retrieved_at": response["retrieved_at"],
        }
        return response
