"""Verify the SDK explains how to obtain its optional external extension."""

from open_data_products import _semantics_cli
from open_data_products.cli import main


def test_missing_extension_points_to_its_source(monkeypatch, capsys):
    def missing(name):
        raise ModuleNotFoundError(name="open_data_products_semantics")

    monkeypatch.setattr(_semantics_cli.importlib, "import_module", missing)
    assert main(["semantics", "search", "--term", "wheat"]) == 1
    assert (
        "github.com/Open-Data-Product-Initiative/open-semantics"
        in capsys.readouterr().err
    )
