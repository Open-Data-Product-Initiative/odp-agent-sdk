"""Cross-command error responses have one machine-readable contract."""

import json

import pytest

from open_data_products.cli import main


def assert_error(output, expected):
    payload = json.loads(output.out)
    assert payload["kind"] == "Error"
    assert payload["valid"] is False
    assert isinstance(payload["spec"], str) and payload["spec"]
    assert expected in payload["error"]
    return payload


@pytest.mark.parametrize(
    "args,expected",
    [
        (
            ["openmetadata", "products", "list", "--config", "missing.yaml", "--json"],
            "configuration",
        ),
        (
            ["openmetadata", "api", "list", "--config", "missing.yaml", "--json"],
            "configuration",
        ),
        (
            [
                "databricks",
                "ontos",
                "products",
                "list",
                "--config",
                "missing.yaml",
                "--json",
            ],
            "configuration",
        ),
        (["config", "extensions", "add", "--json"], "extensions list"),
        (["okf-import", "missing", "--output", "output", "--json"], "import error"),
        (["portfolio", "discover-dcat", "missing.ttl", "--json"], "does not exist"),
        (["recipe", "init", "unknown-starter", "--json"], "not found"),
    ],
)
def test_cli_errors_share_json_contract_without_stderr(
    tmp_path, monkeypatch, capsys, args, expected
):
    monkeypatch.chdir(tmp_path)
    assert main(args) == 1
    out = capsys.readouterr()
    assert_error(out, expected)
    assert not out.err


@pytest.mark.parametrize(
    "args",
    [
        ["databricks", "ontos", "products", "get", "--json"],
        ["openmetadata", "products", "get", "--id", "wrong", "--unknown", "--json"],
        ["generate", "--kind", "bad-kind", "--json"],
    ],
)
def test_argparse_errors_use_json_contract_and_exit_two(capsys, args):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert_error(output, "")
    assert not output.err


def test_generate_configuration_error_has_json_contract(monkeypatch, capsys):
    from open_data_products import _config_setup, generation

    monkeypatch.setattr(
        _config_setup, "require_llm_configuration", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kw: (_ for _ in ()).throw(ValueError("Invalid provider")),
    )
    assert main(["generate", "--kind", "signal", "--json"]) == 1
    assert_error(capsys.readouterr(), "Invalid provider")


@pytest.mark.parametrize(
    "args,code,message",
    [
        (["validate", "missing.yaml", "--json"], 1, "missing.yaml"),
        (
            ["product", "wrap-contract", "--output", "product.yaml", "--json"],
            1,
            "requires --input",
        ),
        (
            [
                "jira",
                "search",
                "project = TEST",
                "--config",
                "missing-jira.yaml",
                "--json",
            ],
            1,
            "Cannot read Jira",
        ),
        (
            ["generate", "first", "--input", "second", "--kind", "signal", "--json"],
            2,
            "either positional",
        ),
        (
            ["generate", "--kind", "signal", "--odps-version", "4.1", "--json"],
            1,
            "requires --kind odps-product",
        ),
    ],
)
def test_execution_errors_follow_contract_before_writes_or_provider_setup(
    tmp_path, monkeypatch, capsys, args, code, message
):
    from open_data_products import _config_setup

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        _config_setup,
        "require_llm_configuration",
        lambda *a, **kw: pytest.fail("provider setup not needed"),
    )
    assert main(args) == code
    assert_error(capsys.readouterr(), message)
    assert not (tmp_path / "product.yaml").exists()


def test_invalid_agent_arguments_emit_structured_error_without_json_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["databricks", "ontos", "products", "delete", "--mode", "agent"])
    assert exc.value.code == 2
    result = capsys.readouterr()
    assert_error(result, "--id")
    assert not result.err


def test_generation_failure_reports_json_without_losing_message(monkeypatch, capsys):
    from types import SimpleNamespace
    from open_data_products import _config_setup, generation

    monkeypatch.setattr(
        _config_setup, "require_llm_configuration", lambda *a, **kw: None
    )
    settings = SimpleNamespace(
        input_path="in",
        output_path="out",
        provider="test",
        provider_type="test",
        model="test",
        base_url=None,
        prompt_path=None,
    )
    monkeypatch.setattr(
        generation, "resolve_generation_settings", lambda **kw: settings
    )
    monkeypatch.setattr(
        generation, "create_generation_client", lambda settings: object()
    )
    monkeypatch.setattr(
        generation,
        "generate_local_artifacts_for_kind",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("provider unavailable")),
    )
    assert main(["generate", "--kind", "signal", "--json"]) == 1
    out = capsys.readouterr()
    assert_error(out, "provider unavailable")
    assert not out.err


def test_graph_build_exception_retains_errors_and_output_in_common_envelope(
    monkeypatch, capsys, tmp_path
):
    from open_data_products import _config_setup, generation

    monkeypatch.setattr(
        _config_setup, "require_llm_configuration", lambda *a, **kw: None
    )
    monkeypatch.setattr(
        generation,
        "resolve_generation_settings",
        lambda **kw: (_ for _ in ()).throw(ValueError("provider missing")),
    )
    output = tmp_path / "graph.yaml"
    assert main(["odpg-build", str(tmp_path), "--output", str(output), "--json"]) == 1
    payload = assert_error(capsys.readouterr(), "provider missing")
    assert payload["spec"] == "odpg" and payload["errors"] == ["provider missing"]
    assert payload["output"] == str(output) and not output.exists()


def test_human_argument_errors_keep_usage_on_stderr(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["databricks", "ontos", "products", "get"])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert "usage:" in output.err and "--id" in output.err
    assert not output.out


def test_console_invocation_emits_machine_readable_argument_error():
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "open_data_products.cli",
            "databricks",
            "ontos",
            "products",
            "get",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["kind"] == "Error" and payload["valid"] is False
    assert "--id" in payload["error"]
    assert result.stderr == ""
