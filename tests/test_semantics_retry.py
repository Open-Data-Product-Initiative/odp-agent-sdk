"""Vocabulary requests retry transient failures without hiding final errors."""

import io
import json
import os
import urllib.error

import pytest

from open_data_products.integrations.config import ConnectionProfile
from open_data_products_semantics import _retry, core, sparql


class Response:
    def __init__(self, value):
        self.content = value if isinstance(value, bytes) else json.dumps(value).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.content[:limit]


def profile():
    return ConnectionProfile(
        "s",
        "semantics",
        "https://example.test",
        "",
        token_source="none",
        retry_delay_seconds=2,
    )


def test_broad_retry_succeeds_after_timeout(monkeypatch):
    calls, sleeps = [], []

    class Opener:
        def open(self, request, timeout):
            calls.append(timeout)
            if len(calls) == 1:
                raise TimeoutError("read timed out")
            return Response([{"uri": "urn:x", "label": "wind"}])

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(_retry.time, "sleep", sleeps.append)
    out = core.search_concepts("wind", "https://example.test", profile=profile())
    assert [c["uri"] for c in out["candidates"]] == ["urn:x"]
    assert calls == [30, 30] and sleeps == [2]


def test_broad_retries_malformed_service_response(monkeypatch):
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(1)
            return Response(b"not-json" if len(calls) == 1 else b"[]")

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(_retry.time, "sleep", lambda seconds: None)
    assert (
        core.search_concepts("wind", "https://example.test", profile=profile())[
            "candidates"
        ]
        == []
    )
    assert len(calls) == 2


@pytest.mark.parametrize(
    "code,expected", [(401, 1), (403, 1), (404, 1), (429, 2), (503, 2)]
)
def test_http_errors_retry_only_when_transient(monkeypatch, code, expected):
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(
                request.full_url, code, "error", {}, io.BytesIO(b"error")
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(_retry.time, "sleep", lambda seconds: None)
    with pytest.raises(ValueError, match="Vocabulary service request failed"):
        core.search_concepts("wind", "https://example.test", profile=profile())
    assert len(calls) == expected


def test_sparql_batch_retries_before_success(monkeypatch):
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError("timed out")
            return Response(
                {
                    "results": {
                        "bindings": [
                            {
                                "term": {"value": "wind"},
                                "uri": {"value": "urn:wind"},
                                "graph": {"value": "urn:graph"},
                            }
                        ]
                    }
                }
            )

    monkeypatch.setattr(sparql.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(_retry.time, "sleep", lambda seconds: None)
    result = sparql.search_exact_batch(["wind"], profile())
    assert result["wind"]["candidates"][0]["uri"] == "urn:wind"
    assert len(calls) == 2


def test_invalid_local_term_is_not_retried(monkeypatch):
    sleeps = []
    monkeypatch.setattr(_retry.time, "sleep", sleeps.append)
    with pytest.raises(ValueError, match="Search term"):
        core.search_concepts("", "https://example.test", profile=profile())
    assert sleeps == []


@pytest.mark.skipif(
    os.name == "nt", reason="SQLite storage permissions are not verified on Windows"
)
def test_failed_retry_is_not_cached_as_an_empty_result(tmp_path, monkeypatch):
    from open_data_products_semantics.cache import OfflineCacheMiss
    from open_data_products_semantics.sqlite_cache import SQLiteVocabularyCache
    from open_data_products.persistence import StorageProfile, StoreManager

    manager = StoreManager(
        StorageProfile(
            path=tmp_path / "private" / "cache.sqlite3", journal_mode="delete"
        )
    )
    manager.initialize()

    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(1)
            raise TimeoutError("read timed out")

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(_retry.time, "sleep", lambda seconds: None)
    cache = SQLiteVocabularyCache(manager)
    p = profile()
    with pytest.raises(ValueError, match="Vocabulary service request failed"):
        cache.search(
            "wind",
            p,
            "en",
            "exact",
            "broad",
            lambda: core.search_concepts("wind", p.base_url, profile=p),
        )
    assert len(calls) == 2
    with pytest.raises(OfflineCacheMiss):
        SQLiteVocabularyCache(manager, mode="offline").search(
            "wind", p, "en", "exact", "broad", lambda: None
        )
