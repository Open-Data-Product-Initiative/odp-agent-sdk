"""Translate OpenDataProducts.org ODPS products into Ontos proposals."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List
import json

from ..agent import validate_document
from .config import IntegrationError


@dataclass(frozen=True)
class OntosProductMapping:
    """A proposed payload and source paths not represented by it."""

    payload: Dict[str, object]
    unmapped: List[str]
    preserved: List[str]
    warnings: List[str]


SOURCE_PROPERTIES = {
    "visibility": "odpSourceVisibility",
    "status": "odpSourceStatus",
    "type": "odpSourceType",
    "valueProposition": "odpSourceValueProposition",
}
SOURCE_DOCUMENT_PROPERTY = "odpSourceOdps41"
SOURCE_DOCUMENT_PROPERTIES = {"4.1": SOURCE_DOCUMENT_PROPERTY, "4.2": "odpSourceOdps42"}
MAX_SOURCE_BYTES = 1024 * 1024


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Unsupported ODPS value")


def _check_json_keys(value):
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Non-string ODPS object key")
        for child in value.values():
            _check_json_keys(child)
    elif isinstance(value, list):
        for child in value:
            _check_json_keys(child)
    elif isinstance(value, tuple):
        raise ValueError("Unsupported ODPS array type")


def restore_odps(product):
    """Reconstruct preserved ODPS and reflect the native name and description."""
    properties = (
        product.get("customProperties") or product.get("custom_properties") or []
    )
    snapshots = [
        p.get("value")
        for p in properties
        if isinstance(p, dict)
        and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
    ]
    if len(snapshots) != 1 or not isinstance(snapshots[0], str):
        raise IntegrationError(
            "No unique preserved ODPS source is available for this Ontos product"
        )
    try:
        doc = json.loads(snapshots[0])
        details = doc["product"]["details"]["en"]
        source_ids = [
            p.get("value")
            for p in properties
            if isinstance(p, dict) and p.get("property") == "odpSourceProductId"
        ]
        if len(source_ids) != 1 or details["productID"] != source_ids[0]:
            raise ValueError("Source identity mismatch")
        for field, name in SOURCE_PROPERTIES.items():
            values = [
                p.get("value")
                for p in properties
                if isinstance(p, dict) and p.get("property") == name
            ]
            if (
                field in details and (len(values) != 1 or values[0] != details[field])
            ) or (field not in details and values):
                raise IntegrationError(
                    "Ontos source metadata differs from the preserved ODPS document; resolve the conflict before exporting"
                )
        if not isinstance(product.get("name"), str) or not product["name"]:
            raise ValueError("Missing native name")
        details["name"] = product["name"]
        description = product.get("description")
        purpose = description.get("purpose") if isinstance(description, dict) else None
        if purpose is None:
            details.pop("description", None)
        elif isinstance(purpose, str):
            details["description"] = purpose
        else:
            raise ValueError("Invalid native description")
        result = validate_document(doc)
        if (
            not result.valid
            or result.spec != "odps"
            or result.version not in SOURCE_DOCUMENT_PROPERTIES
        ):
            raise ValueError("Invalid preserved source")
        snapshot_property = next(
            p["property"]
            for p in properties
            if isinstance(p, dict)
            and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
        )
        if snapshot_property != SOURCE_DOCUMENT_PROPERTIES[result.version]:
            raise ValueError("Source version does not match preservation property")
        return doc
    except (ValueError, TypeError, KeyError, AttributeError):
        raise IntegrationError(
            "Preserved ODPS source is invalid or does not match the Ontos product"
        ) from None


def restore_odps_41(product):
    """Reconstruct a preserved ODPS 4.1 product."""
    doc = restore_odps(product)
    if validate_document(doc).version != "4.1":
        raise IntegrationError("Preserved source is not ODPS 4.1")
    return doc


def map_odps_to_ontos(document: dict) -> OntosProductMapping:
    """Map supported English product details without inventing lifecycle status."""
    result = validate_document(document)
    if (
        not result.valid
        or result.spec != "odps"
        or result.version not in SOURCE_DOCUMENT_PROPERTIES
    ):
        raise IntegrationError(
            "A valid OpenDataProducts.org ODPS 4.1 or 4.2 product is required"
        )
    product = document["product"]
    details = product["details"].get("en")
    if not isinstance(details, dict):
        raise IntegrationError("English product details are required for Ontos mapping")
    payload = {
        "apiVersion": "v1.0.0",
        "kind": "DataProduct",
        "id": details["productID"],
        "name": details["name"],
        "status": "draft",
        "customProperties": [
            {"property": "odpSourceProductId", "value": details["productID"]}
        ],
    }
    try:
        _check_json_keys(document)
        snapshot = json.dumps(
            document,
            ensure_ascii=False,
            sort_keys=True,
            default=_json_value,
            allow_nan=False,
            separators=(",", ":"),
        )
        size = len(snapshot.encode("utf-8"))
    except (TypeError, ValueError, RecursionError, UnicodeError):
        raise IntegrationError("ODPS source cannot be safely preserved") from None
    if size > MAX_SOURCE_BYTES:
        raise IntegrationError("ODPS source exceeds the 1 MiB Ontos preservation limit")
    payload["customProperties"].append(
        {
            "property": SOURCE_DOCUMENT_PROPERTIES[result.version],
            "value": snapshot,
            "description": "Complete OpenDataProducts.org ODPS "
            + result.version
            + " source metadata; not an Ontos native product model.",
        }
    )
    mapped = {"productID", "name"}
    if "description" in details:
        payload["description"] = {"purpose": details["description"]}
        mapped.add("description")
    preserved = []
    for field, prop in SOURCE_PROPERTIES.items():
        if field in details:
            payload["customProperties"].append(
                {
                    "property": prop,
                    "value": details[field],
                    "description": "Source-declared ODPS metadata; not an Ontos control.",
                }
            )
            mapped.add(field)
            preserved.append("product.details.en." + field)
    unmapped = ["product." + key for key in product if key != "details"]
    unmapped.extend(
        "product.details." + language
        for language in product["details"]
        if language != "en"
    )
    unmapped.extend("product.details.en." + key for key in details if key not in mapped)
    return OntosProductMapping(
        payload=payload,
        unmapped=sorted(unmapped),
        preserved=sorted(preserved),
        warnings=[
            "Ontos status is proposed as draft; source lifecycle status is not mapped.",
            "Source visibility, status, type and value proposition are preserved as metadata, not applied as Ontos access or lifecycle controls.",
            "Ontos assigns its own identifier; retain the returned ID for later operations.",
            "Description is mapped to purpose and may not have identical meaning.",
            "The complete ODPS source is stored in an Ontos custom property and is visible to users with access to that property.",
        ],
    )


def map_odps_41_to_ontos(document: dict) -> OntosProductMapping:
    """Map a validated ODPS 4.1 product to Ontos."""
    result = validate_document(document)
    if not result.valid or result.spec != "odps" or result.version != "4.1":
        raise IntegrationError(
            "A valid OpenDataProducts.org ODPS 4.1 product is required"
        )
    return map_odps_to_ontos(document)
