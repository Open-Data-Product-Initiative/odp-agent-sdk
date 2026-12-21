"""Batch searches preserve per-field results, caching and failure status."""

import json
import yaml
from open_data_products.cli import main
from open_data_products_semantics import cli, sparql


def _setup(tmp_path, monkeypatch):
    config = tmp_path / "connections.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "s",
                "connections": {
                    "s": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                        "sparql_url": "https://example.test/sparql",
                    }
                },
            }
        )
    )
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps({"term_{}".format(i): i for i in range(25)}))
    monkeypatch.setattr(
        cli, "search_concepts", lambda *a, **kw: {"candidates": [], "truncated": False}
    )
    return config, payload


def test_cli_batches_and_reuses_individual_cache_entries(tmp_path, monkeypatch, capsys):
    config, payload = _setup(tmp_path, monkeypatch)
    calls = []

    def batch(terms, profile, **kwargs):
        calls.append(list(terms))
        return {t: {"candidates": [], "truncated": False} for t in terms}

    monkeypatch.setattr(sparql, "search_exact_batch", batch)
    for i in range(2):
        assert (
            main(
                [
                    "semantics",
                    "analyze",
                    "--payload",
                    str(payload),
                    "--config",
                    str(config),
                    "--connection",
                    "s",
                    "--output",
                    str(tmp_path / ("out%d.json" % i)),
                ]
            )
            == 0
        )
        capsys.readouterr()
    assert [len(c) for c in calls] == [10, 10, 5]


def test_batch_failure_is_reported_not_cached_as_empty(tmp_path, monkeypatch, capsys):
    config, payload = _setup(tmp_path, monkeypatch)
    payload.write_text('{"first": 1, "second": 2}')
    calls = []

    def batch(terms, profile, **kwargs):
        calls.append(terms)
        raise ValueError("temporary failure")

    monkeypatch.setattr(sparql, "search_exact_batch", batch)
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("temporary failure")),
    )
    for i in range(2):
        assert (
            main(
                [
                    "semantics",
                    "analyze",
                    "--payload",
                    str(payload),
                    "--config",
                    str(config),
                    "--connection",
                    "s",
                    "--output",
                    str(tmp_path / ("out%d.json" % i)),
                ]
            )
            == 1
        )
        report = json.loads((tmp_path / ("out%d.json" % i)).read_text())
        assert report["process"]["phases"][0]["status"] == "failed"
        capsys.readouterr()
    assert len(calls) == 2


def test_completed_batch_results_survive_deadline(monkeypatch):
    from open_data_products_semantics import core

    clock = [0]
    monkeypatch.setattr(core.time, "monotonic", lambda: clock[0])

    def prefetch(terms, deadline):
        clock[0] = 2
        return {term: exact(term) for term in terms}

    def exact(term):
        if term == "wind":
            return {
                "candidates": [{"uri": "urn:wind", "evidence": []}],
                "truncated": False,
            }
        return {"candidates": [], "truncated": False}

    def broad(*args):
        raise AssertionError("A new broad request must not start after the deadline")

    report = core.analyze_two_stage(
        {"wind": 1, "pressure": 2},
        "https://example.test",
        exact,
        broad,
        record_trace=True,
        search_time_limit=1,
        initial_exact_prefetch=prefetch,
    )
    fields = {f["query"]: f for f in report["fields"]}
    assert fields["wind"]["candidates"][0]["uri"] == "urn:wind"
    assert fields["pressure"]["exact_search_status"] == "completed"
    assert fields["pressure"]["search_skip_reason"] == "search_time_limit_reached"
    assert report["partial"]
