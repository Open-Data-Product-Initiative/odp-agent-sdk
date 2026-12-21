"""Confidence methods use original field names and remain lexical scores."""

import pytest
import sys
from types import SimpleNamespace

from open_data_products_semantics import core
from open_data_products_semantics.assessment import build_assessment
from open_data_products.cli import main


@pytest.mark.parametrize(
    "method,term,label,expected",
    [
        ("exact", "Wind Speed", "wind speed", 100),
        ("exact", "wind", "wind speed", 0),
        ("normalized-levenshtein", "kitten", "sitting", 57),
    ],
)
def test_known_similarity_examples(method, term, label, expected):
    score = core._match_assessment(term, [{"label": label}], method)
    assert score["label_similarity"] == expected
    assert score["semantic_confidence"] is None


@pytest.mark.usefixtures("professional_semantics")
@pytest.mark.parametrize(
    "method", ["exact", "normalized-levenshtein", "jaro-winkler", "jaccard"]
)
def test_profile_report_and_llm_search_use_original_field_name(method, monkeypatch):
    from professional_semantics import workflow

    fake = SimpleNamespace(
        get_llm_workflow=lambda: workflow,
        get_scorer=lambda name: lambda left, right: 100 if left == right else 25,
        clear_authorization=lambda: None,
        _authorize=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "professional_semantics", fake)

    def exact(term):
        label = {
            "wind speed": "wind speed",
            "outdoor temperature": "outdoor temperature",
        }.get(term)
        evidence = [{"label": label, "match_type": "exact"}] if label else []
        return {
            "candidates": (
                [
                    {
                        "uri": "urn:" + term.replace(" ", "-"),
                        "evidence": evidence,
                        "match_assessment": core._match_assessment(
                            term, evidence, method
                        ),
                    }
                ]
                if label
                else []
            ),
            "truncated": False,
        }

    def suggest(fields, context):
        return {"/temp_out": {"status": "suggested", "terms": ["outdoor temperature"]}}

    def review(fields, context):
        return {
            f["structural_path"]: {
                "status": "suggested",
                "candidate_uri": f["candidates"][0]["uri"],
                "confidence": 85,
                "reason": "field context",
            }
            for f in fields
        }

    report = core.analyze_two_stage(
        {"wind_speed": 1, "temp_out": 2},
        "https://example.test",
        exact,
        lambda term, endpoint: {"candidates": [], "truncated": False},
        review,
        "weather",
        suggest=suggest,
        record_trace=True,
        match_method=method,
    )
    artifact = core._semantic_document(report)
    result = build_assessment(report, "semantics.json", artifact)
    mappings = {m["structural_path"]: m for m in artifact["mappings"]}
    assert artifact["confidenceMethod"] == result["confidenceMethod"] == method
    assert mappings["/wind_speed"]["confidence"] == 100
    expected = core._match_assessment(
        "temp out", [{"label": "outdoor temperature"}], method
    )["label_similarity"]
    assert mappings["/temp_out"]["confidence"] == expected
    field = next(f for f in result["fields"] if f["path"] == "/temp_out")
    assert field["mapping"]["confidence"] == expected
    assert field["candidates"][0]["confidence"] == expected
    assert field["candidates"][0]["scores"][0]["value"] == 100


def test_cli_accepts_four_methods():
    from open_data_products._semantics_cli import _METHODS

    assert set(_METHODS) == {
        "exact",
        "normalized-levenshtein",
        "jaro-winkler",
        "jaccard",
    }


@pytest.mark.parametrize("method", ["jaro-winkler", "jaccard"])
def test_missing_professional_extension_fails_before_network(
    method, monkeypatch, capsys
):
    monkeypatch.setitem(sys.modules, "professional_semantics", None)
    assert main(["semantics", "search", "--term", "wind", "--method", method]) == 1
    assert "requires the professional-semantics extension" in capsys.readouterr().err


def test_denied_professional_method_fails_before_network(monkeypatch, capsys):
    from open_data_products import IntegrationError

    def denied(method):
        raise IntegrationError("denied")

    fake = SimpleNamespace(get_scorer=denied, clear_authorization=lambda: None)
    monkeypatch.setitem(sys.modules, "professional_semantics", fake)
    assert main(["semantics", "search", "--term", "wind", "--method", "jaccard"]) == 1
    assert "denied" in capsys.readouterr().err
