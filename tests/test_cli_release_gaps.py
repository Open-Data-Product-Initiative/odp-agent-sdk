"""Regression tests for release-critical command outcomes."""

import json
from types import SimpleNamespace

import pytest

from open_data_products.cli import main


@pytest.mark.parametrize(
    "status,exit_code",
    [("passed", 0), ("failed", 1), ("incomplete", 2), ("not_performed", 2)],
)
@pytest.mark.parametrize("structured", [False, True])
def test_handover_validation_reports_distinct_outcomes(
    monkeypatch, capsys, tmp_path, status, exit_code, structured
):
    from open_data_products import _openspec_validation

    result = {
        "status": status,
        "cli_version": None,
        "cli_validation": "not performed",
        "reason": "test reason",
        "installation_guidance": "test installation guidance",
        "issues": [{"message": "test issue"}],
        "scope": "structural only",
    }
    monkeypatch.setattr(
        _openspec_validation, "validate_openspec_handover", lambda _: result
    )
    args = ["handover", "validate", "--input", str(tmp_path)]
    if structured:
        args += ["--json"]
    assert main(args) == exit_code
    captured = capsys.readouterr()
    if structured:
        assert json.loads(captured.out) == result
    else:
        assert "OpenSpec validation: " + status in captured.out
        assert "test reason" in captured.out and "structural only" in captured.out


@pytest.mark.parametrize(
    "args,expected",
    [
        (
            [
                "jira",
                "deliver",
                "--input",
                "workspace",
                "--connections",
                "missing.yaml",
            ],
            "connection configuration is required",
        ),
        (
            ["jira", "--connection", "jira", "--request", "issue.json"],
            "require --config and --connection",
        ),
        (["jira", "invalid"], "Use jira deliver"),
    ],
)
def test_jira_invalid_requests_fail_before_remote_delivery(
    tmp_path, monkeypatch, capsys, args, expected
):
    monkeypatch.chdir(tmp_path)
    from open_data_products import _guided_handoff

    monkeypatch.setattr(
        _guided_handoff,
        "run_delivery_input",
        lambda _: pytest.fail("unexpected delivery"),
    )
    assert main(args) == 1
    assert expected in capsys.readouterr().err


def test_jira_general_issue_requires_review_digest_before_create(
    tmp_path, monkeypatch, capsys
):
    from open_data_products.integrations import jira

    config = tmp_path / "connections.yaml"
    config.write_text("version: 1\n")
    request = tmp_path / "issue.json"
    request.write_text(
        json.dumps(
            {
                "project": "TEST",
                "issue_type_id": "1",
                "summary": "Draft",
                "description": "Draft issue",
            }
        )
    )
    calls = []

    class Adapter:
        def __init__(self, _):
            pass

        def review_issue(self, issue):
            calls.append("review")
            return {"review_sha256": "approved"}

        def create_issue(self, issue, reviewed_sha256):
            calls.append("create")
            return {"id": "test-issue"}

    monkeypatch.setattr(jira, "load_jira_connection", lambda *_: object())
    monkeypatch.setattr(jira, "JiraCloudAdapter", Adapter)
    args = [
        "jira",
        "--config",
        str(config),
        "--connection",
        "jira",
        "--request",
        str(request),
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["review_sha256"] == "approved"
    assert main(args + ["--execute", "--json"]) == 1
    assert "reviewed digest" in json.loads(capsys.readouterr().out)["error"]
    assert calls == ["review"]
    assert main(args + ["--execute", "--reviewed-sha256", "approved"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "test-issue"
    assert calls == ["review", "create"]


def test_recipe_init_unknown_starter_reports_actual_error_without_creating_workspace(
    tmp_path, capsys
):
    target = tmp_path / "workspace"
    args = ["recipe", "init", "no-such-starter", "--output", str(target)]
    assert main(args) == 1
    captured = capsys.readouterr()
    assert "Starter recipe not found" in captured.err
    assert not target.exists()
    assert main(args + ["--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["kind"] == "Error" and "Starter recipe not found" in result["error"]


def test_recipe_init_does_not_replace_existing_workspace(tmp_path, capsys):
    target = tmp_path / "workspace"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("preserve this content")
    assert (
        main(
            ["recipe", "init", "build-data-product-portfolio", "--output", str(target)]
        )
        == 1
    )
    output = capsys.readouterr()
    assert "already exists" in output.err
    assert sentinel.read_text() == "preserve this content"


@pytest.mark.parametrize(
    "command,extra",
    [
        ("odpg-traverse", ["--start", "missing"]),
        ("odpg-analyze", []),
        ("odpg-agent-context", ["--node", "missing"]),
    ],
)
@pytest.mark.parametrize("structured", [False, True])
def test_graph_commands_reject_invalid_graph_before_processing(
    tmp_path, capsys, command, extra, structured
):
    graph = tmp_path / "invalid.yaml"
    graph.write_text('schema: invalid\nversion: "1.0"\ngraph: {}\n')
    args = [command, str(graph)] + extra + (["--json"] if structured else [])
    assert main(args) == 1
    output = capsys.readouterr()
    if structured:
        result = json.loads(output.out)
        assert result["valid"] is False and result["errors"]
    else:
        assert "Validation failed" in output.out
        assert "graph.nodes" in output.out


def test_profile_cli_requires_explicit_draft_opt_in_and_exact_mapping(capsys):
    prefix = ["odpv-profile-resolve", "ODPV-DCAT-3", "0.1.0"]
    assert main(prefix + ["--odpv-term", "Dataset", "--json"]) == 1
    assert "draft" in json.loads(capsys.readouterr().out)["error"].lower()
    assert main(prefix + ["--odpv-term", "Dataset", "--allow-draft", "--json"]) == 0
    mappings = json.loads(capsys.readouterr().out)
    assert mappings[0]["odpvTerm"] == "Dataset"
    assert mappings[0]["externalReference"] == "dcat:Dataset"
    assert main(prefix + ["--allow-draft", "--json"]) == 1
    assert "Specify --odpv-term" in json.loads(capsys.readouterr().out)["error"]


def test_profile_cli_validation_distinguishes_draft_from_invalid(capsys):
    assert main(["odpv-profile-validate", "ODPV-DCAT-3", "0.1.0", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["valid"] is True
    assert any("draft" in warning.lower() for warning in result["warnings"])
    assert main(["odpv-profile-validate", "missing-profile", "0.1.0", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False


def test_profile_cli_human_resolve_reports_reviewed_mapping_and_draft_guard(capsys):
    args = ["odpv-profile-resolve", "ODPV-DCAT-3", "0.1.0", "--odpv-term", "Dataset"]
    assert main(args) == 1
    assert "draft" in capsys.readouterr().err.lower()
    assert main(args + ["--allow-draft"]) == 0
    assert "dataset: Dataset -> dcat:Dataset" in capsys.readouterr().out


@pytest.mark.parametrize("structured", [False, True])
def test_profile_transform_rejects_invalid_source_without_creating_files(
    tmp_path, capsys, structured
):
    source = tmp_path / "invalid.yaml"
    source.write_text("- not\n- a mapping\n")
    args = [
        "odpv-profile-transform",
        "ODPV-DCAT-3",
        "0.1.0",
        str(source),
        "--direction",
        "odpvToExternal",
        "--allow-draft",
    ]
    if structured:
        args.append("--json")
    assert main(args) == 1
    output = capsys.readouterr()
    message = json.loads(output.out)["error"] if structured else output.err
    assert "object at the document root" in message.lower()
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("structured", [False, True])
def test_profile_transform_processes_valid_odpv_source(tmp_path, capsys, structured):
    source = tmp_path / "source.json"
    source.write_text(
        json.dumps(
            {"objects": [{"id": "dataset", "type": "Dataset"}], "relationships": []}
        )
    )
    args = [
        "odpv-profile-transform",
        "ODPV-DCAT-3",
        "0.1.0",
        str(source),
        "--direction",
        "odpvToExternal",
        "--allow-draft",
    ]
    if structured:
        args.append("--json")
    assert main(args) == 0
    output = capsys.readouterr()
    if structured:
        result = json.loads(output.out)
        assert result["status"] == "executed"
    else:
        assert "transformation executed" in output.out


@pytest.mark.parametrize("structured", [False, True])
def test_catalog_build_invalid_result_never_overwrites_existing_outputs(
    tmp_path, monkeypatch, capsys, structured
):
    from open_data_products import odpc

    target = tmp_path / "catalog.yaml"
    target.write_text("existing catalog")
    html = tmp_path / "catalog.html"
    html.write_text("existing html")
    monkeypatch.setattr(odpc, "build_catalog", lambda *a, **k: {"catalog": {}})
    monkeypatch.setattr(
        odpc,
        "validate_catalog",
        lambda _: SimpleNamespace(valid=False, errors=["bad catalog"]),
    )
    args = ["odpc-build", str(tmp_path), "--output", str(target), "--html", str(html)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    output = capsys.readouterr()
    if structured:
        assert json.loads(output.out)["errors"] == ["bad catalog"]
    else:
        assert "bad catalog" in output.err
    assert target.read_text() == "existing catalog"
    assert html.read_text() == "existing html"


@pytest.mark.parametrize("failure", ["provider", "validation"])
@pytest.mark.parametrize("structured", [False, True])
def test_graph_build_failure_does_not_replace_existing_outputs(
    tmp_path, monkeypatch, capsys, failure, structured
):
    from open_data_products import _config_setup, generation, odpg

    target = tmp_path / "graph.yaml"
    target.write_text("existing graph")
    toon = tmp_path / "graph.toon"
    toon.write_text("existing context")
    monkeypatch.setattr(
        _config_setup, "require_llm_configuration", lambda *a, **k: "unused.yaml"
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **k: SimpleNamespace(model="test", prompt_path=None),
    )
    monkeypatch.setattr(generation, "create_generation_client", lambda _: object())

    def build(*args, **kwargs):
        if failure == "provider":
            raise RuntimeError("provider unavailable")
        return {"graph": {}}

    monkeypatch.setattr(odpg, "build_graph", build)
    monkeypatch.setattr(
        odpg,
        "validate_graph",
        lambda _: SimpleNamespace(valid=False, errors=["bad graph"]),
    )
    args = ["odpg-build", str(tmp_path), "--output", str(target), "--toon", str(toon)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    output = capsys.readouterr()
    message = "provider unavailable" if failure == "provider" else "bad graph"
    if structured:
        assert message in json.loads(output.out)["errors"]
    else:
        assert message in output.err
    assert target.read_text() == "existing graph"
    assert toon.read_text() == "existing context"


def test_catalog_artifact_check_is_read_only_and_reports_drift(tmp_path, capsys):
    target = tmp_path / "catalog-artifacts"
    assert main(["odpc-artifacts", str(target), "--check"]) == 1
    assert "Out of sync:" in capsys.readouterr().out
    assert not target.exists()
    assert main(["odpc-artifacts", str(target)]) == 0
    assert "Generated" in capsys.readouterr().out
    assert main(["odpc-artifacts", str(target), "--check"]) == 0
    assert "in sync" in capsys.readouterr().out
    files = [p for p in target.rglob("*") if p.is_file()]
    assert files
    files[0].write_text("changed artifact")
    assert main(["odpc-artifacts", str(target), "--check"]) == 1
    assert "Out of sync:" in capsys.readouterr().out
    assert files[0].read_text() == "changed artifact"


@pytest.mark.parametrize(
    "command,extra", [("odpc-build", "--html"), ("odpg-build", "--toon")]
)
def test_build_rejects_colliding_output_paths_before_modifying_files_or_calling_provider(
    tmp_path, monkeypatch, capsys, command, extra
):
    from open_data_products import _config_setup

    target = tmp_path / "output.yaml"
    target.write_text("existing content")
    monkeypatch.setattr(
        _config_setup,
        "require_llm_configuration",
        lambda *a, **k: pytest.fail("provider configured before output validation"),
    )
    args = [
        command,
        str(tmp_path),
        "--output",
        str(target),
        extra,
        str(target),
        "--json",
    ]
    assert main(args) == 1
    assert "distinct" in json.loads(capsys.readouterr().out)["error"]
    assert target.read_text() == "existing content"


@pytest.mark.parametrize(
    "args,expected",
    [
        (["config", "connections", "add", "--json"], "does not accept"),
        (["config", "connections", "edit", "--json"], "requires --name"),
        (["config", "llm", "add", "--json"], "does not accept"),
        (["config", "llm", "use", "--json"], "requires --name"),
        (["config", "llm", "edit", "--json"], "requires --name"),
        (
            ["config", "credentials", "set", "--name", "TEST_SECRET", "--json"],
            "interactive terminal",
        ),
    ],
)
def test_config_rejects_incompatible_noninteractive_requests_without_writes(
    tmp_path, monkeypatch, capsys, args, expected
):
    from open_data_products import _config_setup

    monkeypatch.chdir(tmp_path)
    for name in (
        "run_connections_add",
        "run_connections_edit",
        "run_llm_add",
        "run_llm_use",
        "run_llm_edit",
        "run_credentials_set",
    ):
        monkeypatch.setattr(
            _config_setup,
            name,
            lambda *a, **k: pytest.fail("unexpected interactive operation"),
        )
    assert main(args) == 1
    assert expected in json.loads(capsys.readouterr().out)["error"]
    assert not (tmp_path / "connections.yaml").exists()
    assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize(
    "args,phrases",
    [
        (["recipe", "list"], ["Recipes:", "RCP-SDK-PORTFOLIO-BUILD"]),
        (
            ["recipe", "explain", "build-data-product-portfolio"],
            ["Valid: True", "does not execute recipe steps"],
        ),
        (
            ["recipe", "starter-catalog-check"],
            ["Starter RecipeCatalog:", "Valid: True"],
        ),
        (["recipe", "search", "portfolio"], ["Guidance records:", "portfolio.build"]),
    ],
)
def test_recipe_inspection_human_commands_do_not_create_files(
    tmp_path, monkeypatch, capsys, args, phrases
):
    monkeypatch.chdir(tmp_path)
    assert main(args) == 0
    output = capsys.readouterr().out
    assert all(phrase in output for phrase in phrases)
    assert not (tmp_path / "recipes").exists()


@pytest.mark.parametrize("link_type", ["symlink", "hardlink"])
def test_catalog_build_rejects_output_aliases(tmp_path, capsys, link_type):
    import os

    target = tmp_path / "output.yaml"
    target.write_text("existing content")
    alias = tmp_path / "alias.html"
    try:
        if link_type == "symlink":
            alias.symlink_to(target)
        else:
            os.link(target, alias)
    except OSError:
        pytest.skip("Filesystem does not support this link type")
    assert (
        main(
            [
                "odpc-build",
                str(tmp_path),
                "--output",
                str(target),
                "--html",
                str(alias),
                "--json",
            ]
        )
        == 1
    )
    assert "distinct" in json.loads(capsys.readouterr().out)["error"]
    assert target.read_text() == "existing content"


@pytest.mark.parametrize("structured", [False, True])
def test_config_copy_collision_reports_error_and_preserves_existing_file(
    tmp_path, capsys, structured
):
    target = tmp_path / "generation.yaml"
    target.write_text("existing config")
    args = ["config", "generation", "--copy-to", str(target)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    output = capsys.readouterr()
    message = json.loads(output.out)["error"] if structured else output.err
    assert "already exists" in message
    assert target.read_text() == "existing config"
