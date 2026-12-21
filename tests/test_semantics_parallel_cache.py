"""Exercise real process coordination and bounded concurrent REST work."""

import multiprocessing
import os
from queue import Empty
import threading

import pytest
from open_data_products.persistence import StorageProfile, StoreManager
from open_data_products.integrations.config import ConnectionProfile
from open_data_products_semantics.sqlite_cache import SQLiteVocabularyCache
from open_data_products_semantics import core, mcp

pytestmark = pytest.mark.skipif(
    os.name != "posix", reason="Storage ACLs not verified on Windows"
)


def _profile():
    return ConnectionProfile(
        "test",
        "semantics",
        "https://example.test",
        "",
        token_source="none",
        sparql_url="https://example.test/sparql",
    )


def _worker(path, start, release, events, results, terms=None, journal_mode="delete"):
    manager = StoreManager(StorageProfile(path=path, journal_mode=journal_mode))
    cache = SQLiteVocabularyCache(manager)
    start.wait(timeout=20)

    def provider(*args, **kwargs):
        requested = args[0] if terms else ["same"]
        events.put(requested)
        if not release.wait(20):
            raise RuntimeError("Provider release timed out")
        if terms:
            return {
                "results": [
                    {"term": t, "result": {"candidates": [], "truncated": False}}
                    for t in requested
                ]
            }
        return {"candidates": [{"uri": "urn:shared"}]}

    if terms is None:
        result = cache.search("same", _profile(), "en", "exact", "broad", provider)
        results.put(result["cache"]["source"])
    else:
        mcp.search_exact_batch = provider
        result = mcp._invoke("searchExactBatch", {"terms": terms}, _profile(), cache)
        results.put(len(result["results"]))


def _run_processes(tmp_path, terms, journal_mode):
    from open_data_products.persistence import _wal_safe

    if journal_mode == "wal" and not _wal_safe():
        pytest.skip("SQLite runtime does not meet WAL safety policy")
    path = tmp_path / "private" / "store.sqlite3"
    StoreManager(StorageProfile(path=path, journal_mode=journal_mode)).initialize()
    ctx = multiprocessing.get_context("spawn")
    n = 4 if terms is None else len(terms)
    start, release, events, results = (
        ctx.Barrier(n + 1),
        ctx.Event(),
        ctx.Queue(),
        ctx.Queue(),
    )
    children = [
        ctx.Process(
            target=_worker,
            args=(
                str(path),
                start,
                release,
                events,
                results,
                None if terms is None else terms[i],
                journal_mode,
            ),
        )
        for i in range(n)
    ]
    try:
        for child in children:
            child.start()
        start.wait(timeout=20)
        first = events.get(timeout=20)
        with pytest.raises(Empty):
            events.get(timeout=0.4)
        release.set()
        for child in children:
            child.join(25)
            assert child.exitcode == 0
        calls = [first]
        while True:
            try:
                calls.append(events.get(timeout=0.2))
            except Empty:
                break
        return calls, [results.get(timeout=2) for _ in children]
    finally:
        release.set()
        for child in children:
            if child.is_alive():
                child.terminate()
                child.join(5)


@pytest.mark.parametrize("journal_mode", ["delete", "wal"])
def test_concurrent_processes_share_one_rest_request(tmp_path, journal_mode):
    calls, sources = _run_processes(tmp_path, None, journal_mode)
    assert calls == [["same"]]
    assert sorted(sources) == ["cache", "cache", "cache", "service"]


@pytest.mark.parametrize("journal_mode", ["delete", "wal"])
def test_overlapping_mcp_batches_do_not_repeat_a_term(tmp_path, journal_mode):
    calls, results = _run_processes(tmp_path, [["a", "b"], ["b", "c"]], journal_mode)
    assert sorted(t for call in calls for t in call) == ["a", "b", "c"]
    assert results == [2, 2]


def test_broad_workers_are_bounded_and_results_remain_ordered():
    barrier = threading.Barrier(3)
    lock = threading.Lock()
    active = [0, 0]

    def search(term, endpoint):
        with lock:
            active[0] += 1
            active[1] = max(active)
        barrier.wait(timeout=5)
        with lock:
            active[0] -= 1
        return {"candidates": [{"uri": "urn:" + term}]}

    report = core.analyze_payload(
        {"first": 1, "second": 2, "third": 3},
        "https://example.test",
        search=search,
        _parallel_workers=3,
    )
    assert [f["query"] for f in report["fields"]] == ["first", "second", "third"]
    assert active[1] == 3 and not report["partial"]


def test_workspace_worker_limit_is_validated(tmp_path):
    from open_data_products.plugins import open_workspace

    db = tmp_path / "private" / "test.sqlite3"
    marker = tmp_path / "connections.yaml"
    marker.write_text(
        "version: 1\nstorage:\n  path: " + str(db) + "\n  journal_mode: delete\n"
    )
    plugin = tmp_path / ".open-data-products" / "plugins" / "semantics"
    plugin.mkdir(parents=True)
    config = plugin / "config.yaml"
    config.write_text(
        "version: 1\nplugin_id: semantics\nsettings:\n  search:\n    rest_workers: 5\n"
    )
    workspace = open_workspace(tmp_path)
    workspace.storage.initialize()
    assert SQLiteVocabularyCache.from_workspace(workspace).rest_workers == 5
    config.write_text(
        "version: 1\nplugin_id: semantics\nsettings:\n  search:\n    rest_workers: 9\n"
    )
    with pytest.raises(ValueError, match="between 1 and 8"):
        SQLiteVocabularyCache.from_workspace(workspace)


def test_parallel_rest_with_real_sqlite_storage(tmp_path):
    path = tmp_path / "private" / "store.sqlite3"
    manager = StoreManager(StorageProfile(path=path, journal_mode="delete"))
    manager.initialize()
    cache = SQLiteVocabularyCache(manager)
    calls = []
    lock = threading.Lock()

    def search(term, endpoint):
        def fetch():
            with lock:
                calls.append(term)
            return {"candidates": [{"uri": "urn:" + term}]}

        return cache.search(term, _profile(), "en", "exact", "broad", fetch)

    payload = {"term_{}".format(i): i for i in range(30)}
    report = core.analyze_payload(
        payload, "https://example.test", search=search, _parallel_workers=3
    )
    assert not report["partial"]
    assert len(calls) == 30
    report = core.analyze_payload(
        payload, "https://example.test", search=search, _parallel_workers=3
    )
    assert not report["partial"] and len(calls) == 30


def test_unavailable_coordination_does_not_fetch_uncoordinated(tmp_path, monkeypatch):
    path = tmp_path / "private" / "store.sqlite3"
    manager = StoreManager(StorageProfile(path=path, journal_mode="delete"))
    manager.initialize()
    cache = SQLiteVocabularyCache(manager)
    from open_data_products.persistence import StorageError

    def fail():
        raise StorageError("STORE_UNAVAILABLE", "unavailable")

    monkeypatch.setattr(manager, "open", fail)
    calls = []

    def fetch():
        calls.append(1)
        return {"candidates": []}

    with pytest.raises(ValueError, match="coordination unavailable"):
        cache.search("term", _profile(), "en", "exact", "broad", fetch)
    assert not calls and cache.warnings


def test_parallel_search_does_not_start_extra_work_after_deadline(monkeypatch):
    clock = [0]
    monkeypatch.setattr(core.time, "monotonic", lambda: clock[0])
    barrier = threading.Barrier(3)
    calls = []

    def search(term, endpoint):
        calls.append(term)
        barrier.wait(timeout=5)
        clock[0] = 2
        return {"candidates": []}

    report = core.analyze_payload(
        {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5},
        "https://example.test",
        search=search,
        search_time_limit=1,
        _parallel_workers=3,
    )
    assert len(calls) == 3
    assert report["summary"]["no_candidates"] == 3
    assert report["summary"]["not_searched"] == 2
    assert report["partial"]


def test_lease_validity_callback_failure_rolls_back(tmp_path, monkeypatch):
    path = tmp_path / "private" / "store.sqlite3"
    manager = StoreManager(StorageProfile(path=path, journal_mode="delete"))
    manager.initialize()
    with manager.open() as session:
        session.cache.put("test", "key", {"value": 1}, ttl_seconds=60)
        monkeypatch.setattr(session.cache, "get", lambda *args: None)

        def invalid(_):
            raise RuntimeError("validation failure")

        with pytest.raises(RuntimeError):
            session.cache.get_or_fetch(
                "test", "key", lambda: {"value": 2}, ttl_seconds=60, is_valid=invalid
            )
        session.cache.put("test", "another", {"value": 3}, ttl_seconds=60)
