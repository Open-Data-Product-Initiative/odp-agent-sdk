"""Persistent vocabulary cache behavior and process isolation."""

import json
import multiprocessing
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "semantics"))
from open_data_products_semantics.cache import OfflineCacheMiss, VocabularyCache
from open_data_products_semantics.core import analyze_payload, analyze_two_stage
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


def test_persistence_expiration_and_negative_ttl(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(
        "open_data_products_semantics.cache.time.time", lambda: clock[0]
    )
    calls = []

    def fetch():
        calls.append(1)
        return {"candidates": [{"uri": "urn:test"}]}

    cache = VocabularyCache(tmp_path, ttl=100, empty_ttl=10)
    assert lookup(cache, fetch=fetch)["cache"]["source"] == "service"
    hit = lookup(VocabularyCache(tmp_path, ttl=100, empty_ttl=10), fetch=fetch)
    assert hit["cache"]["source"] == "cache" and hit["cache"]["retrieved_at"]
    assert len(calls) == 1
    lookup(cache, term="empty", fetch=lambda: {"candidates": []})
    clock[0] += 11
    assert lookup(cache, term="empty", fetch=fetch)["cache"]["source"] == "service"
    assert lookup(cache, fetch=fetch)["cache"]["source"] == "cache"
    clock[0] += 90
    assert lookup(cache, fetch=fetch)["cache"]["source"] == "service"


@pytest.mark.skipif(
    os.name not in ("posix", "nt"),
    reason="Authenticated cache requires POSIX or Windows",
)
def test_key_isolation_and_authentication(tmp_path, monkeypatch):
    cache = VocabularyCache(tmp_path)
    for kwargs in (
        {},
        {"language": "fi"},
        {"p": profile("https://other.test")},
        {"method": "normalized-levenshtein"},
        {"kind": "exact"},
    ):
        assert lookup(cache, **kwargs)["cache"]["source"] == "service"
        assert lookup(cache, **kwargs)["cache"]["source"] == "cache"
    monkeypatch.setenv("TOKEN", "private-secret")
    private = profile(token_source="env")
    assert lookup(cache, p=private)["cache"]["source"] == "service"
    assert lookup(cache, p=private)["cache"]["source"] == "cache"
    assert "private-secret" not in cache.path.read_text()
    assert (
        lookup(VocabularyCache(tmp_path, mode="offline"), p=private)["cache"]["source"]
        == "cache"
    )
    monkeypatch.setenv("TOKEN", "other-private-secret")
    with pytest.raises(OfflineCacheMiss, match="miss"):
        lookup(VocabularyCache(tmp_path, mode="offline"), p=private)
    assert lookup(cache, p=private)["cache"]["source"] == "service"
    assert lookup(cache, p=private)["cache"]["source"] == "cache"
    assert "other-private-secret" not in cache.path.read_text()


def test_failure_bypass_refresh_and_corrupt_file(tmp_path):
    cache = VocabularyCache(tmp_path)

    def failure():
        raise OSError("service failure")

    with pytest.raises(OSError):
        lookup(cache, fetch=failure)
    assert not cache.path.exists()
    lookup(cache)
    before = cache.path.read_bytes()
    bypass_dir = tmp_path / "bypass"
    assert (
        lookup(VocabularyCache(bypass_dir, mode="bypass"))["cache"]["status"]
        == "bypassed"
    )
    assert not bypass_dir.exists()
    lookup(VocabularyCache(tmp_path, mode="bypass"))
    assert cache.path.read_bytes() == before
    assert (
        lookup(VocabularyCache(tmp_path, mode="refresh"))["cache"]["source"]
        == "service"
    )
    cache.path.write_text("{bad")
    result = lookup(cache)
    assert result["cache"]["status"] == "unavailable" and cache.warnings
    assert cache.path.read_text() == "{bad"
    cache.clear()
    assert not cache.path.exists()


def test_offline_missing_expired_and_partial(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(
        "open_data_products_semantics.cache.time.time", lambda: clock[0]
    )
    cache = VocabularyCache(tmp_path, ttl=20, empty_ttl=5)
    lookup(cache)
    offline = VocabularyCache(tmp_path, ttl=20, empty_ttl=5, mode="offline")
    assert lookup(offline)["cache"]["source"] == "cache"
    with pytest.raises(OfflineCacheMiss, match="miss"):
        lookup(offline, term="missing")
    clock[0] += 21
    with pytest.raises(OfflineCacheMiss, match="expired"):
        lookup(offline)

    def miss(term, endpoint):
        return lookup(offline, term=term)

    report = analyze_payload({"missing": 42}, "https://example.test", miss)
    assert report["partial"] and report["fields"][0]["status"] == "not_searched"
    assert report["fields"][0]["cache"]["status"] == "miss"
    report = analyze_two_stage(
        {"missing": 42},
        "https://example.test",
        lambda t: lookup(offline, term=t, kind="exact"),
        miss,
    )
    assert report["partial"] and report["fields"][0]["exact_cache"]["status"] == "miss"


def worker(directory, term):
    lookup(VocabularyCache(directory), term=term)


def test_concurrent_processes_merge_updates(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    processes = [
        ctx.Process(target=worker, args=(str(tmp_path), str(i))) for i in range(8)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(20)
        assert process.exitcode == 0
    assert len(json.loads((tmp_path / "search-cache.json").read_text())["entries"]) == 8


def test_cli_across_runs_and_offline_report(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    monkeypatch.setenv("ODP_SEMANTICS_CACHE_DIR", str(tmp_path / "cache"))
    config = tmp_path / "connections.yaml"
    config.write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n"
    )
    payload = tmp_path / "payload.json"
    payload.write_text('{"temperature": "private payload value"}')
    calls = []

    def fetch(term, endpoint, **kwargs):
        calls.append(term)
        return {"candidates": [], "retrieved_at": "2026-01-01T00:00:00Z"}

    monkeypatch.setattr(cli, "search_concepts", fetch)
    args = [
        "semantics",
        "analyze",
        "--payload",
        str(payload),
        "--config",
        str(config),
        "--json",
    ]
    assert main(args + ["--output", str(tmp_path / "first.json")]) == 0
    assert (
        json.loads(capsys.readouterr().out)["process"]["phases"][0]["fieldResults"][0][
            "searches"
        ][0]["resultSource"]
        == "service"
    )
    assert main(args + ["--output", str(tmp_path / "second.json")]) == 0
    report = json.loads(capsys.readouterr().out)
    search = report["process"]["phases"][0]["fieldResults"][0]["searches"][0]
    assert search["resultSource"] == "cache"
    assert search["retrievedAt"] == "2026-01-01T00:00:00Z"
    assert calls == ["temperature"]
    assert (
        "private payload value"
        not in (tmp_path / "cache" / "search-cache.json").read_text()
    )
    payload.write_text('{"missing": 42}')
    assert main(args + ["--offline", "--output", str(tmp_path / "offline.json")]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["fields"][0]["search"]["status"] == "notSearched"
    assert calls == ["temperature"]
    assert (
        main(["semantics", "cache", "clear", "--cache-dir", str(tmp_path / "cache")])
        == 0
    )
    capsys.readouterr()
    assert not (tmp_path / "cache" / "search-cache.json").exists()


def test_expired_results_never_mask_service_failure(tmp_path, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(
        "open_data_products_semantics.cache.time.time", lambda: clock[0]
    )
    cache = VocabularyCache(tmp_path, ttl=20, empty_ttl=5)
    lookup(cache)
    before = cache.path.read_bytes()
    clock[0] += 21

    def fail():
        raise OSError("timeout")

    with pytest.raises(OSError):
        lookup(cache, fetch=fail)
    assert cache.path.read_bytes() == before


def test_write_failure_continues_with_service(tmp_path, monkeypatch):
    cache = VocabularyCache(tmp_path)

    def fail(data):
        raise OSError("read-only")

    monkeypatch.setattr(cache, "_write", fail)
    result = lookup(cache)
    assert result["cache"]["status"] == "unavailable"
    assert result["candidates"] and cache.warnings


@pytest.mark.skipif(
    os.name not in ("posix", "nt"),
    reason="Authenticated cache requires POSIX or Windows",
)
def test_optional_token_uses_separate_cache_when_present(tmp_path, monkeypatch):
    monkeypatch.delenv("TOKEN", raising=False)
    optional = profile(token_source="env", token_required=False)
    cache = VocabularyCache(tmp_path)
    assert lookup(cache, p=optional)["cache"]["source"] == "service"
    assert lookup(cache, p=optional)["cache"]["source"] == "cache"
    monkeypatch.setenv("TOKEN", "secret")
    assert lookup(cache, p=optional)["cache"]["source"] == "service"
    assert lookup(cache, p=optional)["cache"]["source"] == "cache"


def test_insecure_directory_disables_authenticated_cache(tmp_path, monkeypatch):
    import os

    if os.name != "posix":
        pytest.skip("POSIX permission check")
    monkeypatch.setenv("TOKEN", "secret")
    tmp_path.chmod(0o755)
    cache = VocabularyCache(tmp_path)
    assert (
        lookup(cache, p=profile(token_source="env"))["cache"]["status"] == "unavailable"
    )
    assert cache.warnings and not cache.path.exists()


@pytest.mark.usefixtures("professional_semantics")
def test_two_stage_deduplicates_and_caches_search_not_llm(tmp_path):
    calls = []
    reviews = []
    cache = VocabularyCache(tmp_path)

    def exact(term):
        return cache.search(
            term, profile(), "en", "exact", "exact", lambda: fetch("exact", term)
        )

    def broad(term, endpoint):
        return cache.search(
            term, profile(), "en", "exact", "broad", lambda: fetch("broad", term)
        )

    def fetch(stage, term):
        calls.append((stage, term))
        return {"candidates": [] if stage == "exact" else [{"uri": "urn:test"}]}

    def review(fields, context):
        reviews.append(1)
        return {field["structural_path"]: {"status": "failed"} for field in fields}

    payload = {"one": {"temperature": 1}, "two": {"temperature": 2}}
    for _ in range(2):
        report = analyze_two_stage(
            payload, "https://example.test", exact, broad, review, "weather"
        )
        assert len(report["fields"]) == 2
    assert calls == [("exact", "temperature"), ("broad", "temperature")]
    assert len(reviews) == 2
    assert report["fields"][0]["cache"]["source"] == "cache"
    assert report["fields"][0]["exact_cache"]["source"] == "cache"
    assert "llm_assessment" not in cache.path.read_text()


@pytest.mark.skipif(
    os.name not in ("posix", "nt"),
    reason="Authenticated cache requires POSIX or Windows",
)
def test_credential_snapshot_keeps_request_and_cache_in_same_partition(
    tmp_path, monkeypatch
):
    from open_data_products_semantics.cache import CredentialSnapshot

    monkeypatch.setenv("TOKEN", "first-secret")
    p = CredentialSnapshot(profile(token_source="env"))
    cache = VocabularyCache(tmp_path)

    def fetch():
        monkeypatch.setenv("TOKEN", "second-secret")
        assert p.token() == "first-secret"
        return {"candidates": [{"uri": "urn:first"}]}

    result = lookup(cache, p=p, fetch=fetch)
    assert result["candidates"][0]["uri"] == "urn:first"
    with pytest.raises(OfflineCacheMiss):
        lookup(
            VocabularyCache(tmp_path, mode="offline"),
            p=CredentialSnapshot(profile(token_source="env")),
        )
    monkeypatch.setenv("TOKEN", "first-secret")
    result = lookup(
        VocabularyCache(tmp_path, mode="offline"),
        p=CredentialSnapshot(profile(token_source="env")),
    )
    assert result["candidates"][0]["uri"] == "urn:first"


def test_optional_credential_presence_is_snapshotted(monkeypatch):
    from open_data_products_semantics.cache import CredentialSnapshot

    monkeypatch.delenv("TOKEN", raising=False)
    anonymous = CredentialSnapshot(profile(token_source="env", token_required=False))
    monkeypatch.setenv("TOKEN", "secret")
    assert anonymous.token_source == "none"


@pytest.mark.skipif(
    os.name not in ("posix", "nt"),
    reason="Authenticated cache requires POSIX or Windows",
)
def test_authenticated_cli_caches_per_credential(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    monkeypatch.setenv("ODP_SEMANTICS_CACHE_DIR", str(tmp_path / "cache"))
    config = tmp_path / "connections.yaml"
    config.write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    auth:\n      type: bearer_token\n      token:\n        source: env\n        name: TEST_CACHE_TOKEN\n"
    )
    calls = []

    def fetch(term, endpoint, profile, **kwargs):
        calls.append(profile.token())
        return {"candidates": [{"uri": "urn:" + str(len(calls))}]}

    monkeypatch.setattr(cli, "search_concepts", fetch)
    args = [
        "semantics",
        "search",
        "--term",
        "temperature",
        "--config",
        str(config),
        "--json",
    ]
    monkeypatch.setenv("TEST_CACHE_TOKEN", "first-private-token")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["cache"]["source"] == "service"
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["cache"]["source"] == "cache"
    monkeypatch.setenv("TEST_CACHE_TOKEN", "second-private-token")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["candidates"][0]["uri"] == "urn:2"
    assert len(calls) == 2
    data = (tmp_path / "cache" / "search-cache.json").read_text()
    assert "first-private-token" not in data and "second-private-token" not in data


@pytest.mark.skipif(
    os.name not in ("posix", "nt"),
    reason="Authenticated cache requires POSIX or Windows",
)
def test_keychain_token_cache_partition(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from open_data_products.integrations import config

    monkeypatch.setattr(
        config.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(returncode=0, stdout="keychain-secret\n"),
    )
    p = profile(
        token_source="keychain", keychain_service="service", keychain_account="account"
    )
    cache = VocabularyCache(tmp_path)
    assert lookup(cache, p=p)["cache"]["source"] == "service"
    assert lookup(cache, p=p)["cache"]["source"] == "cache"
    assert "keychain-secret" not in cache.path.read_text()


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI test")
def test_windows_authenticated_cache_is_encrypted_and_tampering_is_rejected(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TOKEN", "test-token")
    cache = VocabularyCache(tmp_path)
    private = profile(token_source="env")
    result = {"candidates": [{"uri": "urn:private-result"}]}
    assert lookup(cache, p=private, fetch=lambda: result)["cache"]["status"] == "stored"
    raw = cache.path.read_text(encoding="utf-8")
    assert "urn:private-result" not in raw and "test-token" not in raw
    assert (
        lookup(VocabularyCache(tmp_path, mode="offline"), p=private)["cache"]["source"]
        == "cache"
    )
    data = json.loads(raw)
    entry = next(iter(data["entries"].values()))
    entry["protected"] = "AAAA"
    cache.path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(OfflineCacheMiss, match="unavailable"):
        lookup(VocabularyCache(tmp_path, mode="offline"), p=private)
    assert lookup(cache, p=private)["cache"]["status"] == "unavailable"


def test_protected_cache_failure_falls_back_without_plaintext(tmp_path, monkeypatch):
    import open_data_products_semantics.cache as cache_module

    monkeypatch.setenv("TOKEN", "test-token")
    monkeypatch.setattr(cache_module, "_windows_private_cache", lambda: True)

    def fail_protection(*args, **kwargs):
        raise OSError("DPAPI unavailable")

    monkeypatch.setattr(cache_module, "_windows_protect", fail_protection)
    cache = VocabularyCache(tmp_path)
    private = profile(token_source="env")
    result = lookup(
        cache, p=private, fetch=lambda: {"candidates": [{"uri": "private"}]}
    )
    assert result["cache"]["status"] == "unavailable"
    assert cache.warnings and not cache.path.exists()
    with pytest.raises(OfflineCacheMiss):
        lookup(VocabularyCache(tmp_path, mode="offline"), p=private)


def test_unreadable_private_entry_is_not_overwritten(tmp_path, monkeypatch):
    import open_data_products_semantics.cache as cache_module

    monkeypatch.setenv("TOKEN", "test-token")
    monkeypatch.setattr(cache_module, "_windows_private_cache", lambda: True)

    def protect(data, entropy, decrypt=False):
        if decrypt:
            raise OSError("Damaged encrypted data")
        return b"encrypted"

    monkeypatch.setattr(cache_module, "_windows_protect", protect)
    cache = VocabularyCache(tmp_path)
    private = profile(token_source="env")
    assert lookup(cache, p=private)["cache"]["status"] == "stored"
    before = cache.path.read_bytes()
    result = lookup(cache, p=private)
    assert result["cache"]["status"] == "unavailable"
    assert cache.path.read_bytes() == before
