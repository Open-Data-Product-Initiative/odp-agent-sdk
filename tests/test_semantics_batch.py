"""Batched vocabulary lookups and concurrent search reuse."""

import concurrent.futures
import json
import os
import pytest
import threading
import time
from urllib.parse import parse_qs, urlsplit

from open_data_products.integrations.config import ConnectionProfile
from open_data_products_semantics import core, sparql
from open_data_products_semantics.sqlite_cache import SQLiteVocabularyCache
from open_data_products.persistence import StorageProfile, StoreManager


def VocabularyCache(directory, mode="normal"):
    manager = StoreManager(
        StorageProfile(
            path=directory / "private" / "cache.sqlite3", journal_mode="delete"
        )
    )
    if mode != "bypass":
        manager.initialize()
    return SQLiteVocabularyCache(manager, mode=mode)


def profile():
    return ConnectionProfile(
        "vocab", "semantics", "https://example.test/sparql", "", token_source="none"
    )


def response(rows):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return json.dumps({"results": {"bindings": rows}}).encode()

    return Response()


def test_batch_preserves_term_graph_and_independent_limit(monkeypatch):
    queries = []
    rows = [
        {
            "term": {"value": "a"},
            "uri": {"value": "urn:" + str(i)},
            "graph": {"value": "urn:graph"},
        }
        for i in range(51)
    ]
    rows += [
        {
            "term": {"value": "b"},
            "uri": {"value": "urn:b"},
            "graph": {"value": "urn:other"},
        }
    ]

    class Opener:
        def open(self, request, timeout):
            queries.append(parse_qs(urlsplit(request.full_url).query)["query"][0])
            return response(rows)

    monkeypatch.setattr(sparql.urllib.request, "build_opener", lambda *args: Opener())
    result = sparql.search_exact_batch(["a", "b", "empty"], profile())
    assert len(queries) == 1
    assert queries[0].count("LIMIT 51") == 3
    assert result["a"]["truncated"] and len(result["a"]["candidates"]) == 50
    assert (
        not result["b"]["truncated"] and result["b"]["candidates"][0]["uri"] == "urn:b"
    )
    assert result["empty"]["candidates"] == []
    assert result["b"]["candidates"][0]["evidence"][0]["graph"] == "urn:other"


@pytest.mark.skipif(
    os.name == "nt", reason="SQLite storage permissions are not verified on Windows"
)
def test_batch_cache_only_fetches_misses_and_falls_back_on_error(tmp_path):
    cache = VocabularyCache(tmp_path)
    p = profile()
    calls = []

    def value(term):
        return {"candidates": [{"uri": "urn:" + term}], "truncated": False}

    cache.search("cached", p, "en", "exact", "exact", lambda: value("cached"))

    def batch(terms):
        calls.append(("batch", list(terms)))
        raise ValueError("service unavailable")

    def single(term):
        calls.append(("single", term))
        if term == "failed":
            raise ValueError("service unavailable")
        return value(term)

    got = cache.search_many(
        ["cached", "new", "failed"], p, "en", "exact", "exact", batch, single
    )
    assert calls == [
        ("batch", ["new", "failed"]),
        ("single", "new"),
        ("single", "failed"),
    ]
    assert got["cached"]["cache"]["source"] == "cache"
    assert got["new"]["candidates"][0]["uri"] == "urn:new"
    assert isinstance(got["failed"], ValueError)
    offline = VocabularyCache(tmp_path, mode="offline")
    result = offline.search_many(
        ["new", "failed"], p, "en", "exact", "exact", batch, single
    )
    assert result["new"]["cache"]["source"] == "cache"
    assert isinstance(result["failed"], ValueError)
    assert len(calls) == 3


def test_concurrent_identical_searches_share_success_and_failure():
    for fail in (False, True):
        calls = []
        entered = threading.Event()
        release = threading.Event()

        def fetch(term, endpoint):
            calls.append(term)
            entered.set()
            assert release.wait(5)
            if fail:
                raise ValueError("failed")
            return {"candidates": [{"uri": "urn:x"}]}

        search = core._single_flight(fetch)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(search, "same", "url")
            assert entered.wait(5)
            second = pool.submit(search, "same", "url")
            time.sleep(0.05)
            release.set()
            if fail:
                for future in (first, second):
                    try:
                        future.result()
                        assert False
                    except ValueError:
                        pass
            else:
                assert first.result() == second.result()
        assert calls == ["same"]


@pytest.mark.usefixtures("professional_semantics")
def test_expansion_batch_produces_same_mappings_and_provenance():
    calls = []

    def exact(term):
        return {"candidates": [], "truncated": False}

    def broad(term, endpoint):
        return {"candidates": [], "truncated": False}

    def suggest(fields, context):
        return {
            f["structural_path"]: {
                "status": "suggested",
                "terms": ["wind speed", "dew point"],
            }
            for f in fields
        }

    def batch(terms):
        calls.append(terms)
        return {
            term: {
                "candidates": [{"uri": "urn:" + term, "evidence": [{"label": term}]}],
                "truncated": False,
            }
            for term in terms
        }

    def review(fields, context):
        return {
            f["structural_path"]: {
                "status": "suggested",
                "candidate_uri": f["candidates"][0]["uri"],
                "confidence": 80,
                "reason": "match",
            }
            for f in fields
        }

    report = core.analyze_two_stage(
        {"one": 1, "two": 2},
        "https://example.test",
        exact,
        broad,
        review,
        "weather",
        suggest=suggest,
        exact_batch=batch,
    )
    assert calls == [["wind speed", "dew point"]]
    for field in report["fields"]:
        assert len(field["alternative_searches"]) == 2
        assert [c["uri"] for c in field["candidates"]] == [
            "urn:wind speed",
            "urn:dew point",
        ]
        assert field["candidates"][0]["discovery"][0]["method"] == "llm_suggested_exact"


def test_batch_bypass_never_creates_cache(tmp_path):
    directory = tmp_path / "cache"
    cache = VocabularyCache(directory, mode="bypass")
    seen = []

    def batch(terms):
        seen.append(terms)
        return {term: {"candidates": [], "truncated": False} for term in terms}

    result = cache.search_many(
        ["one", "two"],
        profile(),
        "en",
        "exact",
        "exact",
        batch,
        lambda term: (_ for _ in ()).throw(AssertionError("single lookup")),
    )
    assert seen == [["one", "two"]]
    assert all(item["cache"]["status"] == "bypassed" for item in result.values())
    assert not directory.exists()


def test_failed_shared_search_does_not_retain_exception_resources():
    import gc
    import weakref

    class Resource:
        pass

    resources = []

    def fetch(term, endpoint):
        resource = Resource()
        resources.append(weakref.ref(resource))
        raise ValueError("failure")

    search = core._single_flight(fetch)
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        try:
            search("term", "endpoint")
        except ValueError:
            pass
        assert resources[0]() is None
    finally:
        if was_enabled:
            gc.enable()
