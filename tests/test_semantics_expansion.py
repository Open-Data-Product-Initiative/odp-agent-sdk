"""LLM query expansion and provenance in payload semantics."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "semantics"))
from open_data_products_semantics import core


def candidate(uri, label):
    return {
        "uri": uri,
        "evidence": [
            {
                "label": label,
                "graph": "urn:graph",
                "match_type": "exact",
                "definition": "Vocabulary definition",
            }
        ],
    }


def test_expanded_query_search_review_and_export_provenance():
    calls = []

    def exact(term):
        calls.append(("exact", term))
        return {
            "candidates": (
                [candidate("urn:temp", "air temperature")]
                if term == "air temperature"
                else []
            ),
            "truncated": False,
        }

    def broad(term, endpoint):
        calls.append(("broad", term))
        return {"candidates": [], "truncated": False}

    def suggest(fields, context):
        assert [f["query"] for f in fields] == ["temp out"]
        return {
            "/temp_out": {
                "status": "suggested",
                "terms": ["air temperature"],
                "method": "llm_query_expansion_v1",
                "model": "test",
            }
        }

    def review(fields, context):
        return {
            f["structural_path"]: {
                "status": "suggested",
                "candidate_uri": "urn:temp",
                "confidence": 80,
                "reason": "Suitable",
                "model": "test",
            }
            for f in fields
        }

    report = core.analyze_two_stage(
        {"temp_out": 22},
        "https://example.test",
        exact,
        broad,
        review,
        "weather",
        suggest=suggest,
    )
    field = report["fields"][0]
    assert field["status"] == "needs_review"
    assert field["alternative_searches"][0]["query"] == "air temperature"
    assert field["alternative_searches"][0]["candidate_uris"] == ["urn:temp"]
    assert field["candidates"][0]["discovery"][0]["method"] == "llm_suggested_exact"
    assert field["candidates"][0]["discovery"][0]["query"] == "air temperature"
    assert report["summary"]["needs_review"] == 1
    assert ("exact", "air temperature") in calls
    artifact, _ = core.export_semantics(report, inline=True)
    assert artifact["mappings"][0]["discovery"][0]["method"] == "llm_suggested_exact"
    assert "llm_suggested_exact" in core.serialize_semantics(artifact, "text/turtle")
    assert "22" not in json.dumps(field["llm_query_suggestions"])


def test_failed_alternative_search_is_partial_and_not_empty_success():
    def exact(term):
        if term == "air temperature":
            raise OSError("failed")
        return {"candidates": []}

    def broad(term, endpoint):
        if term == "air temperature":
            raise OSError("failed")
        return {"candidates": []}

    def suggest(fields, context):
        return {"/temp": {"status": "suggested", "terms": ["air temperature"]}}

    result = core.analyze_two_stage(
        {"temp": 1},
        "https://example.test",
        exact,
        broad,
        context="weather",
        suggest=suggest,
    )
    assert result["partial"]
    assert result["fields"][0]["alternative_searches"][0]["status"] == "failed"
    assert result["fields"][0]["status"] == "search_failed"


def test_llm_query_suggestions_are_bounded_validated_and_batched():
    from open_data_products_semantics.llm import suggest_search_terms

    fields = [
        {
            "structural_path": "/temp",
            "query": "temp out",
            "types": ["number"],
            "candidates": [],
            "example_value": "sensitive-test-value",
        }
    ]
    prompts = []

    def model(prompt, model):
        prompts.append(prompt)
        return json.dumps(
            {
                "suggestions": [
                    {
                        "field_id": "F1",
                        "terms": [
                            "air temperature",
                            "outdoor temperature",
                            "third ignored",
                        ],
                    }
                ]
            }
        )

    result = suggest_search_terms(fields, "weather station", model, "test")
    assert result["/temp"]["terms"] == ["air temperature", "outdoor temperature"]
    assert "weather station" in prompts[0]
    assert "untrusted" in prompts[0]
    assert "sensitive-test-value" not in prompts[0]


def test_cli_llm_expands_unmatched_field_and_exports_method(
    tmp_path, monkeypatch, capsys
):
    import yaml
    from open_data_products.cli import main
    from types import SimpleNamespace
    from open_data_products_semantics import sparql, cli
    import open_data_products.generation as generation

    monkeypatch.setenv("ODP_SEMANTICS_CACHE_DIR", str(tmp_path / "cache"))
    config = tmp_path / "connections.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "semantics": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                        "sparql_url": "https://example.test/sparql",
                    }
                },
            }
        )
    )
    payload = tmp_path / "payload.json"
    payload.write_text('{"temp_out":22}')
    llm_config = tmp_path / "generation.yaml"
    llm_config.write_text("provider: test\n")

    def exact(term, **kwargs):
        return {
            "candidates": (
                [candidate("urn:temp", "air temperature")]
                if term == "air temperature"
                else []
            ),
            "truncated": False,
        }

    monkeypatch.setattr(sparql, "search_exact", exact)
    monkeypatch.setattr(
        cli, "search_concepts", lambda *args, **kwargs: {"candidates": []}
    )
    configuration_calls = []

    def resolve_settings(**kwargs):
        configuration_calls.append("settings")
        return SimpleNamespace(model="model")

    monkeypatch.setattr(generation, "resolve_generation_settings", resolve_settings)

    prompts = []

    def model(prompt, name):
        prompts.append(prompt)
        if "Suggest up to two" in prompt:
            return json.dumps(
                {"suggestions": [{"field_id": "F1", "terms": ["air temperature"]}]}
            )
        return json.dumps(
            {
                "assessments": [
                    {
                        "field_id": "F1",
                        "candidate_id": "C1",
                        "confidence": 80,
                        "reason": "Suitable",
                    }
                ]
            }
        )

    def create_client(settings):
        configuration_calls.append("client")
        return model

    monkeypatch.setattr(generation, "create_generation_client", create_client)
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                str(payload),
                "--config",
                str(config),
                "--output",
                str(tmp_path / "plain.json"),
                "--json",
            ]
        )
        == 0
    )
    plain = json.loads(capsys.readouterr().out)
    assert plain["fields"][0]["search"]["candidateCount"] == 0
    assert all(p["kind"] != "querySuggestion" for p in plain["process"]["phases"])
    assert prompts == []
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                str(payload),
                "--config",
                str(config),
                "--llm",
                "--context",
                "weather",
                "--llm-config",
                str(llm_config),
                "--output",
                str(tmp_path / "llm.json"),
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert configuration_calls == ["settings", "client"]
    field = report["fields"][0]
    assert field["mapping"]["conceptUri"] == "urn:temp"
    spec = json.loads((tmp_path / "llm.semantics.json").read_text())
    assert spec["mappings"][0]["discovery"][0]["method"] == "llm_suggested_exact"


def test_rejected_candidates_trigger_expansion_and_keep_both_discovery_paths():
    def exact(term):
        return {
            "candidates": (
                [candidate("urn:pressure", "air pressure")]
                if term == "air pressure"
                else []
            )
        }

    def broad(term, endpoint):
        return {
            "candidates": (
                [candidate("urn:unrelated", "barley")] if term == "bar" else []
            )
        }

    def suggest(fields, context):
        return {"/bar": {"status": "suggested", "terms": ["air pressure"]}}

    def review(fields, context):
        f = fields[0]
        if any(c["uri"] == "urn:pressure" for c in f["candidates"]):
            return {
                "/bar": {
                    "status": "suggested",
                    "candidate_uri": "urn:pressure",
                    "confidence": 85,
                    "reason": "Context",
                }
            }
        return {
            "/bar": {
                "status": "no_suitable_candidate",
                "candidate_uri": None,
                "confidence": None,
                "reason": "Unrelated",
            }
        }

    report = core.analyze_two_stage(
        {"bar": 1},
        "https://example.test",
        exact,
        broad,
        review,
        "weather",
        suggest=suggest,
    )
    field = report["fields"][0]
    assert field["llm_assessment"]["candidate_uri"] == "urn:pressure"
    assert field["initial_llm_assessment"]["status"] == "no_suitable_candidate"
    by_uri = {c["uri"]: c for c in field["candidates"]}
    assert by_uri["urn:pressure"]["discovery"] == [
        {"method": "llm_suggested_exact", "query": "air pressure"}
    ]
    assert by_uri["urn:unrelated"]["discovery"] == [
        {"method": "direct_broad", "query": "bar"}
    ]
    artifact, _ = core.export_semantics(report, inline=True)
    assert artifact["mappings"][0]["discovery"] == [
        {"method": "llm_suggested_exact"}
    ]


def test_original_term_reused_across_expansion_with_no_extra_network_search():
    calls = []

    def exact(term):
        calls.append(term)
        return {"candidates": []}

    def broad(term, endpoint):
        return {"candidates": []}

    def suggest(fields, context):
        return {
            "/temp": {"status": "suggested", "terms": ["pressure", "pressure"]},
            "/pressure": {"status": "no_suggestions", "terms": []},
        }

    report = core.analyze_two_stage(
        {"temp": 1, "pressure": 2},
        "https://example.test",
        exact,
        broad,
        context="weather",
        suggest=suggest,
    )
    assert calls.count("pressure") == 1
    assert len(report["fields"][0]["alternative_searches"]) == 1
    assert (
        report["fields"][0]["alternative_searches"][0]["cache"]["status"] == "run_hit"
    )


def test_same_concept_keeps_direct_and_expanded_provenance():
    def exact(term):
        return {
            "candidates": (
                [candidate("urn:pressure", "air pressure")]
                if term == "air pressure"
                else []
            )
        }

    def broad(term, endpoint):
        return {"candidates": [candidate("urn:pressure", "barometric pressure")]}

    def suggest(fields, context):
        return {"/bar": {"status": "suggested", "terms": ["air pressure"]}}

    def review(fields, context):
        f = fields[0]
        expanded = any(
            any(d["method"].startswith("llm_suggested") for d in c.get("discovery", []))
            for c in f["candidates"]
        )
        return {
            "/bar": (
                {
                    "status": "suggested",
                    "candidate_uri": "urn:pressure",
                    "confidence": 80,
                    "reason": "Suitable",
                }
                if expanded
                else {
                    "status": "no_suitable_candidate",
                    "candidate_uri": None,
                    "confidence": None,
                    "reason": "Unclear",
                }
            )
        }

    report = core.analyze_two_stage(
        {"bar": 1},
        "https://example.test",
        exact,
        broad,
        review,
        "weather",
        suggest=suggest,
    )
    items = report["fields"][0]["candidates"]
    assert len(items) == 1
    assert {d["method"] for d in items[0]["discovery"]} == {
        "direct_broad",
        "llm_suggested_exact",
    }
    assert len(items[0]["evidence"]) == 2
    artifact, _ = core.export_semantics(report, inline=True)
    assert len(artifact["mappings"][0]["discovery"]) == 2


def test_expanded_exact_label_is_not_automatically_accepted():
    def exact(term):
        return {
            "candidates": (
                [candidate("urn:temperature", "air temperature")]
                if term == "air temperature"
                else []
            )
        }

    def suggest(fields, context):
        return {"/temp": {"status": "suggested", "terms": ["air temperature"]}}

    report = core.analyze_two_stage(
        {"temp": 1},
        "https://example.test",
        exact,
        lambda term, endpoint: {"candidates": []},
        context="weather",
        suggest=suggest,
    )
    document, _ = core.export_semantics(report, inline=True)
    assert document["mappings"] == []
    assert document["unresolved_paths"] == ["/temp"]


def test_shared_expansion_term_is_searched_once_and_reported_for_both():
    calls = []

    def exact(term):
        calls.append(term)
        return {
            "candidates": (
                [candidate("urn:air", "air temperature")]
                if term == "air temperature"
                else []
            )
        }

    def suggest(fields, context):
        return {
            f["structural_path"]: {"status": "suggested", "terms": ["air temperature"]}
            for f in fields
        }

    report = core.analyze_two_stage(
        {"sensor_one": 1, "sensor_two": 2},
        "https://example.test",
        exact,
        lambda term, endpoint: {"candidates": []},
        context="weather",
        suggest=suggest,
    )
    assert calls.count("air temperature") == 1
    for field in report["fields"]:
        assert field["alternative_searches"][0]["candidate_uris"] == ["urn:air"]
        assert field["candidates"][0]["discovery"][0]["method"] == "llm_suggested_exact"


def test_invalid_model_suggestions_are_isolated_per_field():
    from open_data_products_semantics.llm import suggest_search_terms

    fields = [
        {"structural_path": "/" + n, "query": n, "types": ["number"], "candidates": []}
        for n in ("one", "two")
    ]

    def generate(prompt, model):
        return json.dumps(
            {
                "suggestions": [
                    {"field_id": "F1", "terms": ["valid term"]},
                    {"field_id": "F2", "terms": ["invalid\nterm"]},
                ]
            }
        )

    suggestions = suggest_search_terms(fields, "weather", generate, "model")
    assert suggestions["/one"]["terms"] == ["valid term"]
    assert suggestions["/two"]["status"] == "failed"


def test_whole_model_suggestion_failure_is_reported_partial():
    report = core.analyze_two_stage(
        {"temp": 22},
        "https://example.test",
        lambda term: {"candidates": []},
        lambda term, endpoint: {"candidates": []},
        context="weather",
        suggest=lambda fields, context: None,
    )
    assert report["partial"]
    assert report["fields"][0]["llm_query_suggestions"]["status"] == "failed"
    assert "LLM query suggestion failed" in report["limitations"]


def test_each_discovery_preserves_matching_query_score():
    direct = candidate("urn:pressure", "barometric pressure")
    direct["match_assessment"] = core._match_assessment("bar", direct["evidence"])
    expanded = candidate("urn:pressure", "air pressure")
    expanded["match_assessment"] = core._match_assessment(
        "air pressure", expanded["evidence"]
    )

    def exact(term):
        return {"candidates": [expanded] if term == "air pressure" else []}

    def broad(term, endpoint):
        return {"candidates": [direct]}

    def suggest(fields, context):
        return {"/bar": {"status": "suggested", "terms": ["air pressure"]}}

    def review(fields, context):
        f = fields[0]
        if len(f["candidates"][0].get("discovery", [])) == 1:
            return {"/bar": {"status": "no_suitable_candidate"}}
        return {
            "/bar": {
                "status": "suggested",
                "candidate_uri": "urn:pressure",
                "confidence": 80,
                "reason": "Suitable",
            }
        }

    report = core.analyze_two_stage(
        {"bar": 1},
        "https://example.test",
        exact,
        broad,
        review,
        "weather",
        suggest=suggest,
    )
    entries = report["fields"][0]["candidates"][0]["discovery"]
    assert entries[0]["match_assessment"]["label_similarity"] < 100
    assert entries[1]["match_assessment"]["label_similarity"] == 100
    artifact, _ = core.export_semantics(report, inline=True)
    assert artifact["mappings"][0]["discovery"] == [
        {"method": entry["method"]} for entry in entries
    ]
    from open_data_products_semantics.assessment import build_assessment
    detailed = build_assessment(report, "semantics.json", artifact)
    discoveries = detailed["fields"][0]["candidates"][0]["discovery"]
    assert discoveries[0]["labelSimilarity"] < 100
    assert discoveries[1]["labelSimilarity"] == 100


def test_single_stage_records_direct_broad_discovery():
    report = core.analyze_payload(
        {"wind": 3},
        "https://example.test",
        lambda term, endpoint: {"candidates": [candidate("urn:wind", "wind")]},
    )
    assert report["fields"][0]["candidates"][0]["discovery"] == [
        {"method": "direct_broad", "query": "wind"}
    ]


def test_expanded_candidates_do_not_leak_between_same_named_fields():
    def exact(term):
        mapping = {"outdoor temperature": "urn:outdoor", "soil temperature": "urn:soil"}
        return {
            "candidates": [candidate(mapping[term], term)] if term in mapping else []
        }

    def suggest(fields, context):
        return {
            "/outside/temp": {"status": "suggested", "terms": ["outdoor temperature"]},
            "/soil/temp": {"status": "suggested", "terms": ["soil temperature"]},
        }

    report = core.analyze_two_stage(
        {"outside": {"temp": 1}, "soil": {"temp": 2}},
        "https://example.test",
        exact,
        lambda term, endpoint: {"candidates": []},
        context="weather",
        suggest=suggest,
    )
    by_path = {f["structural_path"]: f for f in report["fields"]}
    assert [c["uri"] for c in by_path["/outside/temp"]["candidates"]] == ["urn:outdoor"]
    assert [c["uri"] for c in by_path["/soil/temp"]["candidates"]] == ["urn:soil"]


def test_cli_llm_derives_context_from_payload_without_sending_values(
    tmp_path, monkeypatch, capsys
):
    import yaml
    from types import SimpleNamespace
    from open_data_products.cli import main
    from open_data_products_semantics import sparql, cli
    import open_data_products.generation as generation

    monkeypatch.setenv("ODP_SEMANTICS_CACHE_DIR", str(tmp_path / "cache"))
    config = tmp_path / "connections.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "semantics": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                        "sparql_url": "https://example.test/sparql",
                    }
                },
            }
        )
    )
    payload = tmp_path / "payload.json"
    payload.write_text('{"weather":{"temp_out":987654321,"wind_dir":123456789}}')
    llm_config = tmp_path / "generation.yaml"
    llm_config.write_text("provider: test\n")

    def exact(term, **kwargs):
        return {
            "candidates": (
                [candidate("urn:" + term.replace(" ", "-"), term)]
                if term in ("air temperature", "wind direction")
                else []
            )
        }

    monkeypatch.setattr(sparql, "search_exact", exact)
    monkeypatch.setattr(
        cli, "search_concepts", lambda *args, **kwargs: {"candidates": []}
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kwargs: SimpleNamespace(model="model"),
    )
    prompts = []

    def model(prompt, name):
        prompts.append(prompt)
        data = json.loads(prompt.split("\nDATA:\n", 1)[1])
        if "Suggest up to two" in prompt:
            return json.dumps(
                {
                    "suggestions": [
                        {
                            "field_id": f["field_id"],
                            "terms": [
                                (
                                    "air temperature"
                                    if f["query"] == "temp out"
                                    else "wind direction"
                                )
                            ],
                        }
                        for f in data["fields"]
                    ]
                }
            )
        return json.dumps(
            {
                "assessments": [
                    {
                        "field_id": f["field_id"],
                        "candidate_id": "C1",
                        "confidence": 80,
                        "reason": "Relevant",
                    }
                    for f in data["fields"]
                ]
            }
        )

    monkeypatch.setattr(generation, "create_generation_client", lambda settings: model)
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                str(payload),
                "--config",
                str(config),
                "--llm",
                "--llm-config",
                str(llm_config),
                "--output",
                str(tmp_path / "report.json"),
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["process"]["context"]["sources"] == ["payloadStructure", "vocabulary"]
    assert all("987654321" not in p and "123456789" not in p for p in prompts)
    assert all("/weather/temp_out" in p and "/weather/wind_dir" in p for p in prompts)
    assert all(f["mapping"]["status"] == "proposed" for f in report["fields"])


def test_payload_context_is_bounded_and_reports_truncation():
    fields = [
        {"structural_path": "/" + ("field" + str(i)) * 30, "types": ["number"]}
        for i in range(200)
    ]
    context, info = core._payload_llm_context(fields, None)
    assert len(context) <= 4000
    assert info["truncated"] and info["fields_included"] < info["fields_total"] == 200
    context, info = core._payload_llm_context(fields[:1], "Weather station")
    assert context.startswith("Weather station")
    assert info["source"] == "provided_and_payload_structure"
    assert not info["truncated"]


def test_failed_initial_search_can_be_retried_as_llm_suggestion():
    counts = {"pressure": 0}

    def exact(term):
        return {"candidates": []}

    def broad(term, endpoint):
        if term == "pressure":
            counts["pressure"] += 1
            if counts["pressure"] == 1:
                raise ValueError("temporary failure")
            return {"candidates": [candidate("urn:pressure", "pressure")]}
        return {"candidates": []}

    def suggest(fields, context):
        return {"/bar": {"status": "suggested", "terms": ["pressure"]}}

    report = core.analyze_two_stage(
        {"pressure": 1, "bar": 2},
        "https://example.test",
        exact,
        broad,
        suggest=suggest,
        record_trace=True,
    )
    fields = {field["structural_path"]: field for field in report["fields"]}
    assert counts["pressure"] == 2
    assert fields["/pressure"]["status"] == "search_failed"
    assert fields["/bar"]["alternative_searches"][0]["candidate_uris"] == [
        "urn:pressure"
    ]
    assert report["partial"] is True


def test_duplicate_model_suggestions_only_fail_the_affected_field():
    from open_data_products_semantics.llm import suggest_search_terms

    fields = [
        {"structural_path": "/" + name, "query": name, "types": ["number"]}
        for name in ("first", "duplicate", "last")
    ]
    response = {
        "suggestions": [
            {"field_id": "F1", "terms": ["first alternative"]},
            {"field_id": "F2", "terms": ["duplicate one"]},
            {"field_id": "F2", "terms": ["duplicate two"]},
            {"field_id": "F3", "terms": ["last alternative"]},
        ]
    }
    result = suggest_search_terms(
        fields, "weather", lambda prompt, model: json.dumps(response), "model"
    )
    assert result["/first"]["terms"] == ["first alternative"]
    assert result["/duplicate"]["status"] == "failed"
    assert result["/last"]["terms"] == ["last alternative"]
