"""Bridge to the optional AWS integration."""

import importlib
import sys

try:
    _module = importlib.import_module("open_data_products_aws._aws_mapping")
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products_aws":
        raise
    from .config import IntegrationError

    class AWSDiscoveryError(IntegrationError):
        """AWS integration is unavailable."""

    class AWSDiscovery:
        """Report how to install the AWS integration."""

        def __init__(self, *args, **kwargs):
            raise IntegrationError("Install AWS support with pip install 'open-data-products[aws]'")

        @classmethod
        def from_profile(cls, profile):
            return cls(profile)
else:
    sys.modules[__name__] = _module
