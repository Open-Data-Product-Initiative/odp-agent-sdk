"""CLI regression tests for configuration and knowledge-bundle workflows."""

import json
import os
from types import SimpleNamespace

import pytest

from open_data_products.cli import main


@pytest.mark.parametrize("structured", [False, True])
def test_okf_cli_reports_validation_errors_and_does_not_import_invalid_bundle(
    tmp_path, capsys, structured
):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "invalid.md").write_text("---\ntitle: Missing type\n---\nBody\n")
    extra = ["--json"] if structured else []
    assert main(["okf-validate", str(bundle)] + extra) == 1
    result = capsys.readouterr()
    if structured:
        assert json.loads(result.out)["valid"] is False
        assert "frontmatter.type" in json.loads(result.out)["errors"][0]
    else:
        assert "invalid OKF bundle" in result.err
        assert "frontmatter.type" in result.err
    destination = tmp_path / "imported"
    assert main(["okf-import", str(bundle), "--output", str(destination)] + extra) == 1
    result = capsys.readouterr()
    if structured:
        payload = json.loads(result.out)
        assert payload["spec"] == "okf" and "OKF import error" in payload["error"]
    else:
        assert "OKF import error" in result.err
    assert not list(destination.glob("*.md"))


def test_okf_human_summary_and_validation_show_warnings_without_body(tmp_path, capsys):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "orders.md").write_text(
        "---\ntype: Table\ntitle: Orders\n---\nSecret body [missing](missing.md)\n"
    )
    assert main(["okf-validate", str(bundle)]) == 0
    captured = capsys.readouterr()
    assert "valid OKF bundle" in captured.out
    assert "Concepts: 1" in captured.out
    assert "link target not found" in captured.err
    assert main(["okf-summary", str(bundle)]) == 0
    captured = capsys.readouterr()
    assert "orders: Orders" in captured.out
    assert "Secret body" not in captured.out


@pytest.mark.parametrize("command", ["okf-import", "okf-export"])
@pytest.mark.parametrize("structured", [False, True])
def test_okf_cli_missing_input_does_not_create_output(
    tmp_path, capsys, command, structured
):
    destination = tmp_path / "output"
    args = [command, str(tmp_path / "missing"), "--output", str(destination)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    result = capsys.readouterr()
    if structured:
        assert json.loads(result.out)["valid"] is False
    else:
        assert "error" in result.err.lower()
    assert not destination.exists()


@pytest.mark.parametrize(
    "args,expected",
    [
        (["credentials", "set"], "Use config credentials set"),
        (
            ["credentials", "set", "--name", "TEST_KEY", "--json"],
            "Use config credentials set",
        ),
        (["extensions", "add"], "Use config extensions list"),
        (["connections", "list", "--name", "x"], "--name is only supported"),
        (["connections", "add", "--json"], "does not accept --name or --json"),
        (["connections", "edit"], "requires --name"),
        (["connections", "use"], "Choose a connection operation"),
        (["llm", "list", "--name", "x"], "--name is only supported"),
        (["llm", "add", "--json"], "does not accept --name or --json"),
        (["llm", "use"], "requires --name"),
        (["llm", "edit", "--name", "x", "--json"], "requires --name"),
        (["llm", "set"], "Choose an LLM operation"),
        (["organization", "edit", "--json"], "Choose organization show or edit"),
        (["organization", "show", "--test"], "Organization settings do not accept"),
        (["setup", "--json"], "Interactive setup does not support"),
        (["status", "--copy-to", "unused"], "Setup and status do not accept"),
        (["generation", "--test"], "--test is only available"),
        (["recipes", "list"], "LLM provider options require"),
    ],
)
def test_config_rejects_incompatible_arguments_without_interaction(
    tmp_path, monkeypatch, capsys, args, expected
):
    monkeypatch.chdir(tmp_path)
    assert main(["config"] + args) == 1
    captured = capsys.readouterr()
    # General argument errors follow the CLI JSON error contract when requested.
    assert expected in captured.out + captured.err
    assert not (tmp_path / "unused").exists()


@pytest.mark.parametrize(
    "args,helper,expected_args",
    [
        (
            ["credentials", "set", "--name", "TEST_API_KEY"],
            "run_credentials_set",
            ("TEST_API_KEY",),
        ),
        (["connections", "add"], "run_connections_add", ()),
        (["connections", "edit", "--name", "prod"], "run_connections_edit", ("prod",)),
        (["llm", "add"], "run_llm_add", ()),
        (["llm", "use", "--name", "prod"], "run_llm_use", ("prod",)),
        (["llm", "edit", "--name", "prod"], "run_llm_edit", ("prod",)),
        (["setup"], "run_setup", ()),
    ],
)
def test_config_interactive_dispatch_propagates_result(
    monkeypatch, args, helper, expected_args
):
    from open_data_products import _config_setup

    calls = []
    monkeypatch.setattr(_config_setup, helper, lambda *a: calls.append(a) or 7)
    assert main(["config"] + args) == 7
    assert calls == [expected_args]


@pytest.mark.parametrize("domain", ["recipes", "integrations"])
def test_config_rejects_invalid_prompt_copy_before_writing_template(
    tmp_path, capsys, domain
):
    target = tmp_path / "config.yaml"
    target.write_text("keep me\n")
    args = [
        "config",
        domain,
        "--copy-to",
        str(target),
        "--overwrite",
        "--copy-prompts-to",
        str(tmp_path / "prompts"),
    ]
    assert main(args) == 1
    assert "--copy-prompts-to is only available" in capsys.readouterr().err
    assert target.read_text() == "keep me\n"
    assert not (tmp_path / "prompts").exists()


@pytest.mark.parametrize(
    "args,helper,kwargs",
    [
        (["connections", "list"], "run_connections_list", {"as_json": False}),
        (["connections", "list", "--json"], "run_connections_list", {"as_json": True}),
        (["llm", "list"], "run_llm_list", {"as_json": False}),
        (["llm", "list", "--json"], "run_llm_list", {"as_json": True}),
        (
            ["status"],
            "run_status",
            {"as_json": False, "test": False, "llm_test": False},
        ),
        (
            ["status", "--test", "--json"],
            "run_status",
            {"as_json": True, "test": True, "llm_test": False},
        ),
        (["test"], "run_status", {"as_json": False, "test": True, "llm_test": True}),
    ],
)
def test_config_status_and_list_dispatch_options(monkeypatch, args, helper, kwargs):
    from open_data_products import _config_setup

    calls = []
    monkeypatch.setattr(_config_setup, helper, lambda **kw: calls.append(kw) or 3)
    assert main(["config"] + args) == 3
    assert calls == [kwargs]


@pytest.mark.parametrize("domain", ["recipes", "integrations"])
@pytest.mark.parametrize("structured", [False, True])
def test_config_copy_refuses_existing_file_unless_overwrite_requested(
    tmp_path, capsys, domain, structured
):
    target = tmp_path / "config.yaml"
    target.write_text("original\n")
    args = ["config", domain, "--copy-to", str(target)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    error = capsys.readouterr()
    if structured:
        assert json.loads(error.out)["valid"] is False
    else:
        assert error.err
    assert target.read_text() == "original\n"
    assert main(args + ["--overwrite"]) == 0
    output = capsys.readouterr()
    assert target.read_text() != "original\n"
    if structured:
        assert json.loads(output.out)["copied_to"] == str(target)
    else:
        assert "Copied editable config to:" in output.out


@pytest.mark.parametrize("structured", [False, True])
def test_config_check_invalid_yaml_returns_failure(tmp_path, capsys, structured):
    target = tmp_path / "invalid.yaml"
    target.write_text("version: [broken\n")
    args = ["config", "integrations", "--config", str(target), "--check"]
    if structured:
        args.append("--json")
    assert main(args) == 1
    output = capsys.readouterr()
    if structured:
        assert json.loads(output.out)["valid"] is False
    else:
        assert (
            "invalid" in (output.err + output.out).lower()
            or "error" in (output.err + output.out).lower()
        )


@pytest.mark.parametrize("structured", [False, True])
def test_recipe_plan_blocked_has_nonzero_status_without_execution(
    monkeypatch, capsys, structured
):
    from open_data_products import odpr

    calls = []
    monkeypatch.setattr(
        odpr,
        "plan_recipe_run",
        lambda *a, **kw: {
            "mode": "dry-run",
            "canRun": False,
            "blockingReasons": [{"message": "Provider missing"}],
        },
    )
    monkeypatch.setattr(
        odpr, "execute_recipe_run", lambda *a, **kw: calls.append("executed")
    )
    args = ["recipe", "plan", "some-recipe.yaml"] + (["--json"] if structured else [])
    assert main(args) == 1
    out = capsys.readouterr().out
    if structured:
        assert json.loads(out)["blockingReasons"][0]["message"] == "Provider missing"
    else:
        assert "Can run: False" in out and "Blocking: Provider missing" in out
    assert calls == []


def test_recipe_explain_human_report_includes_safety_notes(monkeypatch, capsys):
    from open_data_products import odpr

    monkeypatch.setattr(
        odpr,
        "explain_recipe",
        lambda *a, **kw: {
            "recipe": {"id": "orders"},
            "valid": True,
            "source": "starter",
            "steps": [{"id": "generate", "command": "generate"}],
            "safetyNotes": ["Review before execution"],
        },
    )
    assert main(["recipe", "explain", "orders"]) == 0
    out = capsys.readouterr().out
    assert "Recipe: orders" in out and "generate: generate" in out
    assert "Review before execution" in out


@pytest.mark.parametrize("structured", [False, True])
def test_okf_import_export_json_reports_written_artifacts(tmp_path, capsys, structured):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "orders.md").write_text("---\ntype: Table\ntitle: Orders\n---\nBody\n")
    output = tmp_path / "documents"
    args = ["okf-import", str(bundle), "--output", str(output)] + (
        ["--json"] if structured else []
    )
    assert main(args) == 0
    captured = capsys.readouterr().out
    assert (output / "orders.md").is_file()
    if structured:
        assert json.loads(captured)["written"] == [str(output / "orders.md")]
    else:
        assert "OKF source documents written: 1" in captured
    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(
        "catalog:\n  metadata:\n    name:\n      en: Test\n  signals: []\n"
    )
    exported = tmp_path / "exported"
    args = ["okf-export", str(catalog), "--output", str(exported)] + (
        ["--json"] if structured else []
    )
    assert main(args) == 0
    captured = capsys.readouterr().out
    assert (exported / "index.md").exists()
    if structured:
        assert str(exported / "index.md") in json.loads(captured)["written"]
    else:
        assert "OKF bundle written" in captured


@pytest.mark.parametrize("command", ["odpc-build", "odpg-build"])
@pytest.mark.parametrize("structured", [False, True])
def test_graph_and_catalog_build_reject_same_output_before_model_or_writes(
    tmp_path, monkeypatch, capsys, command, structured
):
    from open_data_products import _config_setup

    monkeypatch.setattr(
        _config_setup,
        "require_llm_configuration",
        lambda *a, **kw: pytest.fail("called provider setup"),
    )
    original = tmp_path / "existing.yaml"
    original.write_text("do not overwrite\n")
    alias = tmp_path / "alias.yaml"
    os.link(original, alias)
    args = [command, str(tmp_path), "--output", str(original), "--toon", str(alias)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    out = capsys.readouterr()
    if structured:
        assert "Output paths must be distinct" in json.loads(out.out)["error"]
    else:
        assert "Output paths must be distinct" in out.err
    assert original.read_text() == "do not overwrite\n"


@pytest.mark.parametrize("structured", [False, True])
def test_odpc_build_invalid_result_does_not_replace_existing_files(
    tmp_path, monkeypatch, capsys, structured
):
    from open_data_products import odpc

    target = tmp_path / "catalog.yaml"
    html = tmp_path / "catalog.html"
    target.write_text("original catalog")
    html.write_text("original html")
    monkeypatch.setattr(odpc, "build_catalog", lambda *a, **kw: {"catalog": {}})
    monkeypatch.setattr(
        odpc,
        "validate_catalog",
        lambda document: SimpleNamespace(valid=False, errors=["bad catalog"]),
    )
    args = ["odpc-build", str(tmp_path), "--output", str(target), "--html", str(html)]
    if structured:
        args.append("--json")
    assert main(args) == 1
    out = capsys.readouterr()
    if structured:
        assert json.loads(out.out)["errors"] == ["bad catalog"]
    else:
        assert "bad catalog" in out.err
    assert target.read_text() == "original catalog"
    assert html.read_text() == "original html"


@pytest.mark.parametrize("structured", [False, True])
def test_odpg_build_model_failure_leaves_existing_output_unchanged(
    tmp_path, monkeypatch, capsys, structured
):
    from open_data_products import _config_setup, generation, odpg

    output = tmp_path / "graph.yaml"
    output.write_text("existing graph")
    monkeypatch.setattr(
        _config_setup, "require_llm_configuration", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kw: SimpleNamespace(
            model="test", prompt_path=None, provider="test", provider_type="test"
        ),
    )
    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: object()
    )
    monkeypatch.setattr(
        odpg,
        "build_graph",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("model unavailable")),
    )
    args = ["odpg-build", str(tmp_path), "--output", str(output)] + (
        ["--json"] if structured else []
    )
    assert main(args) == 1
    captured = capsys.readouterr()
    if structured:
        assert "model unavailable" in json.loads(captured.out)["errors"]
    else:
        assert "model unavailable" in captured.err
    assert output.read_text() == "existing graph"


@pytest.mark.parametrize("structured", [False, True])
def test_catalog_artifact_check_detects_drift_without_repairing_it(
    tmp_path, capsys, structured
):
    args = ["odpc-artifacts", str(tmp_path)]
    assert main(args) == 0
    capsys.readouterr()
    check = args + ["--check"] + (["--json"] if structured else [])
    assert main(check) == 0
    capsys.readouterr()
    artifacts = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert artifacts
    changed = artifacts[0]
    changed.write_text("human changes\n")
    assert main(check) == 1
    result = capsys.readouterr()
    if structured:
        payload = json.loads(result.out)
        assert payload["in_sync"] is False and changed.name in payload["changed"]
    else:
        assert "Out of sync:" in result.out and changed.name in result.out
    assert changed.read_text() == "human changes\n"


def test_activity_log_error_does_not_change_success_or_corrupt_json(
    monkeypatch, capsys
):
    from open_data_products import cli

    def fail_log(event):
        raise OSError("log unavailable")

    monkeypatch.setattr(cli, "write_activity_event", fail_log)
    assert main(["manifest", "--json"]) == 0
    result = capsys.readouterr()
    assert isinstance(json.loads(result.out), dict)
    assert "log unavailable" in result.err


def test_odpv_human_commands_report_results_and_missing_terms(capsys):
    assert main(["odpv-summary"]) == 0
    assert "ODPV Vocabulary:" in capsys.readouterr().out
    assert main(["odpv-search", "data product"]) == 0
    assert "DataProduct" in capsys.readouterr().out
    assert main(["odpv-resolve", "reusable data asset"]) == 0
    assert "DataProduct" in capsys.readouterr().out
    assert main(["odpv-resolve", "zzzzzz-unknown-term"]) == 1
    assert "No matching ODPV term found" in capsys.readouterr().out
    assert main(["odpv-explain", "DataProduct"]) == 0
    assert "DataProduct:" in capsys.readouterr().out
    assert main(["odpv-context", "DataProduct"]) == 0
    assert "DataProduct:" in capsys.readouterr().out
    assert main(["odpv-relationship", "DataProduct", "supports", "UseCase"]) == 0
    assert "compatible" in capsys.readouterr().out
    assert main(["odpv-profile-validate", "ODPV-DCAT-3", "0.1.0"]) == 0
    assert "ODPV profile valid" in capsys.readouterr().out
    assert main(["odpv-profile-validate", "missing-profile", "0.1.0"]) == 1
    assert "Unsupported ODPV profile" in capsys.readouterr().err


@pytest.mark.parametrize("structured", [False, True])
def test_contract_discovery_requires_exactly_one_input(tmp_path, capsys, structured):
    args = ["portfolio", "discover-contracts", "--output", str(tmp_path / "out")]
    args += ["--json"] if structured else []
    assert main(args) == 1
    result = capsys.readouterr()
    if structured:
        assert "exactly one" in json.loads(result.out)["error"]
    else:
        assert "exactly one" in result.err


def test_recipe_starter_commands_human_output(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["recipe", "list", "--starters"]) == 0
    assert "Recipes:" in capsys.readouterr().out
    assert main(["recipe", "starter-catalog-check"]) == 0
    assert "Valid: True" in capsys.readouterr().out
    output = tmp_path / "starter"
    assert (
        main(
            ["recipe", "init", "build-data-product-portfolio", "--output", str(output)]
        )
        == 0
    )
    result = capsys.readouterr().out
    assert "Next commands:" in result and output.as_posix() in result
    assert (output / "recipe.yaml").is_file()
    assert main(["recipe", "validate", str(output / "recipe.yaml")]) == 0
    assert "Valid: True" in capsys.readouterr().out


def test_portfolio_intake_human_output_without_model(tmp_path, monkeypatch, capsys):
    from open_data_products import _config_setup

    source = tmp_path / "objectives.md"
    source.write_text("# Objective\nReduce delays at the airport.\n")
    monkeypatch.setattr(
        _config_setup,
        "require_llm_configuration",
        lambda *a, **kw: pytest.fail("provider not needed"),
    )
    assert main(["portfolio", "intake", "--objectives", str(source)]) == 0
    out = capsys.readouterr().out
    assert "Portfolio intake" in out and "Sources: 1" in out
    assert "Validation mode: warn" in out


def test_graph_human_analysis_context_and_explorer(tmp_path, capsys):
    import open_data_products
    from pathlib import Path

    graph = (
        Path(open_data_products.__file__).parent
        / "odpg"
        / "data"
        / "graph"
        / "graph.yaml"
    )
    assert main(["odpg-analyze", str(graph)]) == 0
    assert "ODPG Analysis:" in capsys.readouterr().out
    assert main(["odpg-agent-context", str(graph), "--node", "AGENT-AVIATION-001"]) == 0
    out = capsys.readouterr().out
    assert "Focus node: AGENT-AVIATION-001" in out and "Related nodes:" in out
    target = tmp_path / "graph.html"
    assert main(["odpg-generate", str(graph), "--output", str(target)]) == 0
    assert "Graph Explorer generated successfully" in capsys.readouterr().out
    assert target.is_file()


@pytest.mark.parametrize("domain", ["connections", "llm"])
def test_config_management_rejects_template_options(tmp_path, capsys, domain):
    target = tmp_path / "unused.yaml"
    assert main(["config", domain, "list", "--copy-to", str(target)]) == 1
    assert "accept template options" in capsys.readouterr().err
    assert not target.exists()


@pytest.mark.parametrize("structured", [False, True])
def test_jira_conflicting_handoff_options_fail_before_review(
    tmp_path, monkeypatch, capsys, structured
):
    from open_data_products.integrations import jira

    config = tmp_path / "connections.yaml"
    config.write_text("version: 1\n")
    monkeypatch.setattr(
        jira, "load_jira_connection", lambda *args: pytest.fail("should not connect")
    )
    args = ["jira", "--config", str(config), "--connection", "jira"]
    if structured:
        args.append("--json")
    assert main(args) == 1
    captured = capsys.readouterr()
    message = json.loads(captured.out)["error"] if structured else captured.err
    assert "exactly one" in message


@pytest.mark.parametrize("structured", [False, True])
def test_jira_guided_delivery_rejects_general_issue_options(
    tmp_path, monkeypatch, capsys, structured
):
    from open_data_products import _guided_handoff

    config = tmp_path / "connections.yaml"
    config.write_text("version: 1\n")
    monkeypatch.setattr(
        _guided_handoff,
        "run_delivery_input",
        lambda *args: pytest.fail("must not deliver"),
    )
    args = [
        "jira",
        "deliver",
        "--input",
        str(tmp_path),
        "--connections",
        str(config),
        "--project",
        "TEST",
    ]
    if structured:
        args.append("--json")
    assert main(args) == 1
    result = capsys.readouterr()
    assert "cannot be combined" in (
        json.loads(result.out)["error"] if structured else result.err
    )


@pytest.mark.parametrize("valid", [False, True])
def test_validation_human_output_keeps_errors_warnings_and_hints(
    monkeypatch, capsys, valid
):
    from open_data_products import cli

    result = SimpleNamespace(
        spec="odps",
        kind="Product",
        version="4.1",
        valid=valid,
        errors=[] if valid else ["Missing required field"],
        warnings=["Review owner"],
        hints=["Add description"],
        to_dict=lambda: {},
    )
    monkeypatch.setattr(cli, "validate_document", lambda *a, **kw: result)
    assert main(["validate", "product.yaml"]) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert "Review owner" in out and "Add description" in out
    assert ("Validation successful!" if valid else "Missing required field") in out


def test_recipe_validation_human_output_shows_all_diagnostics(monkeypatch, capsys):
    from open_data_products import odpr

    monkeypatch.setattr(odpr, "validate_odpr_document", lambda *a: {"kind": "Recipe"})
    monkeypatch.setattr(
        odpr,
        "validate_recipe",
        lambda *a, **kw: {
            "recipe": {"id": "sample"},
            "valid": False,
            "errors": ["Invalid step"],
            "warnings": ["Check provider"],
        },
    )
    assert main(["recipe", "validate", "recipe.yaml"]) == 1
    out = capsys.readouterr().out
    assert "Invalid step" in out and "Check provider" in out and "Valid: False" in out


def test_recipe_starter_catalog_reports_errors_and_warnings(monkeypatch, capsys):
    from open_data_products import odpr

    monkeypatch.setattr(
        odpr,
        "check_starter_catalog",
        lambda **kw: {
            "catalog": "catalog.yaml",
            "valid": False,
            "errors": ["Missing recipe"],
            "warnings": ["Check version"],
        },
    )
    assert main(["recipe", "starter-catalog-check"]) == 1
    out = capsys.readouterr().out
    assert "Missing recipe" in out and "Check version" in out and "Valid: False" in out


def test_human_explain_references_and_resources(capsys):
    from pathlib import Path
    import open_data_products

    graph = (
        Path(open_data_products.__file__).parent
        / "odpg"
        / "data"
        / "graph"
        / "graph.yaml"
    )
    assert main(["explain", str(graph)]) == 0
    assert capsys.readouterr().out
    assert main(["refs", str(graph)]) == 0
    assert " -> " in capsys.readouterr().out
    assert main(["resources"]) == 0
    assert "\t" in capsys.readouterr().out


@pytest.mark.parametrize("domain", ["recipes", "integrations", "generation"])
def test_config_print_outputs_selected_file_without_modifying_it(
    tmp_path, capsys, domain
):
    config = tmp_path / "config.yaml"
    content = "marker: preserved\n"
    config.write_text(content)
    assert main(["config", domain, "--config", str(config), "--print"]) == 0
    assert capsys.readouterr().out == content
    assert config.read_text() == content


@pytest.mark.parametrize("valid", [False, True])
def test_config_check_human_reports_errors_warnings_and_exit_code(
    monkeypatch, capsys, valid
):
    from open_data_products import generation

    monkeypatch.setattr(
        generation,
        "validate_config",
        lambda *args: {
            "domain": "generation",
            "config_path": "settings.yaml",
            "valid": valid,
            "errors": [] if valid else ["invalid provider"],
            "warnings": ["review model"],
        },
    )
    assert main(["config", "generation", "--check"]) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert "review model" in out and f"Valid: {valid}" in out
    if not valid:
        assert "invalid provider" in out


def test_handover_validation_human_output_without_optional_fields(monkeypatch, capsys):
    from open_data_products import _openspec_validation

    result = {
        "status": "passed",
        "cli_version": "1.0",
        "cli_validation": "passed",
        "reason": None,
        "installation_guidance": None,
        "issues": ["unexpected non-mapping issue"],
        "scope": "Structural validation only",
    }
    monkeypatch.setattr(
        _openspec_validation, "validate_openspec_handover", lambda path: result
    )
    assert main(["handover", "validate", "--input", "workspace"]) == 0
    out = capsys.readouterr().out
    assert "OpenSpec validation: passed" in out and "Structural validation only" in out


def test_odpv_summary_human_reports_invalid_custom_vocabulary(tmp_path, capsys):
    source = tmp_path / "invalid.yaml"
    source.write_text("sections: []\n")
    assert main(["odpv-summary", str(source)]) == 1
    out = capsys.readouterr()
    assert "ODPV Vocabulary:" in out.out
    assert "- " in out.out
