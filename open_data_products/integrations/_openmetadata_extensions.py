"""Bridge to the optional OpenMetadata integration."""
import importlib
import sys
try:
    _module = importlib.import_module("open_data_products_openmetadata._openmetadata_extensions")
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products_openmetadata":
        raise
    raise ImportError("Install OpenMetadata support with pip install 'open-data-products[openmetadata]'") from None
else:
    sys.modules[__name__] = _module
