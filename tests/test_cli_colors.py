"""Terminal colors preserve plain and machine-readable CLI output."""

import json
from pathlib import Path
import sys

import pytest

from open_data_products.cli import main
from open_data_products.cli_core import color_status, print_error_payload


@pytest.fixture
def terminal(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)


def test_shared_colors_and_error_json(terminal, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    assert color_status("ok", "passed") == "\x1b[32mok\x1b[0m"
    assert color_status("warn", "warning") == "\x1b[33mwarn\x1b[0m"
    print_error_payload("broken", as_json=False)
    assert "\x1b[31mbroken\x1b[0m" in capsys.readouterr().err
    print_error_payload("broken", as_json=True)
    result = capsys.readouterr()
    assert json.loads(result.out)["error"] == "broken" and "\x1b" not in result.out
    monkeypatch.setenv("NO_COLOR", "1")
    assert color_status("ok", "passed") == "ok"
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert color_status("warn", "warning") == "warn"


def test_validation_color_and_json(terminal, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    fixture = (
        Path(__file__).resolve().parents[1]
        / "examples/apps/pricing_402_builder/priced_product.yaml"
    )
    assert main(["validate", str(fixture)]) == 0
    assert "\x1b[32mValidation successful!\x1b[0m" in capsys.readouterr().out
    assert main(["validate", str(fixture), "--json"]) == 0
    output = capsys.readouterr().out
    assert json.loads(output)["valid"] is True and "\x1b" not in output


def test_parser_and_extension_status_color(terminal, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    with pytest.raises(SystemExit):
        main(["validate"])
    assert "\x1b[31m" in capsys.readouterr().err
    assert main(["config", "extensions", "list"]) == 0
    output = capsys.readouterr().out
    assert "\x1b[33m" in output or "\x1b[32m" in output


def test_pretty_setting_persists_and_controls_colors(terminal, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert main(["config", "pretty", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"pretty": True}
    assert main(["config", "pretty", "false"]) == 0
    assert "pretty: false" in capsys.readouterr().out
    assert color_status("ok", "passed") == "ok"
    assert main(["config", "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["pretty"] is False
    assert main(["config", "pretty", "true", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"pretty": True}
    assert color_status("ok", "passed") == "\x1b[32mok\x1b[0m"
    monkeypatch.setenv("NO_COLOR", "1")
    assert color_status("ok", "passed") == "ok"


def test_pretty_setting_preserves_other_values_and_rejects_invalid(terminal, capsys):
    directory = Path(".open-data-products")
    directory.mkdir()
    path = directory / "settings.yaml"
    path.write_text("other: retained\npretty: true\n")
    assert main(["config", "pretty", "false"]) == 0
    assert "other: retained" in path.read_text()
    path.write_text("pretty: invalid\n")
    capsys.readouterr()
    assert main(["config", "pretty", "true", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["kind"] == "Error"
    assert path.read_text() == "pretty: invalid\n"
