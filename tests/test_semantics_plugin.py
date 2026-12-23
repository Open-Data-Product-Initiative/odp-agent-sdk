"""Semantics extension workflows and connection isolation."""

import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "semantics"))
from open_data_products_semantics import core
from open_data_products_semantics.cli import run
from open_data_products.integrations.config import (
    ConfigurationError,
    load_integration_config,
)
from open_data_products.cli import main


def _product_fixture(name, description=None):
    source = Path(__file__).resolve().parent / "fixtures" / "odps_v43_profiles.yaml"
    product = yaml.safe_load(source.read_text())
    product["version"] = "4.3"
    product["schema"] = "https://example.org/odps/4.3/schema/odps.yaml"
    product["product"]["details"]["en"]["name"] = name
    if description:
        product["product"]["details"]["en"]["description"] = description
    return yaml.safe_dump(product, sort_keys=False)


class Response:
    def __init__(self, rows):
        self.data = json.dumps(rows).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.data[:limit]


def test_search_preserves_graph_evidence_and_sends_only_term(monkeypatch):
    requests = []

    class Opener:
        def open(self, request, timeout):
            requests.append(request.full_url)
            return Response(
                [
                    {"uri": "urn:a", "label": "wheat", "graph": "g1", "score": 5},
                    {"uri": "urn:a", "label": "wheat", "graph": "g2"},
                    {"uri": "urn:b", "label": "wheat", "graph": "g1"},
                ]
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    result = core.search_concepts("wheat", "https://example.test")
    assert parse_qs(urlsplit(requests[0]).query) == {"term": ["wheat"]}
    assert len(result["candidates"]) == 2
    assert [e["graph"] for e in result["candidates"][0]["evidence"]] == ["g1", "g2"]
    assert result["candidates"][0]["evidence"][0]["definition"] is None


def test_analyze_nested_arrays_redacts_values_and_keeps_uncertainty():
    queries = []

    def search(term, endpoint):
        queries.append(term)
        if term == "bad":
            raise ValueError("failed")
        return {
            "candidates": (
                [{"uri": "urn:wheat", "evidence": [{"label": "wheat", "graph": "g"}]}]
                if term == "wheat"
                else []
            ),
            "truncated": False,
        }

    payload = {
        "items": [{"wheat": "secret", "bad": 7}, {"wheat": None, "a/b": True}],
        "tags": ["private", 3],
        "empty": [],
        "star*": 4,
    }
    result = core.analyze_payload(payload, "https://example.test", search=search)
    fields = {f["structural_path"]: f for f in result["fields"]}
    assert fields["/items/*/wheat"]["pointer"] == "/items/0/wheat"
    assert set(fields["/items/*/wheat"]["types"]) == {"string", "null"}
    assert fields["/items/*/a~1b"]["status"] == "no_candidates"
    assert fields["/items/*/bad"]["status"] == "search_failed"
    assert fields["/tags"]["array_element_types"] == ["string", "integer"]
    assert "/star~2" in fields
    assert result["partial"] and result["containers"][0]["status"] == "not_assessed"
    assert "secret" not in json.dumps(result) and "private" not in json.dumps(result)
    assert "secret" not in queries and "/items/0/wheat" not in queries


def test_export_requires_explicit_matching_review_and_validates_draft():
    report = core.analyze_payload(
        {"wheat": "secret", "id": 1},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [{"uri": "urn:" + term, "evidence": [{"label": term}]}]
        },
    )
    decisions = {
        "version": "1.0",
        "decisions": [
            {"structural_path": "/wheat", "decision": "accept", "uri": "urn:wheat"}
        ],
    }
    artifact, snippet = core.export_semantics(report, decisions, "payload.json")
    assert artifact["mappings"][0]["concept_uri"] == "urn:wheat"
    assert artifact["unresolved_paths"] == ["/id"]
    assert snippet["product"]["semantics"]["payloads"]["default"] == {
        "$ref": "payload.json"
    }
    assert snippet["product"]["semantics"]["sources"] == [{
        "id": "vocabularySearch", "type": "vocabulary-service",
        "name": "Vocabulary search API", "apiURL": "https://example.test/search",
    }]
    decisions["decisions"][0]["uri"] = "urn:unrelated"
    with pytest.raises(ValueError, match="reported candidate"):
        core.export_semantics(report, decisions, "payload.json")


def test_duplicate_keys_and_scalar_root_rejected(tmp_path):
    file = tmp_path / "payload.json"
    file.write_text('{"a": 1, "a": 2}')
    with pytest.raises(ValueError, match="duplicate"):
        core.load_json(file)
    with pytest.raises(ValueError, match="root"):
        core.analyze_payload(7, "https://example.test")


def test_semantics_connections_coexist_and_restrict_http(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "semantics": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                    },
                    "metadata": {
                        "platform": "openmetadata",
                        "base_url": "https://example.test",
                        "auth": {
                            "type": "bearer_token",
                            "token": {"source": "env", "name": "TOKEN"},
                        },
                    },
                },
            }
        )
    )
    config = load_integration_config(path)
    assert config.select("semantics").token_source == "none"
    assert config.select("metadata").platform == "openmetadata"
    data = yaml.safe_load(path.read_text())
    data["connections"]["semantics"]["base_url"] = "http://example.test"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigurationError):
        load_integration_config(path)


def test_cli_end_to_end_export_and_overwrite(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n"
    )
    Path("sample.json").write_text('{"wheat": "private"}')
    monkeypatch.setattr(
        core.urllib.request,
        "build_opener",
        lambda *args: type(
            "O",
            (),
            {
                "open": lambda self, request, timeout: Response(
                    [{"uri": "urn:wheat", "label": "wheat"}]
                )
            },
        )(),
    )
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "sample.json",
                "--output",
                "report.json",
            ]
        )
        == 0
    )
    Path("decisions.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "decisions": [
                    {
                        "structural_path": "/wheat",
                        "decision": "accept",
                        "uri": "urn:wheat",
                    }
                ],
            }
        )
    )
    args = [
        "semantics",
        "export",
        "--report",
        "report.json",
        "--decisions",
        "decisions.json",
        "--artifact",
        "artifact.json",
        "--snippet",
        "snippet.yaml",
    ]
    assert main(args) == 0
    assert (
        yaml.safe_load(Path("snippet.yaml").read_text())["product"]["semantics"][
            "payloads"
        ]["default"]["$ref"]
        == "artifact.json"
    )
    assert (
        json.loads(Path("artifact.json").read_text())[0]["url"]
        == "urn:wheat"
    )
    assert main(args) == 1


def test_semantics_setup_creates_profile_without_touching_existing(
    tmp_path, monkeypatch
):
    from open_data_products_semantics.setup import configure

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  existing:\n    platform: jira_cloud\n"
    )
    answers = iter(
        [
            "semantics",
            "https://example.test",
            "",
            "https://example.test/sparql",
            "",
            "90",
            "1200",
            "2",
            "yes",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert configure() == 0
    root = yaml.safe_load(Path("connections.yaml").read_text())
    assert root["connections"]["existing"]["platform"] == "jira_cloud"
    assert "semantics" not in root["connections"]
    from open_data_products.plugins import open_workspace
    from open_data_products_semantics.connections import select_profile

    profile = select_profile(open_workspace(tmp_path), "connections.yaml")
    assert profile.base_url == "https://example.test"
    assert profile.sparql_url == "https://example.test/sparql"
    assert profile.token_env == "SEMANTICS_API_TOKEN"
    assert profile.token_required is False
    assert profile.timeout_seconds == 90
    assert profile.search_time_limit_seconds == 1200
    assert profile.retry_delay_seconds == 2


def test_semantics_setup_keeps_compatibility_with_older_sdk():
    script = """
import builtins
import open_data_products._config_setup as legacy

sentinel = object()
legacy._read = sentinel
original_import = builtins.__import__
def import_without_configuration(name, *args, **kwargs):
    if name == 'open_data_products.configuration':
        raise ModuleNotFoundError(name=name)
    return original_import(name, *args, **kwargs)
builtins.__import__ = import_without_configuration
from open_data_products_semantics import setup
assert setup._read is sentinel
"""
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, "
            + repr(str(root / "plugins" / "semantics"))
            + ");\n"
            + script,
        ],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_search_token_resolved_only_when_requested(tmp_path, monkeypatch):
    from open_data_products_semantics.cli import run
    from argparse import Namespace

    path = tmp_path / "connections.yaml"
    path.write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    auth:\n      type: bearer_token\n      token:\n        source: env\n        name: TEST_SEMANTICS_TOKEN\n"
    )
    monkeypatch.setenv("TEST_SEMANTICS_TOKEN", "private-token")
    headers = []

    class Opener:
        def open(self, request, timeout):
            headers.append(dict(request.header_items()))
            return Response([])

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    args = Namespace(
        semantics_action="search",
        config=str(path),
        connection="semantics",
        term="wheat",
        match_method="normalized-levenshtein",
        output=None,
        json=True,
    )
    assert run(args) == 0
    assert headers[0]["Authorization"] == "Bearer private-token"


def test_missing_plugin_has_install_guidance(monkeypatch, capsys):
    from open_data_products import _semantics_cli

    def missing(name):
        raise ModuleNotFoundError(name="open_data_products_semantics")

    monkeypatch.setattr(_semantics_cli.importlib, "import_module", missing)
    assert main(["semantics", "search", "--term", "wheat"]) == 1
    assert "pip install ./plugins/semantics" in capsys.readouterr().err


def test_match_score_is_lexical_not_semantic(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            return Response(
                [
                    {
                        "uri": "urn:a",
                        "label": "WHEAT",
                        "match_type": "exact",
                        "score": 999,
                    },
                    {
                        "uri": "urn:b",
                        "label": "wheat flour",
                        "match_type": "starts_with",
                        "score": 2000,
                    },
                    {
                        "uri": "urn:c",
                        "label": "wheat",
                        "match_type": "exact",
                        "score": 1,
                    },
                ]
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    candidates = core.search_concepts("wheat", "https://example.test")["candidates"]
    exact, partial, ambiguous = [item["match_assessment"] for item in candidates]
    assert exact["label_similarity"] == ambiguous["label_similarity"] == 100
    assert partial["label_similarity"] == 45
    assert exact["semantic_confidence"] is None
    assert exact["semantic_confidence_status"] == "not_assessed"
    assert exact["method"] == "normalized-levenshtein-similarity-v1"


def test_selectable_exact_method(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            return Response(
                [
                    {"uri": "urn:1", "label": "wheat"},
                    {"uri": "urn:2", "label": "wheat flour"},
                ]
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    result = core.search_concepts("wheat", "https://example.test", match_method="exact")
    assert [
        item["match_assessment"]["label_similarity"] for item in result["candidates"]
    ] == [100, 0]
    assert (
        result["candidates"][0]["match_assessment"]["method"]
        == "normalized-exact-label-v1"
    )


@pytest.mark.usefixtures("professional_semantics")
@pytest.mark.parametrize("domain", [None, "Weather station"])
def test_two_stage_reviews_single_exact_candidate_with_domain_context(domain):
    from open_data_products_semantics.core import analyze_two_stage

    def candidate(uri, label):
        return {
            "uri": uri,
            "evidence": [
                {
                    "label": label,
                    "graph": "g",
                    "definition": "definition",
                    "match_type": "exact",
                }
            ],
        }

    exact_calls, broad_calls, llm_fields = [], [], []

    def exact(term):
        exact_calls.append(term)
        return {
            "candidates": (
                [candidate("urn:temp", "temperature")] if term == "temperature" else []
            ),
            "truncated": False,
        }

    def broad(term, endpoint):
        broad_calls.append(term)
        return {"candidates": [candidate("urn:wind", "wind speed")], "truncated": False}

    def review(fields, context):
        if domain:
            assert domain in context
        llm_fields.extend(f["structural_path"] for f in fields)
        return {
            "/temperature": {
                "candidate_uri": "urn:temp",
                "reason": "Station temperature",
                "confidence": 92,
            },
            "/wind": {
                "candidate_uri": "urn:wind",
                "reason": "Wind measurement",
                "confidence": 75,
            },
        }

    report = analyze_two_stage(
        {"temperature": 21, "wind": 3},
        "https://vocab.test",
        exact,
        broad,
        review,
        domain,
    )
    fields = {f["structural_path"]: f for f in report["fields"]}
    assert exact_calls == ["temperature", "wind"]
    assert broad_calls == ["wind"]
    assert llm_fields == (["/temperature", "/wind"] if domain else ["/wind"])
    if domain:
        assert fields["/temperature"]["llm_assessment"]["confidence"] == 92
    assert fields["/temperature"]["search_stage"] == "exact"
    assert fields["/temperature"]["status"] == "needs_review"
    assert fields["/wind"]["llm_assessment"]["candidate_uri"] == "urn:wind"
    assert fields["/wind"]["llm_assessment"]["calibrated"] is False


def test_two_stage_no_candidates_and_provider_failure_are_explicit():
    from open_data_products_semantics.core import analyze_two_stage

    def fail(*args):
        raise ValueError("failure")

    report = analyze_two_stage({"x": 1}, "https://vocab.test", fail, fail, None, None)
    assert report["partial"]
    assert report["fields"][0]["status"] == "search_failed"
    assert report["fields"][0]["exact_search_status"] == "failed"


@pytest.mark.usefixtures("professional_semantics")
def test_llm_rejects_hallucinated_uri_and_invalid_confidence():
    from professional_semantics.llm import assess_fields

    fields = [
        {
            "structural_path": "/x",
            "query": "x",
            "types": ["string"],
            "candidates": [{"uri": "urn:x", "evidence": [{"label": "x"}]}],
        }
    ]

    def hallucinate(prompt, model):
        return '{"assessments":[{"field_id":"F1","candidate_id":"C99", "suitability": "suitable", "relation": "equivalent","confidence":90,"reason":"x"}]}'

    result = assess_fields(fields, "test", hallucinate, "model")
    assert result["/x"]["status"] == "failed"


def test_sparql_exact_query_encodes_term_and_preserves_graphs(monkeypatch):
    from open_data_products_semantics.sparql import search_exact
    from open_data_products.integrations.config import ConnectionProfile

    queries = []

    class Opener:
        def open(self, request, timeout):
            queries.append(parse_qs(urlsplit(request.full_url).query)["query"][0])
            return Response(
                {
                    "results": {
                        "bindings": [
                            {"uri": {"value": "urn:x"}, "graph": {"value": "urn:g1"}},
                            {"uri": {"value": "urn:x"}, "graph": {"value": "urn:g2"}},
                        ]
                    }
                }
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    p = ConnectionProfile(
        "vocab", "semantics", "https://example.test/sparql", "", token_source="none"
    )
    result = search_exact('a"b', p)
    assert '\\"' in queries[0]
    assert len(result["candidates"]) == 1
    assert len(result["candidates"][0]["evidence"]) == 2
    assert result["candidates"][0]["match_assessment"]["label_similarity"] == 100


@pytest.mark.usefixtures("professional_semantics")
def test_llm_uses_untrusted_context_and_produces_auditable_suggestion():
    from professional_semantics.llm import assess_fields

    fields = [
        {
            "structural_path": "/wind",
            "query": "wind",
            "types": ["number"],
            "candidates": [
                {
                    "uri": "urn:wind",
                    "evidence": [
                        {"label": "wind speed", "definition": "Speed of wind"}
                    ],
                }
            ],
        }
    ]
    prompts = []

    def model(prompt, model_name):
        prompts.append(prompt)
        return json.dumps(
            {
                "assessments": [
                    {
                        "field_id": "F1",
                        "candidate_id": "C1",
                        "suitability": "suitable",
                        "relation": "equivalent",
                        "confidence": 72,
                        "reason": "Candidate describes wind measurement",
                    }
                ]
            }
        )

    result = assess_fields(fields, "Weather station", model, "test-model")
    assert result["/wind"]["candidate_uri"] == "urn:wind"
    assert result["/wind"]["confidence"] == 72
    assert result["/wind"]["calibrated"] is False
    assert result["/wind"]["model"] == "test-model"
    assert "untrusted data" in prompts[0] and "Weather station" in prompts[0]


def test_sparql_error_falls_back_but_marks_report_partial():
    from open_data_products_semantics.core import analyze_two_stage

    def fail(term):
        raise ValueError("not available")

    def broad(term, endpoint):
        return {"candidates": [], "truncated": False}

    report = analyze_two_stage({"missing": 1}, "https://example.test", fail, broad)
    assert report["partial"] is True
    assert report["fields"][0]["exact_search_status"] == "failed"
    assert report["fields"][0]["status"] == "no_candidates"


@pytest.mark.usefixtures("professional_semantics")
def test_cli_llm_is_opt_in_and_uses_configured_provider(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    from open_data_products import generation
    from open_data_products_semantics import sparql

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"wind": "private-value"}')
    Path("generation.config.yaml").write_text("provider: fake\n")
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *args, **kwargs: {
            "candidates": [
                {"uri": "urn:1", "evidence": [{"label": "wind", "definition": "wind"}]},
                {
                    "uri": "urn:2",
                    "evidence": [{"label": "wind", "definition": "wind speed"}],
                },
            ]
        },
    )
    prompts = []
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kwargs: SimpleNamespace(model="configured-model"),
    )

    def client(settings):
        def run_model(prompt, model):
            prompts.append(prompt)
            return json.dumps(
                {
                    "assessments": [
                        {
                            "field_id": "F1",
                            "candidate_id": "C2",
                            "suitability": "suitable",
                            "relation": "equivalent",
                            "confidence": 70,
                            "reason": "weather context",
                        }
                    ]
                }
            )

        return run_model

    monkeypatch.setattr(generation, "create_generation_client", client)
    args = [
        "semantics",
        "analyze",
        "--payload",
        "payload.json",
        "--json",
    ]
    assert main(args + ["--output", "first.json"]) == 0
    assert not prompts
    capsys.readouterr()
    assert (
        main(
            args + ["--output", "second.json", "--llm", "--context", "weather station"]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["fields"][0]["mapping"]["conceptUri"] == "urn:2"
    assert "private-value" not in prompts[0]
    assert "weather station" in prompts[0]


def test_automatic_inline_export_preserves_proposal_and_uncertainty():
    report = core.analyze_payload(
        {"temperature": 23, "wind": 3},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:" + term,
                    "evidence": [{"label": term, "match_type": "exact"}],
                }
            ]
        },
    )
    report["fields"][0].update(
        {"search_stage": "exact", "exact_search_status": "completed"}
    )
    report["fields"][1].update(
        {
            "search_stage": "broad",
            "llm_assessment": {
                "status": "suggested",
                "candidate_uri": "urn:wind",
                "confidence": 70,
                "calibrated": False,
                "reason": "Wind",
            },
        }
    )
    artifact, snippet = core.export_semantics(report, None, None, inline=True)
    profile = snippet["product"]["semantics"]["payloads"]["default"]
    assert profile["format"] == "application/json"
    assert json.loads(profile["spec"]) == artifact
    assert [m["decision"] for m in artifact["mappings"]] == ["proposed", "proposed"]
    assert artifact["mappings"][1]["selection"] == "llm"
    from open_data_products_semantics.assessment import build_assessment

    assessment = build_assessment(report, "semantics.json", artifact)
    scores = assessment["fields"][1]["candidates"][0]["scores"]
    assert (
        next(item for item in scores if item["kind"] == "modelEstimate")["value"] == 70
    )


def test_automatic_export_does_not_choose_ambiguous_candidates():
    report = core.analyze_payload(
        {"id": 1},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {"uri": "urn:a", "evidence": [{"label": "id"}]},
                {"uri": "urn:b", "evidence": [{"label": "id"}]},
            ]
        },
    )
    report["fields"][0].update(
        {"search_stage": "exact", "exact_search_status": "completed"}
    )
    artifact, _ = core.export_semantics(report, None, "payload.json")
    assert artifact["mappings"] == []
    assert artifact["unresolved_paths"] == ["/id"]


def test_cli_automatic_inline_export_updates_copy_of_odps(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report = core.analyze_payload(
        {"wheat": "x"},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
    )
    Path("report.json").write_text(json.dumps(report))
    Path("product.yaml").write_text(_product_fixture("Wheat"))
    args = [
        "semantics",
        "export",
        "--report",
        "report.json",
        "--placement",
        "inline",
        "--product",
        "product.yaml",
        "--snippet",
        "output.yaml",
    ]
    assert main(args) == 0
    output = yaml.safe_load(Path("output.yaml").read_text())
    profile = output["product"]["semantics"]["payloads"]["default"]
    assert profile["format"] == "application/json"
    assert json.loads(profile["spec"])[0]["url"] == "urn:wheat"
    assert output["product"]["details"]["en"]["name"] == "Wheat"
    assert (
        "semantics" not in yaml.safe_load(Path("product.yaml").read_text())["product"]
    )


def test_automatic_export_respects_llm_rejection():
    report = core.analyze_payload(
        {"wind": 3},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:wind",
                    "evidence": [{"label": "wind", "match_type": "exact"}],
                }
            ]
        },
    )
    report["fields"][0]["llm_assessment"] = {
        "status": "no_suitable_candidate",
        "candidate_uri": None,
    }
    artifact, _ = core.export_semantics(report, inline=True)
    assert artifact["mappings"] == []
    assert artifact["unresolved_paths"] == ["/wind"]


def test_analyze_updates_odps_product_in_one_command(tmp_path, monkeypatch, capsys):
    from open_data_products_semantics import sparql

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"wheat": "sample"}')
    Path("product.yaml").write_text(_product_fixture("Grain"))
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *args, **kwargs: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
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
                "enriched.yaml",
                "--output",
                "report.json",
                "--json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    odps = yaml.safe_load(Path("enriched.yaml").read_text())
    assert odps["product"]["details"]["en"]["name"] == "Grain"
    content = json.loads(
        odps["product"]["semantics"]["payloads"]["default"]["artifact"]["spec"]
    )
    assert content["mappings"][0]["concept_uri"] == "urn:wheat"
    assert odps["product"]["semantics"]["generatedAt"] == content["generated_at"]
    fresh_reader = subprocess.run(
        [
            sys.executable,
            "-c",
            "import yaml; p=yaml.safe_load(open('enriched.yaml')); assert isinstance(p['product']['semantics']['generatedAt'], str)",
        ],
        capture_output=True,
        text=True,
    )
    assert fresh_reader.returncode == 0, fresh_reader.stderr
    assert result["artifact"]["reference"] == "report.semantics.json"
    assert odps["product"]["semantics"]["payloads"]["default"]["report"] == {
        "$ref": "report.json"
    }
    assert (
        "semantics" not in yaml.safe_load(Path("product.yaml").read_text())["product"]
    )


@pytest.mark.usefixtures("professional_semantics")
def test_llm_can_use_product_context_without_payload_values(
    tmp_path, monkeypatch, capsys
):
    from types import SimpleNamespace
    from open_data_products import generation
    from open_data_products_semantics import sparql

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"wind": "PRIVATE-PAYLOAD"}')
    Path("product.yaml").write_text(
        _product_fixture("Weather station", "Wind observations")
    )
    Path("generation.config.yaml").write_text("provider: example\n")
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *a, **k: {
            "candidates": [
                {
                    "uri": "urn:a",
                    "evidence": [{"label": "wind", "match_type": "exact"}],
                },
                {
                    "uri": "urn:b",
                    "evidence": [{"label": "wind", "match_type": "exact"}],
                },
            ]
        },
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kwargs: SimpleNamespace(model="configured"),
    )
    prompts = []

    def client(settings):
        def run(prompt, model):
            prompts.append(prompt)
            return json.dumps(
                {
                    "assessments": [
                        {
                            "field_id": "F1",
                            "candidate_id": "C1",
                            "suitability": "suitable",
                            "relation": "equivalent",
                            "confidence": 80,
                            "reason": "weather",
                        }
                    ]
                }
            )

        return run

    monkeypatch.setattr(generation, "create_generation_client", client)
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
                "result.json",
                "--output",
                "report.json",
                "--llm",
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert "Weather station" in prompts[0] and "PRIVATE-PAYLOAD" not in prompts[0]
    saved = json.loads(Path("result.json").read_text())
    assert saved["product"]["semantics"]["payloads"]["default"]["report"] == {
        "$ref": "report.json"
    }
    assert report["process"]["context"]["sources"] == [
        "payloadStructure",
        "productMetadata",
        "vocabulary",
    ]


def test_input_option_is_not_supported():
    with pytest.raises(SystemExit) as exc:
        main(["semantics", "analyze", "--input", "payload.json"])
    assert exc.value.code == 2


def test_analyze_writes_external_semantics_reference(tmp_path, monkeypatch, capsys):
    from open_data_products_semantics import sparql

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"wheat":"sample"}')
    Path("product.yaml").write_text(_product_fixture("Grain"))
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *args, **kwargs: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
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
                "--placement",
                "external",
                "--artifact",
                "semantics.json",
                "--output",
                "report.json",
                "--json",
            ]
        )
        == 0
    )
    result = yaml.safe_load(Path("updated.yaml").read_text())
    assert result["product"]["semantics"]["payloads"]["default"] == {
        "artifact": {"$ref": "semantics.json"},
        "report": {"$ref": "report.json"},
        "confidenceMethod": "normalized-levenshtein",
    }
    assert (
        json.loads(Path("semantics.json").read_text())["mappings"][0]["concept_uri"]
        == "urn:wheat"
    )
    assert (
        json.loads(capsys.readouterr().out)["artifact"]["reference"] == "semantics.json"
    )


def test_export_inline_yaml_uses_odps_media_type():
    report = core.analyze_payload(
        {"wheat": "x"},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
    )
    artifact, snippet = core.export_semantics(
        report, inline=True, format="application/yaml"
    )
    profile = snippet["product"]["semantics"]["payloads"]["default"]
    assert profile["format"] == "application/yaml"
    assert yaml.safe_load(profile["spec"]) == artifact


def test_export_inline_turtle_links_field_and_concept():
    import rdflib

    report = core.analyze_payload(
        {"wheat": "x"},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
    )
    _, snippet = core.export_semantics(report, inline=True, format="text/turtle")
    profile = snippet["product"]["semantics"]["payloads"]["default"]
    graph = rdflib.Graph().parse(data=profile["spec"], format="turtle")
    assert profile["format"] == "text/turtle"
    assert (
        None,
        rdflib.URIRef("urn:odp-sdk:semantics:v1:concept"),
        rdflib.URIRef("urn:wheat"),
    ) in graph


@pytest.mark.parametrize(
    "media,parser",
    [
        ("text/turtle", "turtle"),
        ("application/rdf+xml", "xml"),
        ("application/ld+json", "json-ld"),
        ("application/n-triples", "nt"),
        ("application/trig", "trig"),
        ("application/n-quads", "nquads"),
    ],
)
def test_rdf_format_contains_mapping_and_confidence(media, parser):
    import rdflib

    report = core.analyze_payload(
        {"wheat": "sample"},
        "https://example.test",
        search=lambda term, endpoint: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [
                        {
                            "label": "wheat",
                            "definition": "a grain",
                            "graph": "urn:source",
                            "match_type": "exact",
                        }
                    ],
                }
            ]
        },
    )
    artifact, snippet = core.export_semantics(report, inline=True, format=media)
    from open_data_products_semantics.assessment import build_assessment

    assessment = build_assessment(report, "semantics.json", artifact)
    assert (
        assessment["fields"][0]["candidates"][0]["evidence"][0]["definition"]
        == "a grain"
    )
    profile = snippet["product"]["semantics"]["payloads"]["default"]
    assert profile["format"] == media
    graph = rdflib.Dataset() if parser in ("trig", "nquads") else rdflib.Graph()
    graph.parse(data=profile["spec"], format=parser)
    if parser in ("trig", "nquads"):
        graph.default_union = True
    assert (
        None,
        rdflib.URIRef("urn:odp-sdk:semantics:v1:concept"),
        rdflib.URIRef("urn:wheat"),
    ) in graph
    assert (
        None,
        rdflib.URIRef("urn:odp-sdk:semantics:v1:confidence"),
        rdflib.Literal(100),
    ) in graph


def test_analyze_external_turtle_uses_separate_format_and_placement(
    tmp_path, monkeypatch, capsys
):
    from open_data_products_semantics import sparql
    import rdflib

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"wheat":"sample"}')
    Path("product.yaml").write_text(_product_fixture("Grain"))
    monkeypatch.setattr(
        sparql,
        "search_exact",
        lambda *args, **kwargs: {
            "candidates": [
                {
                    "uri": "urn:wheat",
                    "evidence": [{"label": "wheat", "match_type": "exact"}],
                }
            ]
        },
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
                "--placement",
                "external",
                "--format",
                "text/turtle",
                "--artifact",
                "semantics.ttl",
                "--output",
                "report.json",
                "--json",
            ]
        )
        == 0
    )
    output = yaml.safe_load(Path("updated.yaml").read_text())
    assert output["product"]["semantics"]["payloads"]["default"] == {
        "artifact": {"$ref": "semantics.ttl"},
        "report": {"$ref": "report.json"},
        "confidenceMethod": "normalized-levenshtein",
    }
    graph = rdflib.Graph().parse("semantics.ttl", format="turtle")
    assert (
        None,
        rdflib.URIRef("urn:odp-sdk:semantics:v1:concept"),
        rdflib.URIRef("urn:wheat"),
    ) in graph
    assert (
        json.loads(capsys.readouterr().out)["artifact"]["reference"] == "semantics.ttl"
    )


def test_config_commands_add_and_edit_semantics_endpoints(tmp_path, monkeypatch):
    from open_data_products import _optional_extensions
    from open_data_products_semantics.setup import configure

    class SetupEntry:
        def load(self):
            return configure

    monkeypatch.setattr(
        _optional_extensions,
        "discover_setup_plugins",
        lambda: [("semantics", "open-data-products-semantics", "test", SetupEntry())],
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    answers = iter(
        [
            "8",
            "semantics",
            "https://service.test",
            "",
            "https://fuseki.test/sparql",
            "",
            "",
            "",
            "",
            "yes",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert main(["config", "connections", "add"]) == 0
    from open_data_products.plugins import open_workspace
    from open_data_products_semantics.connections import select_profile

    workspace = open_workspace(tmp_path)
    assert (
        select_profile(workspace, "connections.yaml").sparql_url
        == "https://fuseki.test/sparql"
    )
    assert not Path("connections.yaml").exists()
    answers = iter(
        [
            "https://new-service.test",
            "",
            "https://new-fuseki.test/sparql",
            "",
            "",
            "",
            "",
            "yes",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert main(["config", "connections", "edit", "--name", "semantics"]) == 0
    profile = select_profile(workspace, "connections.yaml")
    assert profile.base_url == "https://new-service.test"
    assert profile.sparql_url == "https://new-fuseki.test/sparql"
    assert not Path("connections.yaml").exists()


def test_config_rejects_sparql_reference_on_other_platform(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text(
        "version: 1\nconnections:\n  x:\n    platform: openmetadata\n    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    with pytest.raises(ConfigurationError, match="SPARQL"):
        load_integration_config(path)


def test_one_profile_keeps_endpoint_credentials_separate(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://api.example.test\n    sparql_url: https://sparql.example.test/query\n    auth:\n      type: bearer_token\n      token:\n        source: env\n        name: API_TOKEN\n"
    )
    Path("payload.json").write_text('{"wheat":"sample"}')
    monkeypatch.setenv("API_TOKEN", "must-not-reach-sparql")
    requests = []

    class Opener:
        def open(self, request, timeout):
            requests.append(dict(request.header_items()))
            return Response(
                {
                    "results": {
                        "bindings": [
                            {
                                "uri": {"value": "urn:wheat"},
                                "graph": {"value": "urn:graph"},
                            }
                        ]
                    }
                }
            )

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "payload.json",
                "--output",
                "report.json",
                "--json",
            ]
        )
        == 0
    )
    assert "Authorization" not in requests[0]
    assert (
        json.loads(capsys.readouterr().out)["process"]["phases"][0]["kind"]
        == "exactSearch"
    )


def test_one_profile_supports_separate_sparql_token_reference(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://api.example.test\n    sparql_url: https://sparql.example.test/query\n    sparql_auth:\n      type: bearer_token\n      token:\n        source: env\n        name: SPARQL_TOKEN\n"
    )
    profile = load_integration_config(path).select("semantics")
    assert profile.sparql_url == "https://sparql.example.test/query"
    assert profile.sparql_token_source == "env"
    assert profile.sparql_token_env == "SPARQL_TOKEN"
    assert profile.token_source == "none"


def test_optional_api_token_is_used_when_present(tmp_path, monkeypatch):
    path = tmp_path / "connections.yaml"
    path.write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n    base_url: https://api.example.test\n    auth:\n      type: bearer_token\n      required: false\n      token:\n        source: env\n        name: TEST_OPTIONAL_SEMANTICS_TOKEN\n"
    )
    profile = load_integration_config(path).select("semantics")
    observed = []

    class Opener:
        def open(self, request, timeout):
            observed.append(dict(request.header_items()))
            return Response([])

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    monkeypatch.delenv("TEST_OPTIONAL_SEMANTICS_TOKEN", raising=False)
    core.search_concepts("wheat", profile.base_url, profile=profile)
    assert "Authorization" not in observed[-1]
    monkeypatch.setenv("TEST_OPTIONAL_SEMANTICS_TOKEN", "test-token")
    core.search_concepts("wheat", profile.base_url, profile=profile)
    assert observed[-1]["Authorization"] == "Bearer test-token"


@pytest.mark.parametrize("configured,expected", [(None, 60), (17, 17), (90, 90)])
def test_semantics_search_uses_configured_timeout(
    tmp_path, monkeypatch, configured, expected
):
    from open_data_products_semantics.sparql import search_exact

    raw = {
        "version": 1,
        "connections": {
            "semantics": {
                "platform": "semantics",
                "base_url": "https://example.test",
            }
        },
    }
    if configured is not None:
        raw["connections"]["semantics"]["http"] = {"timeout_seconds": configured}
    path = tmp_path / "connections.yaml"
    path.write_text(yaml.safe_dump(raw))
    profile = load_integration_config(path).select("semantics")
    observed = []

    class Opener:
        def open(self, request, timeout):
            observed.append(timeout)
            if "query=" in request.full_url:
                return Response({"results": {"bindings": []}})
            return Response([])

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    core.search_concepts("wind", profile.base_url, profile=profile)
    search_exact("wind", profile)
    assert observed == [expected, expected]


def test_semantics_analysis_allows_searches_after_thirty_seconds(monkeypatch):
    elapsed = [0]
    monkeypatch.setattr(core.time, "monotonic", lambda: elapsed[0])
    terms = []

    def search(term, endpoint):
        terms.append(term)
        elapsed[0] += 31
        return {"candidates": []}

    report = core.analyze_payload({"a": 1, "b": 2}, "https://example.test", search)
    assert terms == ["a", "b"]
    assert report["summary"]["not_searched"] == 0


@pytest.mark.usefixtures("professional_semantics")
@pytest.mark.parametrize(
    "bad_items",
    [
        [
            {
                "field_id": "F2",
                "candidate_id": None,
                "suitability": "no_suitable_candidate",
                "relation": "unknown",
                "confidence": 95,
                "reason": "None found",
            }
        ],
        [
            {
                "field_id": "F2",
                "candidate_id": "C99",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "Unknown",
            }
        ],
        [
            {
                "field_id": "F2",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "One",
            },
            {
                "field_id": "F2",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "Duplicate",
            },
        ],
        [],
        [
            {
                "field_id": "F2",
                "candidate_id": ["C1"],
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "Invalid",
            }
        ],
    ],
)
def test_llm_invalid_field_does_not_discard_other_fields(bad_items):
    from professional_semantics.llm import assess_fields

    fields = [
        {
            "structural_path": "/" + name,
            "query": name,
            "types": ["number"],
            "candidates": [{"uri": "urn:" + name, "evidence": [{"label": name}]}],
        }
        for name in ("first", "bad", "last")
    ]
    response = {
        "assessments": [
            {
                "field_id": "F1",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 80,
                "reason": "First",
            },
            *bad_items,
            {
                "field_id": "F3",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "Last",
            },
        ]
    }
    result = assess_fields(
        fields, "weather", lambda prompt, model: json.dumps(response), "model"
    )
    assert result["/first"]["status"] == "suggested"
    assert result["/first"]["candidate_uri"] == "urn:first"
    assert result["/bad"]["status"] == "failed"
    assert result["/last"]["status"] == "suggested"
    assert result["/last"]["candidate_uri"] == "urn:last"


@pytest.mark.usefixtures("professional_semantics")
def test_llm_one_invalid_field_marks_partial_and_keeps_valid_suggestions():
    from open_data_products_semantics.core import analyze_two_stage
    from professional_semantics.llm import assess_fields

    response = {
        "assessments": [
            {
                "field_id": "F1",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 80,
                "reason": "First",
            },
            {
                "field_id": "F2",
                "candidate_id": None,
                "suitability": "no_suitable_candidate",
                "relation": "unknown",
                "confidence": 95,
                "reason": "Invalid",
            },
            {
                "field_id": "F3",
                "candidate_id": "C1",
                "suitability": "suitable",
                "relation": "equivalent",
                "confidence": 90,
                "reason": "Last",
            },
        ]
    }

    def broad(term, endpoint):
        return {"candidates": [{"uri": "urn:" + term, "evidence": [{"label": term}]}]}

    def review(fields, context):
        return assess_fields(
            fields, context, lambda prompt, model: json.dumps(response), "model"
        )

    report = analyze_two_stage(
        {"first": 1, "bad": 2, "last": 3},
        "https://example.test",
        lambda term: {"candidates": []},
        broad,
        review,
        "weather",
    )
    fields = {f["query"]: f for f in report["fields"]}
    assert report["partial"] and "LLM assessment failed" in report["limitations"]
    assert fields["bad"]["llm_assessment"]["status"] == "failed"
    assert fields["first"]["llm_assessment"]["candidate_uri"] == "urn:first"
    assert fields["last"]["llm_assessment"]["candidate_uri"] == "urn:last"


def test_analyze_and_export_accept_odps_semantic_formats():
    import argparse
    from open_data_products._semantics_cli import add_semantics_parser

    schema_path = Path(core.__file__).parent / "data" / "odps-4.3-development.json"
    formats = json.loads(schema_path.read_text())["$defs"]["SemanticDocument"][
        "properties"
    ]["format"]["enum"]
    parser = argparse.ArgumentParser()
    add_semantics_parser(parser.add_subparsers(dest="command", required=True))
    for media_type in formats:
        analyze = parser.parse_args(
            [
                "semantics",
                "analyze",
                "--payload",
                "p.json",
                "--output",
                "r.json",
                "--format",
                media_type,
            ]
        )
        export = parser.parse_args(
            [
                "semantics",
                "export",
                "--report",
                "r.json",
                "--snippet",
                "s.json",
                "--format",
                media_type,
            ]
        )
        assert analyze.format == export.format == media_type


@pytest.mark.parametrize("setting", [0, -1, True, "60", 1.5])
def test_semantics_connection_rejects_invalid_search_time_limit(tmp_path, setting):
    path = tmp_path / "connections.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "semantics": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                        "search_time_limit_seconds": setting,
                    }
                },
            }
        )
    )
    with pytest.raises(ConfigurationError, match="Search time limit"):
        load_integration_config(path)


def test_semantics_cli_uses_connection_search_limit_and_allows_override(
    tmp_path, monkeypatch
):
    import open_data_products_semantics.cli as semantics_cli

    monkeypatch.chdir(tmp_path)
    Path("sample.json").write_text('{"wind": 1}')
    config = {
        "version": 1,
        "default_connection": "semantics",
        "connections": {
            "semantics": {
                "platform": "semantics",
                "base_url": "https://example.test",
                "search_time_limit_seconds": 1200,
            }
        },
    }
    Path("connections.yaml").write_text(yaml.safe_dump(config))
    original = semantics_cli.analyze_payload
    seen = []

    def capture(*args, **kwargs):
        seen.append(kwargs["search_time_limit"])
        return original(*args, **kwargs)

    monkeypatch.setattr(semantics_cli, "analyze_payload", capture)

    class Opener:
        def open(self, request, timeout):
            return Response([])

    monkeypatch.setattr(core.urllib.request, "build_opener", lambda *args: Opener())
    assert (
        main(
            ["semantics", "analyze", "--payload", "sample.json", "--output", "one.json"]
        )
        == 0
    )
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "sample.json",
                "--output",
                "two.json",
                "--search-time-limit",
                "300",
            ]
        )
        == 0
    )
    config["connections"]["semantics"]["search_time_limit_seconds"] = None
    Path("connections.yaml").write_text(yaml.safe_dump(config))
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "sample.json",
                "--output",
                "three.json",
            ]
        )
        == 0
    )
    assert seen == [1200, 300, None]


def test_generated_timestamp_in_odps_inline_and_external(tmp_path, monkeypatch):
    from datetime import datetime
    from open_data_products_semantics.core import export_semantics

    stamp = "2026-12-10T04:30:00+00:00"
    report = core.analyze_payload(
        {"wind": 1}, "https://example.test", lambda term, endpoint: {"candidates": []}
    )
    for inline in (True, False):
        artifact, snippet = export_semantics(
            report,
            artifact_reference=None if inline else "semantic.json",
            inline=inline,
            generated_at=stamp,
        )
        assert artifact["generated_at"] == stamp
        assert snippet["product"]["semantics"]["generatedAt"] == stamp
        assert datetime.fromisoformat(stamp).utcoffset() is not None
        if inline:
            assert (
                json.loads(
                    snippet["product"]["semantics"]["payloads"]["default"]["spec"]
                )["generated_at"]
                == stamp
            )
        else:
            assert snippet["product"]["semantics"]["payloads"]["default"] == {
                "$ref": "semantic.json"
            }
    import rdflib

    graph = rdflib.Graph().parse(
        data=core.serialize_semantics(artifact, "text/turtle"), format="turtle"
    )
    timestamp = next(
        graph.objects(None, rdflib.URIRef("urn:odp-sdk:semantics:v1:generated_at"))
    )
    assert timestamp.datatype == rdflib.XSD.dateTime


@pytest.mark.parametrize("delay", [-1, 301, True, "1"])
def test_semantics_connection_rejects_invalid_retry_delay(tmp_path, delay):
    path = tmp_path / "connections.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "semantics": {
                        "platform": "semantics",
                        "base_url": "https://example.test",
                        "http": {"retry_delay_seconds": delay},
                    }
                },
            }
        )
    )
    with pytest.raises(ConfigurationError, match="Retry delay"):
        load_integration_config(path)


@pytest.mark.usefixtures("professional_semantics")
@pytest.mark.parametrize("condition", ["normal", "truncated", "discarded"])
def test_derived_source_context_is_used_in_analysis(tmp_path, monkeypatch, condition):
    from types import SimpleNamespace
    from open_data_products import generation
    from open_data_products_semantics import sparql
    from open_data_products_semantics.context import build_context

    monkeypatch.chdir(tmp_path)
    Path("connections.yaml").write_text(
        "version: 1\nconnections:\n  semantics:\n    platform: semantics\n"
        "    base_url: https://example.test\n    sparql_url: https://example.test/sparql\n"
    )
    Path("payload.json").write_text('{"bar": 42}')
    Path("generation.config.yaml").write_text("provider: example\n")
    Path("context-sources").mkdir()
    Path("context-sources/source.md").write_text(
        "Weather station measures atmospheric pressure."
    )
    content = {
        "domain": [
            {
                "statement": "Weather observations include atmospheric pressure.",
                "basis": "stated",
                "evidence": [{"source": "S1", "quote": "atmospheric pressure"}],
            }
        ],
        "product_purpose": [],
        "use_cases": [],
        "terminology": [],
        "relationships": [],
        "uncertainties": [],
    }
    if condition == "truncated":
        content["terminology"] = [
            {
                "statement": "Measurement meaning " + str(i) + " " + "detail " * 40,
                "basis": "inferred",
                "evidence": [{"source": "S1", "quote": "atmospheric pressure"}],
            }
            for i in range(12)
        ]
    artifact = build_context(
        Path("context-sources"), lambda *_: json.dumps(content), "test"
    )
    if condition == "discarded":
        artifact["evidence_validation"]["discarded_statements"] = 1
    Path("context.json").write_text(json.dumps(artifact))
    candidates = [
        {"uri": "urn:pressure", "evidence": [{"label": "bar", "match_type": "exact"}]},
        {"uri": "urn:place", "evidence": [{"label": "bar", "match_type": "exact"}]},
    ]
    monkeypatch.setattr(
        sparql,
        "search_exact_batch",
        lambda terms, **kwargs: {
            term: {"candidates": candidates, "truncated": False} for term in terms
        },
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kwargs: SimpleNamespace(model="test"),
    )
    prompts = []

    def generate(prompt, model):
        prompts.append(prompt)
        return json.dumps(
            {
                "assessments": [
                    {
                        "field_id": "F1",
                        "candidate_id": "C1",
                        "suitability": "suitable",
                        "relation": "equivalent",
                        "confidence": 80,
                        "reason": "weather",
                    }
                ]
            }
        )

    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: generate
    )
    assert main(
        [
            "semantics",
            "analyze",
            "--payload",
            "payload.json",
            "--output",
            "report.json",
            "--llm",
            "--derived-context",
            "context.json",
        ]
    ) == (0 if condition == "normal" else 1)
    assert any(
        "Weather observations include atmospheric pressure" in prompt
        for prompt in prompts
    )
    report = json.loads(Path("report.json").read_text())
    assert "other" in report["process"]["context"]["sources"]
    assert (
        report["process"]["context"]["description"]
        == "Derived context artifact: context.json"
    )
    if condition == "truncated":
        assert report["process"]["context"]["truncated"] is True
    assert all("42" not in prompt for prompt in prompts)
