"""Compatibility bridge to the OpenMetadata extension."""

import importlib
import sys

try:
    _module = importlib.import_module("open_data_products_openmetadata.create")
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products_openmetadata":
        raise
    from .config import IntegrationError
    from ._source import (
        UnknownCreateOutcome,
        _load_unambiguous_yaml,
        _resolve_product_contract,
    )

    def __getattr__(name):
        if name.startswith("__"):
            raise AttributeError(name)

        class UnavailableOpenMetadata(
            IntegrationError if name.startswith("Unknown") else object
        ):
            def __init__(self, *args, **kwargs):
                raise IntegrationError(
                    "Install OpenMetadata support with pip install 'open-data-products[openmetadata]'"
                )

        return UnavailableOpenMetadata

else:
    sys.modules[__name__] = _module
