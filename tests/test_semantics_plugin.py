"""Semantics extension workflows and connection isolation."""

import json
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
                "--input",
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
        json.loads(Path("artifact.json").read_text())["mappings"][0]["concept_uri"]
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
    answers = iter(["semantics", "https://example.test", "", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert configure() == 0
    root = yaml.safe_load(Path("connections.yaml").read_text())
    assert root["connections"]["existing"]["platform"] == "jira_cloud"
    assert root["connections"]["semantics"]["base_url"] == "https://example.test"
    assert (
        load_integration_config("connections.yaml").select("semantics").token_source
        == "none"
    )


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
