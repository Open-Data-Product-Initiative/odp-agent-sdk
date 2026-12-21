"""Semantics SQLite cutover, isolation, expiration and shared quota."""

import json
import os

import pytest

from open_data_products.persistence import StorageError, StorageProfile, StoreManager
from open_data_products.persistence.legacy import purge_legacy_import
from open_data_products_semantics.cache import OfflineCacheMiss
from open_data_products_semantics.sqlite_cache import SQLiteVocabularyCache
from open_data_products.integrations.config import ConnectionProfile


def profile(url="https://example.test", **kw):
    return ConnectionProfile(
        "semantics",
        "semantics",
        url,
        "TOKEN",
        token_source=kw.pop("token_source", "none"),
        **kw,
    )


def lookup(
    cache,
    term="temperature",
    p=None,
    language="en",
    method="exact",
    kind="broad",
    fetch=None,
):
    return cache.search(
        term,
        p or profile(),
        language,
        method,
        kind,
        fetch or (lambda: {"candidates": [{"uri": "urn:test"}]}),
    )


def stage(manager, response):
    fingerprint = "a" * 64
    with manager.open() as s:
        s._conn.execute(
            "INSERT INTO sys_imports VALUES (?,?, 'quarantined',1,0)",
            (s._workspace_id, fingerprint),
        )
        s._conn.execute(
            "INSERT INTO legacy_import_entries VALUES (?,?,?,?,?)",
            (
                s._workspace_id,
                fingerprint,
                "b" * 64,
                1000000,
                json.dumps(response, separators=(",", ":")),
            ),
        )
        s._conn.commit()
    return fingerprint


pytestmark = pytest.mark.skipif(
    os.name != "posix", reason="Storage ACLs are not verified on Windows"
)


def manager(tmp_path, **settings):
    m = StoreManager(
        StorageProfile(
            path=tmp_path / "private" / "cache.sqlite3",
            journal_mode="delete",
            **settings,
        )
    )
    m.initialize()
    return m


def test_default_new_cache_persists_without_touching_legacy(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(
        "open_data_products_semantics.sqlite_cache.time.time", lambda: clock[0]
    )
    legacy = tmp_path / "search-cache.json"
    legacy.write_text("existing legacy data")
    previous = legacy.read_bytes()
    m = manager(tmp_path)
    calls = []

    def fetch():
        calls.append(1)
        return {"candidates": [{"uri": "urn:new"}]}

    assert (
        lookup(SQLiteVocabularyCache(m, ttl=20, empty_ttl=5), fetch=fetch)["cache"][
            "source"
        ]
        == "service"
    )
    assert (
        lookup(SQLiteVocabularyCache(m, ttl=20, empty_ttl=5), fetch=fetch)["cache"][
            "source"
        ]
        == "cache"
    )
    assert len(calls) == 1
    assert legacy.read_bytes() == previous
    lookup(
        SQLiteVocabularyCache(m, ttl=20, empty_ttl=5),
        term="empty",
        fetch=lambda: {"candidates": []},
    )
    clock[0] += 6
    with pytest.raises(OfflineCacheMiss, match="expired"):
        lookup(
            SQLiteVocabularyCache(m, ttl=20, empty_ttl=5, mode="offline"), term="empty"
        )
    assert (
        lookup(SQLiteVocabularyCache(m, ttl=20, empty_ttl=5), fetch=fetch)["cache"][
            "source"
        ]
        == "cache"
    )
    clock[0] += 15
    assert (
        lookup(SQLiteVocabularyCache(m, ttl=20, empty_ttl=5), fetch=fetch)["cache"][
            "source"
        ]
        == "service"
    )
    assert len(calls) == 2


def test_scopes_modes_and_clear(tmp_path, monkeypatch):
    m = manager(tmp_path)
    cache = SQLiteVocabularyCache(m)
    monkeypatch.setenv("TOKEN", "secret-one")
    private = profile(token_source="env")
    assert lookup(cache, p=private)["cache"]["source"] == "service"
    assert lookup(cache, p=private)["cache"]["source"] == "cache"
    assert lookup(cache)["cache"]["source"] == "service"
    monkeypatch.setenv("TOKEN", "secret-two")
    with pytest.raises(OfflineCacheMiss, match="miss"):
        lookup(SQLiteVocabularyCache(m, mode="offline"), p=private)
    assert lookup(cache, p=private)["cache"]["source"] == "service"
    assert (
        lookup(SQLiteVocabularyCache(m, mode="bypass"))["cache"]["status"] == "bypassed"
    )
    assert (
        lookup(SQLiteVocabularyCache(m, mode="refresh"))["cache"]["status"] == "stored"
    )
    other = StoreManager(m.profile, workspace="other")
    assert lookup(SQLiteVocabularyCache(other))["cache"]["source"] == "service"
    cache.clear()
    assert lookup(SQLiteVocabularyCache(other))["cache"]["source"] == "cache"
    with pytest.raises(OfflineCacheMiss, match="miss"):
        lookup(SQLiteVocabularyCache(m, mode="offline"))
    assert b"secret-one" not in m.profile.path.read_bytes()
    assert b"secret-two" not in m.profile.path.read_bytes()


def test_quarantine_counts_toward_active_quota_and_can_be_purged(tmp_path):
    m = manager(tmp_path, max_cache_entries=2)
    fingerprint = stage(m, {"candidates": []})
    with m.open() as session:
        session.cache.put("other", "one", {"a": 1}, 60)
        session.cache.put("other", "two", {"a": 2}, 60)
        assert session.cache.get("other", "one") is None
        assert session.cache.get("other", "two") == {"a": 2}
    with pytest.raises(StorageError):
        purge_legacy_import(m, fingerprint)
    assert purge_legacy_import(m, fingerprint, confirmed=True) == {"purged": 1}
    with m.open() as session:
        session.cache.put("other", "three", {"a": 3}, 60)
        assert session.cache.get("other", "two") == {"a": 2}
        assert session.cache.get("other", "three") == {"a": 3}


def test_byte_quota_includes_quarantine(tmp_path):
    m = manager(tmp_path, max_cache_bytes=100)
    stage(m, {"candidates": [], "extra": "x" * 40})
    with m.open() as session:
        with pytest.raises(StorageError) as exc:
            session.cache.put("other", "one", {"data": "x" * 50}, 60)
        assert exc.value.code == "QUOTA_EXCEEDED"


def test_workspace_backend_defaults_to_sqlite_and_bypass_is_stateless(tmp_path):
    from argparse import Namespace
    from open_data_products_semantics.cli import _vocabulary_cache

    path = tmp_path / "private" / "missing.sqlite3"
    (tmp_path / "connections.yaml").write_text(
        "version: 1\nstorage:\n  path: " + str(path) + "\n  journal_mode: delete\n"
    )
    args = Namespace(cache_workspace=str(tmp_path))
    with pytest.raises(StorageError) as exc:
        _vocabulary_cache(args)
    assert exc.value.code == "MIGRATION_REQUIRED"
    assert lookup(_vocabulary_cache(args, "bypass"))["cache"]["status"] == "bypassed"
    assert not path.exists()


def test_mcp_batch_only_queries_missing_terms(tmp_path, monkeypatch):
    from dataclasses import replace
    from open_data_products_semantics import mcp

    m = manager(tmp_path)
    cache = SQLiteVocabularyCache(m)
    p = replace(profile(), sparql_url="https://example.test/sparql")
    calls = []

    def batch(terms, profile, language="en"):
        calls.append(terms[:])
        return {
            "results": [
                {
                    "term": t,
                    "result": {"candidates": [{"uri": "urn:" + t}], "truncated": False},
                }
                for t in terms
            ]
        }

    monkeypatch.setattr(mcp, "search_exact_batch", batch)

    def call(terms):
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "searchExactBatch", "arguments": {"terms": terms}},
        }
        result = mcp.handle(request, p, cache)["result"]
        assert not result.get("isError")
        return json.loads(result["content"][0]["text"])

    assert len(call(["wind", "rain"])["results"]) == 2
    assert len(call(["wind", "sun", "wind"])["results"]) == 3
    assert calls == [["wind", "rain"], ["sun"]]


def test_workspace_ttl_configuration_and_cli_override(tmp_path):
    from open_data_products.plugins import open_workspace

    path = tmp_path / "private" / "db.sqlite3"
    (tmp_path / "connections.yaml").write_text(
        "version: 1\nstorage:\n  path: " + str(path) + "\n  journal_mode: delete\n"
    )
    plugin = tmp_path / ".open-data-products" / "plugins" / "semantics"
    plugin.mkdir(parents=True)
    (plugin / "config.yaml").write_text(
        "version: 1\nplugin_id: semantics\nsettings:\n  cache:\n    ttl_seconds: 100\n    empty_ttl_seconds: 10\n"
    )
    workspace = open_workspace(tmp_path)
    workspace.storage.initialize()
    cache = SQLiteVocabularyCache.from_workspace(workspace)
    assert (cache.ttl, cache.empty_ttl) == (100, 10)
    override = SQLiteVocabularyCache.from_workspace(workspace, ttl=60, empty_ttl=5)
    assert (override.ttl, override.empty_ttl) == (60, 5)
