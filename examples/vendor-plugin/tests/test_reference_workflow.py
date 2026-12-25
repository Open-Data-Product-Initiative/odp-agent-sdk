"""Example vendor acceptance cases for the existing Maysano reference wheel."""

import json
import subprocess


def test_reference_plugin_greets_without_a_store_account(tmp_path):
    result = subprocess.run(
        ["reference-plugin", "greet", "Ada"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "Hello, Ada!"


def test_reference_plugin_reports_its_own_setup(tmp_path):
    result = subprocess.run(
        ["reference-plugin", "setup", "--json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    record = json.loads(result.stdout)
    assert record["plugin"] == "reference-plugin"
    assert record["ok"] is True
