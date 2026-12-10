"""The free SDK handles a missing professional LLM workflow clearly."""

import sys
import pytest
from open_data_products.cli import main
from open_data_products_semantics import core


def test_llm_cli_requires_professional_before_any_network(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "professional_semantics", None)
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "missing.json",
                "--output",
                "report.json",
                "--llm",
            ]
        )
        == 1
    )
    assert (
        "--llm requires the professional-semantics extension" in capsys.readouterr().err
    )


def test_llm_python_api_requires_professional_before_search(monkeypatch):
    monkeypatch.setitem(sys.modules, "professional_semantics", None)
    with pytest.raises(ValueError, match="professional-semantics"):
        core.analyze_two_stage(
            {"x": 1},
            "https://example.test",
            lambda x: pytest.fail("network"),
            lambda x, y: pytest.fail("network"),
            review=lambda a, b: {},
        )


def test_llm_denied_before_any_network(monkeypatch, capsys):
    from types import SimpleNamespace
    from open_data_products import IntegrationError

    def denied():
        raise IntegrationError("License denied")

    fake = SimpleNamespace(clear_authorization=lambda: None, get_llm_workflow=denied)
    monkeypatch.setitem(sys.modules, "professional_semantics", fake)
    assert (
        main(
            [
                "semantics",
                "analyze",
                "--payload",
                "missing.json",
                "--output",
                "report.json",
                "--llm",
            ]
        )
        == 1
    )
    assert "License denied" in capsys.readouterr().err
