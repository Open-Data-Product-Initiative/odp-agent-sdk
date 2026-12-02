"""Bridge to the optional Databricks integration."""

import importlib
import sys

try:
    _module = importlib.import_module(
        "open_data_products_databricks._databricks_workspace"
    )
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products_databricks":
        raise
    raise ImportError(
        "Databricks integration requires the optional extra: "
        "pip install 'open-data-products[databricks]'"
    ) from None

sys.modules[__name__] = _module
