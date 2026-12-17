"""Public OpenDataProducts.org ODPS mappings for Databricks Ontos."""

from ._ontos_mapping import (
    SOURCE_DOCUMENT_PROPERTIES,
    SOURCE_PROPERTIES,
    OntosProductMapping,
    map_odps_to_ontos,
    map_odps_41_to_ontos,
    restore_odps,
    restore_odps_41,
)

__all__ = [
    "SOURCE_DOCUMENT_PROPERTIES",
    "SOURCE_PROPERTIES",
    "OntosProductMapping",
    "map_odps_to_ontos",
    "map_odps_41_to_ontos",
    "restore_odps",
    "restore_odps_41",
]
