"""Offline diagnostics CLI behavior and privacy boundaries."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from open_data_products.cli import main
from open_data_products import _diagnostics


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", raising=False)
    monkeypatch.setenv(
        "OPEN_DATA_PRODUCTS_ACTIVITY_LOG_PATH", str(tmp_path / "activity.log")
    )
    monkeypatch.setattr(
        socket.socket, "connect", lambda *a, **k: pytest.fail("network access")
    )
    monkeypatch.setattr(
        socket.socket, "connect_ex", lambda *a, **k: pytest.fail("network access")
    )
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: pytest.fail("DNS access")
    )
    return tmp_path


def test_json_contract_and_read_only(isolated, capsys):
    assert main(["diagnostics", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == 1
    assert [item["id"] for item in payload["checks"]] == [
        "sdk.version",
        "runtime.python",
        "dependencies.required",
        "dependencies.optional",
        "config.generation",
        "config.integrations",
        "network.connectivity",
    ]
    assert all(
        set(item)
        == {"id", "category", "status", "summary", "details", "suggested_action"}
        for item in payload["checks"]
    )
    assert payload["summary"]["skipped"] >= 3
    assert not list(isolated.iterdir())


def test_invalid_config_is_safe_and_actionable(isolated, capsys):
    (isolated / "generation.config.yaml").write_text("secret: [private-token\n")
    (isolated / "connections.yaml").write_text(
        "secret: https://private.example/token\n"
    )
    before = {p.name: p.read_bytes() for p in isolated.iterdir()}
    assert main(["diagnostics", "--json"]) == 1
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err
    result = json.loads(captured.out)
    failures = [item for item in result["checks"] if item["status"] == "failed"]
    assert len(failures) == 2
    assert all(
        item["suggested_action"]["command"] == "open-data-products config setup"
        for item in failures
    )
    assert all(item["suggested_action"]["reason"] for item in failures)
    assert before == {p.name: p.read_bytes() for p in isolated.iterdir()}


def test_human_and_json_same_checks(isolated, capsys):
    assert main(["diagnostics"]) == 0
    human = capsys.readouterr().out
    assert main(["diagnostics", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    for check in result["checks"]:
        assert check["summary"] in human


@pytest.mark.parametrize(
    "argv",
    [
        ["diagnostics", "--bad-secret"],
        ["diagnostics", "--json", "--bad-secret"],
        ["diagnostics", "--", "--json", "private-secret"],
    ],
)
def test_parse_failures_do_not_log_or_echo(isolated, capsys, argv):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert "secret" not in output.out + output.err
    assert "diagnostics --help" in output.out + output.err
    assert not list(isolated.iterdir())


def test_other_parse_failure_still_logged(isolated):
    with pytest.raises(SystemExit):
        main(["validate", "diagnostics", "--bad"])
    assert (isolated / "activity.log").exists()


def test_unexpected_failure_sanitized(isolated, monkeypatch, capsys):
    def fail():
        raise ValueError("private-token https://example.invalid")

    monkeypatch.setattr(_diagnostics, "run_diagnostics", fail)
    assert main(["diagnostics", "--json"]) == 1
    output = capsys.readouterr()
    assert "private-token" not in output.out + output.err
    error = json.loads(output.out)
    assert error["kind"] == "Error" and error["suggested_command"]
    assert not list(isolated.iterdir())


def test_missing_dependency_and_optional_detection(isolated, monkeypatch):
    monkeypatch.setattr(_diagnostics, "_requirements", lambda: (True, 1, 0))
    result = _diagnostics.run_diagnostics()
    dependency = next(c for c in result["checks"] if c["id"] == "dependencies.required")
    assert dependency["status"] == "failed"
    assert dependency["suggested_action"]["command"].startswith("python -m pip install")
    assert (
        next(c for c in result["checks"] if c["id"] == "dependencies.optional")[
            "status"
        ]
        == "passed"
    )


def test_missing_import_before_cli_startup(isolated):
    repo = Path(__file__).resolve().parents[1]
    script = """import builtins, runpy\noriginal = builtins.__import__\ndef blocked(name, *args, **kwargs):\n    if name == 'yaml': raise ImportError('blocked required import')\n    return original(name, *args, **kwargs)\nbuiltins.__import__ = blocked\nsys_argv = __import__('sys').argv\nsys_argv[:] = ['open-data-products', 'diagnostics', '--json']\nrunpy.run_module('open_data_products.cli', run_name='__main__')\n"""
    env = dict(os.environ, PYTHONPATH=str(repo), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=isolated,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "blocked required import" in proc.stderr
    assert not proc.stdout
    assert not list(isolated.iterdir())


def test_dependency_versions_and_optional_states(isolated, monkeypatch):
    from open_data_products import _optional_extensions

    class Distribution:
        metadata = {"Requires-Python": ">=3.8.1"}
        requires = ["demo>=2", 'optional>=1; extra == "email"']

    monkeypatch.setattr(
        _diagnostics.metadata, "distribution", lambda name: Distribution()
    )
    monkeypatch.setattr(_diagnostics.metadata, "version", lambda name: "1.0")
    monkeypatch.setattr(
        _optional_extensions,
        "extension_status",
        lambda: [
            {"name": name, "status": s}
            for name, s in zip(
                ("databricks", "mcp", "contracts", "dev"),
                (
                    "detected",
                    "not detected",
                    "not supported by this Python version",
                    "not verifiable",
                ),
            )
        ],
    )
    result = _diagnostics.run_diagnostics()
    checks = {item["id"]: item for item in result["checks"]}
    assert checks["dependencies.required"]["details"] == {
        "missing": 0,
        "incompatible": 1,
    }
    assert checks["dependencies.optional"]["details"] == {
        "detected": 1,
        "not detected": 1,
        "not supported by this Python version": 1,
        "not verifiable": 1,
        "extensions": [
            {"name": "databricks", "status": "detected"},
            {"name": "mcp", "status": "not detected"},
            {
                "name": "contracts",
                "status": "not supported by this Python version",
                "suggested_action": _diagnostics._optional_detail(
                    {
                        "name": "contracts",
                        "status": "not supported by this Python version",
                    }
                )["suggested_action"],
            },
            {"name": "dev", "status": "not verifiable"},
        ],
    }
    assert result["summary"]["failed"] == 1


def test_credential_identifiers_and_values_are_not_displayed(
    isolated, capsys, monkeypatch
):
    (isolated / "connections.yaml").write_text(
        "version: 1\nconnections:\n  private_name:\n    platform: jira_cloud\n"
        "    base_url: https://private.example\n    auth:\n      type: basic_env\n"
        "      email_env: PRIVATE_EMAIL\n      token_env: PRIVATE_TOKEN\n"
    )
    monkeypatch.setenv("PRIVATE_TOKEN", "secret_value")
    assert main(["diagnostics", "--json"]) == 0
    out = capsys.readouterr()
    for sensitive in (
        "private_name",
        "private.example",
        "PRIVATE_EMAIL",
        "PRIVATE_TOKEN",
        "secret_value",
    ):
        assert sensitive not in out.out + out.err
    assert not (isolated / "activity.log").exists()


def test_existing_log_and_environment_unchanged(isolated, capsys):
    log = isolated / "activity.log"
    log.write_text("existing event\n")
    environment = dict(os.environ)
    assert main(["diagnostics", "--json"]) == 0
    assert dict(os.environ) == environment
    assert log.read_text() == "existing event\n"
    assert [p.name for p in isolated.iterdir()] == ["activity.log"]
    capsys.readouterr()


def test_optional_extensions_are_listed_in_text_and_json(isolated, capsys):
    assert main(["diagnostics", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    extensions = next(
        c for c in result["checks"] if c["id"] == "dependencies.optional"
    )["details"]["extensions"]
    assert extensions
    assert main(["diagnostics"]) == 0
    text = capsys.readouterr().out
    for extension in extensions:
        assert "      {:<15} {}".format(extension["name"], extension["status"]) in text


def test_unsupported_contracts_offer_python_312_guidance(isolated, capsys):
    from open_data_products import _optional_extensions

    original = _optional_extensions.extension_status
    try:
        _optional_extensions.extension_status = lambda: [
            {"name": "contracts", "status": "not supported by this Python version"}
        ]
        assert main(["diagnostics", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        detail = next(
            c for c in payload["checks"] if c["id"] == "dependencies.optional"
        )["details"]["extensions"][0]
        action = detail["suggested_action"]
        assert "below 3.13" in action["reason"]
        assert "3.12" in action["command"]
        assert "open-data-products[contracts]" in action["command"]
        assert main(["diagnostics"]) == 0
        output = capsys.readouterr().out
        assert "below 3.13" in output
        assert "executable directory to PATH" in " ".join(output.split())
        assert all(line in output for line in action["command"].splitlines())
        assert not list(isolated.iterdir())
    finally:
        _optional_extensions.extension_status = original


def test_terminal_colors_and_no_color(isolated, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    (isolated / "generation.config.yaml").write_text("invalid: [\n")
    assert main(["diagnostics"]) == 1
    output = capsys.readouterr().out
    assert "\x1b[32m[PASS]\x1b[0m" in output
    assert "\x1b[33m[SKIP]\x1b[0m" in output
    assert "\x1b[31m[FAIL]\x1b[0m" in output
    assert main(["diagnostics", "--json"]) == 1
    assert "\x1b" not in capsys.readouterr().out
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["diagnostics"]) == 1
    assert "\x1b" not in capsys.readouterr().out
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert main(["diagnostics"]) == 1
    assert "\x1b" not in capsys.readouterr().out


def test_terminal_errors_are_red(isolated, capsys, monkeypatch):
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    with pytest.raises(SystemExit):
        main(["diagnostics", "--invalid"])
    assert "\x1b[31mInvalid diagnostics arguments.\x1b[0m" in capsys.readouterr().err
    monkeypatch.setenv("NO_COLOR", "1")
    with pytest.raises(SystemExit):
        main(["diagnostics", "--invalid"])
    assert "\x1b" not in capsys.readouterr().err
