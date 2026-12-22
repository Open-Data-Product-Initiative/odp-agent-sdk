"""Tests for the optional ODPS semantic assessment report draft."""

import json
import pytest
import sys
from pathlib import Path

import jsonschema
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "semantics"))
from open_data_products_semantics import assessment, core, sparql
from open_data_products.cli import main


def _assessment(report, artifact_reference, **kwargs):
    return assessment.build_assessment(
        report, artifact_reference, artifact=core._semantic_document(report), **kwargs
    )


def candidate(uri, label):
    return {
        "uri": uri,
        "evidence": [
            {
                "label": label,
                "definition": "Vocabulary definition",
                "match_type": "exact",
            }
        ],
    }


def test_date_time_checker_is_required(monkeypatch):
    monkeypatch.setattr(
        assessment, "FORMAT_CHECKER", jsonschema.FormatChecker(formats=[])
    )
    with pytest.raises(ValueError, match="rfc3339-validator"):
        assessment.require_format_checker()


def test_product_validation_rejects_invalid_generated_timestamp():
    from open_data_products_semantics.cli import _validate_product

    product = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "odps_v43_profiles.yaml").read_text()
    )
    product["product"]["semantics"] = {
        "generatedAt": "yesterday",
        "payloads": {"default": {"format": "application/json"}},
    }
    with pytest.raises(ValueError, match="pinned ODPS"):
        _validate_product(product)


def test_product_validation_rejects_unmigrated_42_contract():
    from open_data_products_semantics.cli import _validate_product

    product = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "odps_v42_profiles.yaml").read_text()
    )
    product["version"] = "4.3"
    with pytest.raises(ValueError, match="pinned ODPS"):
        _validate_product(product)


@pytest.mark.usefixtures("professional_semantics")
def test_report_records_direct_and_llm_searches_and_metrics():
    def exact(term):
        return {
            "candidates": (
                [candidate("urn:temperature", "air temperature")]
                if term == "air temperature"
                else []
            ),
            "cache": {"source": "service"},
        }

    def broad(term, endpoint):
        return {
            "candidates": [],
            "cache": {"source": "cache", "retrieved_at": "2026-01-01T00:00:00+00:00"},
        }

    def suggest(fields, context):
        return {"/temp": {"status": "suggested", "terms": ["air temperature"]}}

    def review(fields, context):
        return {
            "/temp": {
                "status": "suggested",
                "candidate_uri": "urn:temperature",
                "confidence": 80,
                "reason": "Relevant",
                "model": "test",
            }
        }

    report = core.analyze_two_stage(
        {"temp": 987654321},
        "https://example.org",
        exact,
        broad,
        review,
        suggest=suggest,
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    output = _assessment(report, "./product.json#/semantics", model="test")
    schema = json.loads(
        (
            Path(assessment.__file__).parent / "data/assessment-report.schema.json"
        ).read_text()
    )
    jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    ).validate(output)
    phases = {p["id"]: p for p in output["process"]["phases"]}
    assert "automatic-selection" not in phases
    rows, snippet = core.export_semantics(report, inline=True, json_layout="fields")
    assert (
        json.loads(snippet["product"]["semantics"]["payloads"]["default"]["spec"])
        == rows
    )
    assert rows == core.field_meanings(core._semantic_document(report), output)
    assert rows[0]["confidence"] == 80
    assert (
        phases["direct-exact"]["fieldResults"][0]["searches"][0]["candidateCount"] == 0
    )
    assert (
        phases["direct-broad"]["fieldResults"][0]["searches"][0]["resultSource"]
        == "cache"
    )
    assert (
        phases["query-suggestion"]["fieldResults"][0]["suggestedTerms"][0]["value"]
        == "air temperature"
    )
    assert phases["expanded-exact"]["fieldResults"][0]["searches"][0][
        "candidateUris"
    ] == ["urn:temperature"]
    assert output["fields"][0]["mapping"] == {
        "status": "proposed",
        "conceptUri": "urn:temperature",
        "confidence": 27,
    }
    assert output["fields"][0]["candidates"][0]["scores"][0]["calibrated"] is False
    assert output["metrics"]["mappingCoverage"]["value"] == 100
    assert output["metrics"]["acceptedCoverage"]["value"] == 0
    assert "987654321" not in json.dumps(output)
    assert output["process"]["context"]["payloadValuesSent"] == "no"


def test_failed_and_offline_searches_are_not_successful_empty_results():
    from open_data_products_semantics.cache import OfflineCacheMiss

    def unavailable(term):
        raise OfflineCacheMiss("missing")

    def broken(term, endpoint):
        raise ValueError("failure")

    report = core.analyze_two_stage(
        {"wind": 2}, "https://example.org", unavailable, broken, record_trace=True
    )
    output = _assessment(report, "./report.json")
    assert output["fields"][0]["search"] == {"status": "failed"}
    assert output["metrics"] == {}
    phases = output["process"]["phases"]
    assert phases[0]["fieldResults"][0]["searches"][0]["status"] == "notRun"
    assert phases[1]["fieldResults"][0]["searches"][0]["status"] == "failed"
    assert "candidateCount" not in phases[1]["fieldResults"][0]["searches"][0]


def test_cli_writes_odps_report_and_product_reference(tmp_path, monkeypatch, capsys):
    from open_data_products_semantics import cli

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.org\n    sparql_url: https://example.org/sparql\n"
    )
    Path("payload.json").write_text('{"wind":42}')
    source = Path(__file__).parent / "fixtures" / "odps_v43_profiles.yaml"
    product = yaml.safe_load(source.read_text())
    product["version"] = "4.3"
    product["schema"] = "https://example.org/odps/4.3/schema/odps.yaml"
    existing_semantics = {
        "productSemantics": {"format": "application/json", "spec": "{}"},
        "sources": [{"id": "glossary", "name": "Enterprise glossary"}],
    }
    product["product"]["semantics"] = existing_semantics
    Path("product.yaml").write_text(yaml.safe_dump(product))
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *args, **kwargs: {"candidates": [candidate("urn:wind", "wind")]},
    )
    builds = []
    build = core._semantic_document

    def count_builds(*args, **kwargs):
        builds.append(1)
        return build(*args, **kwargs)

    monkeypatch.setattr(core, "_semantic_document", count_builds)
    monkeypatch.setattr(cli, "_semantic_document", count_builds)
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--product",
                "product.yaml",
                "--odps-output",
                "enriched.yaml",
                "--output",
                "report.json",
            ]
        )
        == 0
    )
    assert len(builds) == 1
    assert "spec: |\n" in Path("enriched.yaml").read_text()
    enriched_semantics = yaml.safe_load(Path("enriched.yaml").read_text())["product"][
        "semantics"
    ]
    assert (
        enriched_semantics["productSemantics"] == existing_semantics["productSemantics"]
    )
    assert enriched_semantics["sources"][0] == existing_semantics["sources"][0]
    assert [item["id"] for item in enriched_semantics["sources"]] == [
        "glossary",
        "skos",
    ]
    assert enriched_semantics["sources"][1]["apiURL"] == "https://example.org/sparql"
    assert enriched_semantics["payloads"]["default"]["artifact"]["sources"] == ["skos"]
    profile = enriched_semantics["payloads"]["default"]
    assert profile["report"]["$ref"] == "report.json"
    result = json.loads(Path("report.json").read_text())
    assert result["artifact"]["reference"] == "report.semantics.json"
    assert json.loads(profile["artifact"]["spec"]) == json.loads(
        Path("report.semantics.json").read_text()
    )
    assert not Path("analysis.json").exists()
    assert result["fields"][0]["mapping"]["status"] == "proposed"
    assert (
        yaml.safe_load(Path("product.yaml").read_text())["product"]["semantics"]
        == existing_semantics
    )
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--product",
                "product.yaml",
                "--odps-output",
                "external.yaml",
                "--placement",
                "external",
                "--artifact",
                "semantic.json",
                "--output",
                "external-report.json",
            ]
        )
        == 0
    )
    external = json.loads(Path("external-report.json").read_text())
    assert external["artifact"]["reference"] == "semantic.json"
    assert Path("semantic.json").is_file()
    profile = yaml.safe_load(Path("external.yaml").read_text())["product"]["semantics"][
        "payloads"
    ]["default"]
    assert profile["artifact"]["$ref"] == "semantic.json"
    assert profile["report"]["$ref"] == "external-report.json"
    assert "assessment" not in profile
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--product",
                "product.yaml",
                "--odps-output",
                "automatic.yaml",
                "--placement",
                "external",
                "--output",
                "auto.json",
            ]
        )
        == 0
    )
    automatic = yaml.safe_load(Path("automatic.yaml").read_text())["product"][
        "semantics"
    ]["payloads"]["default"]
    assert automatic == {
        "artifact": {"$ref": "auto.semantics.json"},
        "report": {"$ref": "auto.json"},
        "confidenceMethod": "normalized-levenshtein",
    }
    assert (
        json.loads(Path("auto.json").read_text())["artifact"]["reference"]
        == "auto.semantics.json"
    )
    assert (
        json.loads(Path("auto.semantics.json").read_text())["mappings"][0][
            "concept_uri"
        ]
        == "urn:wind"
    )
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--output",
                "report.json",
            ]
        )
        == 1
    )
    assert not Path("second.json").exists()


def test_existing_profile_is_not_overwritten_or_report_created(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.org\n"
    )
    Path("payload.json").write_text('{"wind":1}')
    Path("report.semantics.json").write_text("existing")
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--output",
                "report.json",
            ]
        )
        == 1
    )
    assert not Path("report.json").exists()
    assert Path("report.semantics.json").read_text() == "existing"


def test_report_and_profile_references_resolve_in_different_directories(
    tmp_path, monkeypatch
):
    from urllib.parse import unquote

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n"
        "    base_url: https://example.org\n    sparql_url: https://example.org/sparql\n"
    )
    Path("payload.json").write_text('{"wind":1}')
    product = yaml.safe_load(
        (Path(__file__).parent / "fixtures" / "odps_v43_profiles.yaml").read_text()
    )
    product["version"] = "4.3"
    product["schema"] = "https://example.org/odps/4.3/schema/odps.yaml"
    Path("product.yaml").write_text(yaml.safe_dump(product))
    Path("reports here").mkdir()
    Path("profiles here").mkdir()
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *a, **k: {"candidates": [candidate("urn:wind", "wind")]},
    )
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--product",
                "product.yaml",
                "--odps-output",
                "updated.yaml",
                "--output",
                "reports here/report.json",
                "--placement",
                "external",
                "--artifact",
                "profiles here/semantic.json",
            ]
        )
        == 0
    )
    profile = yaml.safe_load(Path("updated.yaml").read_text())["product"]["semantics"][
        "payloads"
    ]["default"]
    report_path = Path(unquote(profile["report"]["$ref"]))
    semantic_path = Path(unquote(profile["artifact"]["$ref"]))
    report = json.loads(report_path.read_text())
    assert (
        report_path.parent / unquote(report["artifact"]["reference"])
    ).resolve() == semantic_path.resolve()


@pytest.mark.usefixtures("professional_semantics")
def test_model_failure_does_not_turn_an_unfinished_search_into_unresolved():
    report = core.analyze_two_stage(
        {"temp": 1},
        "https://example.org",
        lambda term: {"candidates": []},
        lambda term, endpoint: {"candidates": []},
        review=lambda fields, context: {},
        suggest=lambda fields, context: {},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    result = _assessment(report, "./analysis.json")
    assert result["fields"][0]["search"]["status"] == "partial"
    assert result["fields"][0]["mapping"]["status"] == "notEvaluated"
    assert result["metrics"] == {}
    phases = {p["id"]: p for p in result["process"]["phases"]}
    assert phases["query-suggestion"]["status"] == "failed"
    assert phases["expanded-exact"]["status"] == "notRun"


@pytest.mark.usefixtures("professional_semantics")
def test_free_text_context_does_not_claim_payload_values_were_never_sent():
    report = core.analyze_two_stage(
        {"temp": 1},
        "https://example.org",
        lambda term: {"candidates": []},
        lambda term, endpoint: {"candidates": []},
        review=lambda fields, context: {},
        context="free text",
        suggest=lambda fields, context: {
            "/temp": {"status": "no_suggestions", "terms": []}
        },
        record_trace=True,
    )
    output = _assessment(report, "./analysis.json", context_source="userProvided")
    assert output["process"]["context"]["payloadValuesSent"] == "unknown"


def test_direct_exact_failure_and_successful_fallback_are_partial():
    def failed(term):
        raise ValueError("unavailable")

    report = core.analyze_two_stage(
        {"wind": 1},
        "https://example.org",
        failed,
        lambda term, endpoint: {"candidates": [candidate("urn:wind", "wind")]},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    result = _assessment(report, "./analysis.json")
    assert result["fields"][0]["search"] == {"status": "partial", "candidateCount": 1}
    assert result["fields"][0]["mapping"]["status"] == "notEvaluated"
    assert result["metrics"] == {}
    assert result["process"]["phases"][0]["status"] == "failed"
    assert result["process"]["phases"][1]["status"] == "complete"


def test_repeated_field_query_records_run_cache():
    report = core.analyze_two_stage(
        {"inside": {"temperature": 1}, "outside": {"temperature": 2}},
        "https://example.org",
        lambda term: {"candidates": [candidate("urn:temp", "temperature")]},
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    result = _assessment(report, "./analysis.json")
    entries = result["process"]["phases"][0]["fieldResults"]
    assert entries[1]["searches"][0]["resultSource"] == "cache"


def test_cli_offline_miss_report_without_product(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n"
        "    base_url: https://example.org\n    sparql_url: https://example.org/sparql\n"
    )
    Path("payload.json").write_text('{"wind":42}')
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--offline",
                "--cache-workspace",
                ".",
                "--output",
                "report.json",
            ]
        )
        == 1
    )
    report = json.loads(Path("report.json").read_text())
    assert report["artifact"]["reference"] == "report.semantics.json"
    assert (
        json.loads(Path("report.semantics.json").read_text())["kind"]
        == "payload_semantic_mappings"
    )
    assert not Path("analysis.json").exists()
    assert report["fields"][0]["search"] == {"status": "notSearched"}
    assert report["fields"][0]["mapping"]["status"] == "notEvaluated"
    assert report["metrics"] == {}
    assert all(p["status"] == "notRun" for p in report["process"]["phases"])


def test_time_limit_marks_unsearched_fields_and_phases(monkeypatch):
    ticks = iter([0, 0, 61])
    monkeypatch.setattr(core.time, "monotonic", lambda: next(ticks))
    report = core.analyze_two_stage(
        {"wind": 1, "pressure": 2},
        "https://example.org",
        lambda term: {"candidates": [candidate("urn:wind", "wind")]},
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
        search_time_limit=60,
    )
    report["exact_service"] = "https://example.org/sparql"
    result = _assessment(report, "./analysis.json")
    phases = {p["id"]: p for p in result["process"]["phases"]}
    exact = phases["direct-exact"]
    assert exact["status"] == "partial"
    assert exact["error"]["code"] == "search_time_limit_reached"
    missing = next(f for f in exact["fieldResults"] if f["path"] == "/pressure")
    assert missing["status"] == "notRun"
    assert missing["error"]["code"] == "search_time_limit_reached"
    assert missing["searches"][0]["status"] == "notRun"
    assert "candidateCount" not in missing["searches"][0]
    broad = phases["direct-broad"]
    assert broad["status"] == "notRun"
    assert broad["error"]["code"] == "search_time_limit_reached"
    assert result["fields"][1]["search"] == {"status": "notSearched"}


def test_configurable_time_limit_allows_later_search(monkeypatch):
    ticks = iter([0, 0, 61])
    monkeypatch.setattr(core.time, "monotonic", lambda: next(ticks))
    seen = []

    def search(term, endpoint):
        seen.append(term)
        return {"candidates": []}

    result = core.analyze_payload(
        {"wind": 1, "pressure": 2}, "https://example.org", search, search_time_limit=120
    )
    assert seen == ["wind", "pressure"]
    assert result["partial"] is False


def test_invalid_search_time_limit_is_rejected():
    import pytest

    with pytest.raises(ValueError, match="positive"):
        core.analyze_payload({"wind": 1}, "https://example.org", search_time_limit=0)


def test_single_stage_time_limit_records_skipped_field(monkeypatch):
    ticks = iter([0, 61])
    monkeypatch.setattr(core.time, "monotonic", lambda: next(ticks))
    report = core.analyze_payload(
        {"wind": 1}, "https://example.org", record_trace=True, search_time_limit=60
    )
    output = _assessment(report, "./analysis.json")
    phase = output["process"]["phases"][0]
    assert phase["kind"] == "broadSearch"
    assert phase["status"] == "notRun"
    assert phase["error"]["code"] == "search_time_limit_reached"
    assert phase["fieldResults"][0]["error"]["code"] == "search_time_limit_reached"
    assert output["fields"][0]["search"]["status"] == "notSearched"
    assert output["metrics"] == {}


def test_export_does_not_propose_partially_searched_candidate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_two_stage(
        {"wind": 1},
        "https://example.org",
        lambda term: {"candidates": [candidate("urn:wind", "wind")], "truncated": True},
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    document, _ = core.export_semantics(report, inline=True)
    assert document["mappings"] == []
    Path("report.semantics.json").write_text(json.dumps(document))
    profile = _assessment(report, "report.semantics.json")
    assert profile["fields"][0]["mapping"]["status"] == "notEvaluated"
    Path("report.json").write_text(json.dumps(profile))
    assert (
        main(
            [
                "semantics",
                "export",
                "--report",
                "report.json",
                "--placement",
                "inline",
                "--snippet",
                "out.json",
            ]
        )
        == 0
    )
    artifact = json.loads(
        json.loads(Path("out.json").read_text())["product"]["semantics"]["payloads"][
            "default"
        ]["spec"]
    )
    assert artifact[0]["source_term"] == "wind"
    assert artifact[0]["url"] is None


def test_explicit_review_decision_uses_reported_candidate(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_two_stage(
        {"wind": 1},
        "https://example.org",
        lambda term: {
            "candidates": [candidate("urn:a", "wind"), candidate("urn:b", "wind")]
        },
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    document, _ = core.export_semantics(report, inline=True)
    assert document["mappings"] == []
    Path("report.semantics.json").write_text(json.dumps(document))
    profile = _assessment(report, "report.semantics.json")
    Path("report.json").write_text(json.dumps(profile))
    Path("decisions.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "decisions": [
                    {"structural_path": "/wind", "decision": "accept", "uri": "urn:b"}
                ],
            }
        )
    )
    assert (
        main(
            [
                "semantics",
                "export",
                "--report",
                "report.json",
                "--decisions",
                "decisions.json",
                "--placement",
                "inline",
                "--snippet",
                "out.json",
            ]
        )
        == 0
    )
    result = json.loads(
        json.loads(Path("out.json").read_text())["product"]["semantics"]["payloads"][
            "default"
        ]["spec"]
    )
    assert result[0]["url"] == "urn:b"
    assert result[0]["confidence"] is None
    assert profile["fields"][0]["candidates"][1]["evidence"][0]["label"] == "wind"


def test_export_rejects_new_array_mapping_without_observed_pointer(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_two_stage(
        [{"wind": 1}],
        "https://example.org",
        lambda term: {
            "candidates": [candidate("urn:a", "wind"), candidate("urn:b", "wind")]
        },
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    document, _ = core.export_semantics(report, inline=True)
    Path("report.semantics.json").write_text(json.dumps(document))
    profile = _assessment(report, "report.semantics.json")
    Path("report.json").write_text(json.dumps(profile))
    Path("decisions.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "decisions": [
                    {"structural_path": "/*/wind", "decision": "accept", "uri": "urn:b"}
                ],
            }
        )
    )
    assert (
        main(
            [
                "semantics",
                "export",
                "--report",
                "report.json",
                "--decisions",
                "decisions.json",
                "--placement",
                "inline",
                "--snippet",
                "out.json",
            ]
        )
        == 1
    )
    assert not Path("out.json").exists()


def test_export_without_decisions_preserves_semantic_document(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_two_stage(
        {"wind": 1},
        "https://example.org",
        lambda term: {"candidates": [candidate("urn:wind", "wind")]},
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    document, _ = core.export_semantics(report, inline=True)
    Path("report.semantics.json").write_text(json.dumps(document))
    profile = assessment.build_assessment(report, "report.semantics.json", document)
    Path("report.json").write_text(json.dumps(profile))
    assert (
        main(
            [
                "semantics",
                "export",
                "--report",
                "report.json",
                "--json-layout",
                "detailed",
                "--placement",
                "inline",
                "--snippet",
                "out.json",
            ]
        )
        == 0
    )
    result = json.loads(
        json.loads(Path("out.json").read_text())["product"]["semantics"]["payloads"][
            "default"
        ]["spec"]
    )
    assert result == document


def test_invalid_or_duplicate_review_decisions_do_not_write_output(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_two_stage(
        {"wind": 1},
        "https://example.org",
        lambda term: {
            "candidates": [candidate("urn:a", "wind"), candidate("urn:b", "wind")]
        },
        lambda term, endpoint: {"candidates": []},
        record_trace=True,
    )
    report["exact_service"] = "https://example.org/sparql"
    document, _ = core.export_semantics(report, inline=True)
    Path("report.semantics.json").write_text(json.dumps(document))
    Path("report.json").write_text(
        json.dumps(
            assessment.build_assessment(report, "report.semantics.json", document)
        )
    )
    for decisions in (
        [{"structural_path": "/wind", "decision": "accept", "uri": "urn:unknown"}],
        [
            {"structural_path": "/wind", "decision": "reject"},
            {"structural_path": "/wind", "decision": "unresolved"},
        ],
    ):
        Path("decisions.json").write_text(
            json.dumps({"version": "1.0", "decisions": decisions})
        )
        assert (
            main(
                [
                    "semantics",
                    "export",
                    "--report",
                    "report.json",
                    "--decisions",
                    "decisions.json",
                    "--placement",
                    "inline",
                    "--snippet",
                    "out.json",
                ]
            )
            == 1
        )
        assert not Path("out.json").exists()


def test_unlimited_search_processes_fields_without_deadline(monkeypatch):
    def fail_if_called():
        raise AssertionError("Unlimited searches should not evaluate a deadline")

    monkeypatch.setattr(core.time, "monotonic", fail_if_called)
    seen = []

    def search(term, endpoint):
        seen.append(term)
        return {"candidates": []}

    result = core.analyze_payload({"a": 1, "b": 2}, "https://example.test", search)
    assert seen == ["a", "b"]
    assert result["partial"] is False


def test_inline_description_explains_payload_and_distinguishes_vocabulary():
    report = core.analyze_payload(
        {"windSpeed": 10, "unmapped": 1},
        "https://example.org",
        search=lambda term, endpoint: {
            "candidates": (
                [candidate("urn:wind", "wind speed")]
                if term.lower() == "wind speed"
                else []
            )
        },
    )
    payload_schema = {
        "properties": {
            "windSpeed": {"description": "Hourly mean in m/s."},
            "unmapped": {"description": "Internal counter."},
        }
    }
    document, snippet = core.export_semantics(
        report, inline=True, payload_schema=payload_schema
    )
    text = snippet["product"]["semantics"]["payloads"]["default"]["description"]
    fields = {f["payload_field"]: f for f in document["fields"]}
    assert fields["windSpeed"]["matched_concept"]["label"] == "wind speed"
    assert (
        fields["windSpeed"]["matched_concept"]["vocabulary_definitions"][0][
            "definition"
        ]
        == "Vocabulary definition"
    )
    assert fields["unmapped"]["payload_description"] == "Internal counter."
    assert fields["unmapped"]["matched_concept"] is None
    assert "windSpeed (/windSpeed)" in text and "Hourly mean in m/s." in text
    assert "Proposed concept: wind speed (urn:wind)" in text
    assert "Vocabulary definition: Vocabulary definition" in text
    assert "Internal counter." in text and "Vocabulary match: unresolved" in text


def test_reader_json_adds_paths_only_for_repeated_names():
    fields = [
        {
            "payload_field": name,
            "payload_path": path,
            "payload_description": desc,
            "matched_concept": concept,
        }
        for name, path, desc, concept in [
            ("status", "/order/status", "Order state.", None),
            (
                "year",
                "/year",
                "Calendar year.",
                {"label": "year", "uri": "urn:year", "vocabulary_definitions": []},
            ),
            ("status", "/billing/status", "Billing state.", None),
        ]
    ]
    rows = core.field_meanings({"fields": fields}, {"fields": []})
    keys = ["source_term", "found_semantic_term", "description", "url", "confidence"]
    assert [list(row) for row in rows] == [
        keys + ["source_path"],
        keys,
        keys + ["source_path"],
    ]
    assert rows[0]["source_path"] == "/order/status"
    assert rows[2]["source_path"] == "/billing/status"
    assert rows[0]["url"] is rows[0]["found_semantic_term"] is None
    assert rows[1] == dict(
        zip(keys, ["year", "year", "Calendar year.", "urn:year", None])
    )


def test_reader_confidence_belongs_to_selected_field_and_concept():
    fields = [
        {
            "payload_field": "status",
            "payload_path": path,
            "payload_description": "Status of this record.",
            "matched_concept": {"label": "status", "uri": "urn:a"},
        }
        for path in ["/billing/status", "/order/status"]
    ]
    scale = {"minimum": 0, "maximum": 100}
    lexical = {"kind": "lexicalSimilarity", "value": 100, "scale": scale}
    model = {"kind": "modelEstimate", "value": 0, "scale": scale}
    report = {
        "fields": [
            {
                "path": "/billing/status",
                "candidates": [
                    {"conceptUri": "urn:a", "scores": [lexical]},
                    {"conceptUri": "urn:b", "scores": [dict(model, value=89)]},
                ],
            },
            {
                "path": "/order/status",
                "candidates": [
                    {"conceptUri": "urn:a", "scores": [lexical, model]},
                ],
            },
        ]
    }
    rows = core.field_meanings({"fields": fields}, report)
    assert [(row["source_path"], row["confidence"]) for row in rows] == [
        ("/billing/status", None),
        ("/order/status", 0),
    ]
