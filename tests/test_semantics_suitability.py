"""Structured candidate suitability and safe alternative-search behavior."""

import json

import pytest

assess_fields = pytest.importorskip("professional_semantics.llm").assess_fields
workflow = pytest.importorskip("professional_semantics.workflow")
core = pytest.importorskip("open_data_products_semantics.core")
build_assessment = pytest.importorskip(
    "open_data_products_semantics.assessment"
).build_assessment

pytestmark = pytest.mark.usefixtures("professional_semantics")


def _candidate(uri, label, definition):
    return {
        "uri": uri,
        "evidence": [
            {
                "label": label,
                "definition": definition,
                "graph": "urn:vocabulary",
                "match_type": "exact",
            }
        ],
    }


def _answer(suitability, relation, candidate="C1", confidence=None, reason="reason"):
    return json.dumps(
        {
            "assessments": [
                {
                    "field_id": "F1",
                    "suitability": suitability,
                    "relation": relation,
                    "candidate_id": candidate,
                    "confidence": confidence,
                    "reason": reason,
                }
            ]
        }
    )


def _field():
    return {
        "structural_path": "/current",
        "query": "current",
        "types": ["number"],
        "candidates": [
            _candidate(
                "urn:telluric",
                "telluric currents",
                "Electric current in the ground or sea.",
            )
        ],
    }


@pytest.mark.parametrize(
    "status,relation",
    [
        ("related_but_unsuitable", "candidate_narrower"),
        ("related_but_unsuitable", "candidate_broader"),
        ("uncertain", "unknown"),
    ],
)
def test_rejected_candidate_is_evidence_not_a_mapping(status, relation):
    result = assess_fields(
        [_field()],
        "Site electricity meter",
        lambda *_: _answer(status, relation),
        "test",
    )["/current"]
    assert result["status"] == status
    assert result["candidate_uri"] is None
    assert result["related_candidate_uri"] == "urn:telluric"
    assert result["confidence"] is None


def test_contradictory_suitable_and_narrower_cannot_propose_a_match():
    result = assess_fields(
        [_field()],
        "Site electricity meter",
        lambda *_: _answer("suitable", "candidate_narrower", confidence=95),
        "test",
    )["/current"]
    assert result["status"] == "uncertain"
    assert result["candidate_uri"] is None
    assert result["related_candidate_uri"] == "urn:telluric"


def test_missing_or_invalid_classification_fails_closed():
    response = json.dumps(
        {
            "assessments": [
                {
                    "field_id": "F1",
                    "candidate_id": "C1",
                    "confidence": 99,
                    "reason": "weak",
                }
            ]
        }
    )
    assert (
        assess_fields(
            [_field()], "Site electricity meter", lambda *_: response, "test"
        )["/current"]["status"]
        == "failed"
    )


def test_overly_specific_current_triggers_expansion_and_selects_electric_current():
    calls = []

    def exact(term):
        calls.append(("exact", term))
        return {
            "candidates": (
                [
                    _candidate(
                        "urn:electric", "electric current", "Flow of electric charge."
                    )
                ]
                if term == "electric current"
                else []
            ),
            "truncated": False,
        }

    def broad(term, endpoint):
        calls.append(("broad", term))
        return {
            "candidates": [
                _candidate(
                    "urn:telluric",
                    "telluric currents",
                    "Electric current in the ground or sea.",
                )
            ],
            "truncated": False,
        }

    def review(fields, context):
        def model(prompt, model):
            data = json.loads(prompt.split("DATA:\n", 1)[1])
            candidates = data["fields"][0]["candidates"]
            if any(c["label"] == "electric current" for c in candidates):
                cid = next(
                    c["id"] for c in candidates if c["label"] == "electric current"
                )
                return _answer(
                    "suitable",
                    "equivalent",
                    cid,
                    85,
                    "Matches electric current at the meter",
                )
            return _answer(
                "related_but_unsuitable",
                "candidate_narrower",
                "C1",
                None,
                "Ground current is too specific",
            )

        return assess_fields(fields, context, model, "test")

    def suggest(fields, context):
        assert fields[0]["llm_assessment"]["status"] == "related_but_unsuitable"
        return {"/current": {"status": "suggested", "terms": ["electric current"]}}

    report = core.analyze_two_stage(
        {"current": 4.2},
        "https://example.test",
        exact,
        broad,
        review,
        "Electricity meter",
        suggest=suggest,
        record_trace=True,
    )
    field = report["fields"][0]
    assert field["initial_llm_assessment"]["status"] == "related_but_unsuitable"
    assert field["llm_assessment"]["candidate_uri"] == "urn:electric"
    assert ("exact", "electric current") in calls
    artifact = core._semantic_document(report)
    assert artifact["mappings"][0]["concept_uri"] == "urn:electric"
    assessment = build_assessment(report, "semantics.json", artifact)
    phase = next(
        p for p in assessment["process"]["phases"] if p["id"] == "initial-assessment"
    )
    entry = phase["fieldResults"][0]
    assert entry["outcome"]["status"] == "unresolved"
    assert entry["suitability"] == "related_but_unsuitable"
    assert entry["semanticRelation"] == "candidate_narrower"
    assert entry["relatedCandidateUri"] == "urn:telluric"
    selected = next(
        candidate
        for candidate in assessment["fields"][0]["candidates"]
        if candidate["conceptUri"] == "urn:electric"
    )
    assert any(
        score["method"] == "urn:odp-sdk:semantics:llm-candidate-review-v2"
        for score in selected["scores"]
    )


def test_single_exact_label_is_reviewed_when_product_context_is_supplied():
    calls = []

    def review(fields, context):
        calls.extend(field["structural_path"] for field in fields)
        return {
            "/bar": {
                "status": "uncertain",
                "candidate_uri": None,
                "reason": "Exact word has another meaning",
            }
        }

    report = core.analyze_two_stage(
        {"bar": 1},
        "https://example.test",
        lambda _: {
            "candidates": [_candidate("urn:venue", "bar", "A drinking establishment.")],
            "truncated": False,
        },
        lambda *_: {"candidates": []},
        review,
        "A weather station",
        record_trace=True,
    )
    assert calls == ["/bar"]
    assert core._semantic_document(report)["mappings"] == []


@pytest.mark.parametrize(
    "status,relation",
    [("related_but_unsuitable", "candidate_narrower"), ("uncertain", "unknown")],
)
def test_unresolved_when_no_better_candidate_is_found(status, relation):
    def exact(term):
        return {"candidates": [], "truncated": False}

    def broad(term, endpoint):
        return {
            "candidates": (
                [
                    _candidate(
                        "urn:telluric",
                        "telluric currents",
                        "Electric current in the ground or sea.",
                    )
                ]
                if term == "current"
                else []
            ),
            "truncated": False,
        }

    def review(fields, context):
        return assess_fields(
            fields,
            context,
            lambda *_: _answer(
                status, relation, "C1", None, "Not a justified meter match"
            ),
            "test",
        )

    def suggest(fields, context):
        return {"/current": {"status": "suggested", "terms": ["electric current"]}}

    report = core.analyze_two_stage(
        {"current": 4.2},
        "https://example.test",
        exact,
        broad,
        review,
        "Electricity meter",
        suggest=suggest,
        record_trace=True,
    )
    artifact = core._semantic_document(report)
    assert artifact["mappings"] == []
    assessment = build_assessment(report, "semantics.json", artifact)
    field = assessment["fields"][0]
    assert field["mapping"]["status"] == "unresolved"
    phase = next(
        p for p in assessment["process"]["phases"] if p["id"] == "initial-assessment"
    )
    assert phase["fieldResults"][0]["relatedCandidateUri"] == "urn:telluric"
    assert phase["fieldResults"][0]["suitability"] == status


@pytest.mark.parametrize(
    "name,context",
    [
        (
            "energy",
            "A site electricity meter records energy, voltage, power and electric current.",
        ),
        (
            "transport",
            "Vehicle telemetry describes movement, geographical coordinates and fuel consumption.",
        ),
    ],
)
def test_synthetic_payloads_follow_complete_suitability_workflow(name, context):
    from pathlib import Path
    from professional_semantics.llm import suggest_search_terms

    path = (
        Path(__file__).resolve().parents[1]
        / "benchmarks"
        / "semantics"
        / "payloads"
        / (name + ".json")
    )
    payload = json.loads(path.read_text())
    prompts = []
    searches = []

    def exact(term):
        searches.append(term)
        if name == "energy" and term == "current":
            return {"candidates": [], "truncated": False}
        return {
            "candidates": [
                _candidate(
                    "urn:test:" + term.replace(" ", "-"),
                    term,
                    "Synthetic vocabulary concept",
                )
            ],
            "truncated": False,
        }

    def broad(term, endpoint):
        if name == "energy" and term == "current":
            return {
                "candidates": [
                    _candidate(
                        "urn:telluric",
                        "telluric currents",
                        "Electric current in the ground or sea.",
                    )
                ],
                "truncated": False,
            }
        return {"candidates": [], "truncated": False}

    def generate(prompt, model):
        prompts.append(prompt)
        data = json.loads(prompt.split("DATA:\n", 1)[1])
        if "Suggest up to two" in prompt:
            return json.dumps(
                {
                    "suggestions": [
                        {
                            "field_id": f["field_id"],
                            "terms": (
                                ["electric current"] if f["query"] == "current" else []
                            ),
                        }
                        for f in data["fields"]
                    ]
                }
            )
        answers = []
        for f in data["fields"]:
            candidate = f["candidates"][0]
            narrow = candidate["label"] == "telluric currents"
            answers.append(
                {
                    "field_id": f["field_id"],
                    "suitability": "related_but_unsuitable" if narrow else "suitable",
                    "relation": "candidate_narrower" if narrow else "equivalent",
                    "candidate_id": candidate["id"],
                    "confidence": None if narrow else 80,
                    "reason": "Too specific" if narrow else "Matches the field",
                }
            )
        return json.dumps({"assessments": answers})

    def review(fields, model_context):
        return assess_fields(fields, model_context, generate, "controlled-model")

    def suggest(fields, model_context):
        return suggest_search_terms(fields, model_context, generate, "controlled-model")

    report = core.analyze_two_stage(
        payload,
        "https://example.test",
        exact,
        broad,
        review,
        context,
        suggest=suggest,
        record_trace=True,
    )
    artifact = core._semantic_document(report)
    assessment = build_assessment(report, "semantics.json", artifact)
    assert len(assessment["fields"]) == len(payload) == 6
    assert all(
        field["mapping"]["status"] == "proposed" for field in assessment["fields"]
    )
    if name == "energy":
        current = next(
            field for field in assessment["fields"] if field["path"] == "/current"
        )
        assert current["mapping"]["conceptUri"] == "urn:test:electric-current"
        assert "electric current" in searches
        initial = next(
            p
            for p in assessment["process"]["phases"]
            if p["id"] == "initial-assessment"
        )
        evidence = next(f for f in initial["fieldResults"] if f["path"] == "/current")
        assert evidence["relatedCandidateUri"] == "urn:telluric"
        assert evidence["semanticRelation"] == "candidate_narrower"
        assert all("120.5" not in prompt for prompt in prompts)


def test_single_exact_without_product_context_preserves_existing_fast_path():
    def review(fields, context):
        pytest.fail("the context-free single exact fast path should not call review")

    report = core.analyze_two_stage(
        {"temperature": 1},
        "https://example.test",
        lambda _: {
            "candidates": [
                _candidate("urn:temperature", "temperature", "Temperature.")
            ],
            "truncated": False,
        },
        lambda *_: {"candidates": []},
        review,
        None,
        record_trace=True,
    )
    assert (
        core._semantic_document(report)["mappings"][0]["concept_uri"]
        == "urn:temperature"
    )
