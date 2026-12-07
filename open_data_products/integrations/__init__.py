"""Versioned platform connection configuration and adapters."""

from .adapter import PlatformAdapter, open_integration
from .datahub import DataHubAdapter
from .config import (
    ConfigurationError,
    ConnectionProfile,
    IntegrationConfig,
    IntegrationError,
    load_integration_config,
)
from .openmetadata import (
    PlatformError,
    ProductPage,
    ProductSearchPage,
    ProductResult,
    Provenance,
    UnsupportedOperation,
)

_OPTIONAL_RESULTS = {
    "create": ("CreateResult", "CreateReview", "UnknownCreateOutcome"),
    "delete": ("DeleteResult", "DeleteReview", "UnknownDeleteOutcome"),
    "domains": (
        "DomainCreateResult",
        "DomainCreateReview",
        "UnknownDomainCreateOutcome",
    ),
    "contracts": (
        "ContractImportResult",
        "ContractImportReview",
        "UnknownContractImportOutcome",
    ),
    "update": ("UnknownUpdateOutcome", "UpdateResult", "UpdateReview"),
    "_comparison": ("FieldComparison", "ProductComparison"),
}

__all__ = [
    "ConfigurationError",
    "CreateResult",
    "CreateReview",
    "DeleteResult",
    "DeleteReview",
    "DomainCreateResult",
    "DomainCreateReview",
    "ContractImportResult",
    "ContractImportReview",
    "ConnectionProfile",
    "IntegrationConfig",
    "IntegrationError",
    "OpenMetadataAdapter",
    "DataHubAdapter",
    "NormalizedOdpsExport",
    "PlatformAdapter",
    "PlatformError",
    "ProductPage",
    "FieldComparison",
    "ProductComparison",
    "ProductSearchPage",
    "ProductResult",
    "Provenance",
    "UnsupportedOperation",
    "UnknownCreateOutcome",
    "UnknownDeleteOutcome",
    "UnknownDomainCreateOutcome",
    "UnknownContractImportOutcome",
    "UnknownUpdateOutcome",
    "UpdateResult",
    "UpdateReview",
    "UpdatedDateChange",
    "load_integration_config",
    "open_integration",
    "normalize_openmetadata_updated_dates",
]


def __getattr__(name):
    """Load optional Databricks exports when requested."""
    for module, names in _OPTIONAL_RESULTS.items():
        if name in names:
            from importlib import import_module

            return getattr(import_module("." + module, __name__), name)
    if name in {
        "OpenMetadataAdapter",
        "NormalizedOdpsExport",
        "UpdatedDateChange",
        "normalize_openmetadata_updated_dates",
    }:
        from . import openmetadata

        return getattr(openmetadata, name)
    if name == "OntosAdapter":
        from .ontos import OntosAdapter

        return OntosAdapter
    if name in {"DatabricksMarketplaceAdapter", "UnityCatalogAdapter"}:
        from . import databricks

        return getattr(databricks, name)
    if name in {"OntosProductMapping", "map_odps_41_to_ontos", "map_odps_to_ontos"}:
        from . import _ontos_mapping

        return getattr(_ontos_mapping, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
