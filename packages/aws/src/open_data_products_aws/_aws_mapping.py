"""Conservative AWS product metadata to ODPS mapping and comparison."""

import json
from typing import Any, Dict, List

from open_data_products.agent import validate_document
from open_data_products.odps._iso_codes import ISO_639_1
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations._source import _load_unambiguous_yaml

_SCHEMA = "https://opendataproducts.org/v4.2/schema/odps.json"
_MAX_SOURCE_BYTES = 5 * 1024 * 1024
_MAX_FIELDS = 5000
_MAX_ASSETS = 100


def _language(language: str) -> str:
    if not isinstance(language, str) or language not in ISO_639_1:
        raise IntegrationError("Select an ISO 639-1 language code, such as en or fi")
    return language


def _pointer(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _source_document(source: Any) -> Dict[str, Any]:
    if isinstance(source, str):
        try:
            size = len(source.encode("utf-8"))
        except UnicodeError:
            raise IntegrationError("ODPS source cannot be safely compared") from None
        if size > _MAX_SOURCE_BYTES:
            raise IntegrationError("ODPS source exceeds the 5 MiB limit")
        source = _load_unambiguous_yaml(source)
    if not isinstance(source, dict):
        raise IntegrationError("ODPS source must be a document mapping")
    try:
        # Reject non-string keys, cycles, non-JSON values and excessive nesting.
        def check(value, depth=0):
            if depth > 64:
                raise ValueError("depth")
            if isinstance(value, dict):
                for key, item in value.items():
                    if not isinstance(key, str):
                        raise ValueError("key")
                    check(item, depth + 1)
            elif isinstance(value, list):
                for item in value:
                    check(item, depth + 1)

        check(source)
        encoded = json.dumps(source, ensure_ascii=False, allow_nan=False).encode(
            "utf-8"
        )
        if len(encoded) > _MAX_SOURCE_BYTES:
            raise IntegrationError("ODPS source exceeds the 5 MiB limit")
        return json.loads(encoded)
    except IntegrationError:
        raise
    except (TypeError, ValueError, RecursionError, UnicodeError):
        raise IntegrationError("ODPS source cannot be safely compared") from None


def _evidence(adapter: Any, product_id: str, revision: Any = None) -> Dict[str, Any]:
    result = adapter.get_product(product_id=product_id, revision=revision)
    product = result.get("product")
    if not isinstance(product, dict):
        raise IntegrationError("AWS returned an invalid product")
    items = product.get("items")
    assets = []
    if isinstance(items, list):
        for item in items[:_MAX_ASSETS]:
            if isinstance(item, dict):
                assets.append(
                    {
                        key: item[key]
                        for key in ("identifier", "itemType", "revision")
                        if key in item
                    }
                )
    return {
        "platform": "aws",
        "region": result.get("region"),
        "domain": result.get("domain"),
        "account_id": None,
        "requested_product_id": product_id,
        "product_id": product.get("id"),
        "project_id": product.get("owningProjectId"),
        "revision": product.get("revision"),
        "asset_references": assets,
        "asset_references_complete": (
            isinstance(items, list)
            and len(items) <= _MAX_ASSETS
            and all(
                isinstance(item, dict) and isinstance(item.get("identifier"), str)
                for item in items
            )
        ),
        "asset_details_retrieved": False,
        "product": product,
    }


def _mapping(
    adapter: Any, product_id: str, language: str, revision: Any = None
) -> Dict[str, Any]:
    language = _language(language)
    evidence = _evidence(adapter, product_id, revision)
    product = evidence.pop("product")
    details: Dict[str, Any] = {}
    mappings = []
    for name in ("name", "description"):
        value = product.get(name)
        if isinstance(value, str) and value.strip():
            details[name] = value
            mappings.append(
                {
                    "source": "/" + name,
                    "target": "/product/details/" + language + "/" + name,
                    "classification": "direct",
                    "language": language,
                }
            )
    draft = {
        "schema": _SCHEMA,
        "version": "4.2",
        "product": {"details": {language: details}},
    }
    validation = validate_document(draft).to_dict()
    missing = [
        name
        for name in ("name", "productID", "visibility", "status", "type")
        if name not in details
    ]
    unmapped = sorted(
        "/" + _pointer(k)
        for k in product
        if k not in {"name", "description", "ResponseMetadata"}
    )
    for key in ("name", "description"):
        if key in product and key not in details:
            unmapped.append("/" + key)
    return {
        "draft": draft,
        "validation": validation,
        "provenance": evidence,
        "mapping": mappings,
        "missing_required_fields": [
            "/product/details/" + language + "/" + x for x in missing
        ],
        "unmapped_aws_fields": sorted(unmapped),
        "warnings": [
            "The selected language is supplied by the user; AWS text has no verified language tag.",
            "AWS identifiers, revision, lifecycle state, asset references, forms and glossary terms are not mapped to ODPS business fields.",
            "Asset details and Glue schemas are not retrieved by this operation; no lossless round trip or approval is implied.",
            "The AWS account was not resolved by this product read; use connection diagnostics when needed.",
        ],
        "complete": False,
    }


def draft_product(
    adapter: Any, *, product_id: str, language: str, revision: Any = None
) -> Dict[str, Any]:
    """Create a partial ODPS 4.2 draft from one AWS product read."""
    return _mapping(adapter, product_id, language, revision)


def compare_product(
    adapter: Any, source: Any, *, product_id: str, language: str, revision: Any = None
) -> Dict[str, Any]:
    """Compare supported ODPS fields to one AWS product read."""
    language = _language(language)
    document = _source_document(source)
    try:
        validation = validate_document(document).to_dict()
    except (TypeError, ValueError, AttributeError, RecursionError):
        raise IntegrationError("Comparison requires an ODPS 4.2 document") from None
    if validation.get("spec") != "odps" or validation.get("version") != "4.2":
        raise IntegrationError("Comparison requires an ODPS 4.2 document")
    result = _mapping(adapter, product_id, language, revision)
    source_product = document.get("product")
    source_details = (
        source_product.get("details") if isinstance(source_product, dict) else None
    )
    source_details = (
        source_details.get(language) if isinstance(source_details, dict) else None
    )
    source_details = source_details if isinstance(source_details, dict) else {}
    aws_details = result["draft"]["product"]["details"][language]
    fields = []
    compared = set()
    for key in ("name", "description"):
        path = "/product/details/" + language + "/" + key
        compared.add(path)
        a, b = key in source_details, key in aws_details
        status = (
            "match"
            if a and b and source_details[key] == aws_details[key]
            else (
                "different"
                if a and b
                else "source_only" if a else "aws_only" if b else "missing"
            )
        )
        fields.append(
            {
                "path": path,
                "aws_path": "/" + key,
                "status": status,
                "source_value": source_details.get(key),
                "aws_value": aws_details.get(key),
            }
        )
    omitted: List[str] = []

    def visit(value: Any, path: str) -> None:
        if len(omitted) >= _MAX_FIELDS:
            raise IntegrationError("ODPS source contains too many fields to compare")
        if isinstance(value, dict) and value:
            for key in sorted(value):
                visit(value[key], path + "/" + _pointer(key))
        elif isinstance(value, list) and value:
            for i, item in enumerate(value):
                visit(item, path + "/" + str(i))
        elif path not in compared and path not in ("/schema", "/version"):
            omitted.append(path or "/")

    visit(document, "")
    return {
        "source_validation": validation,
        "provenance": result["provenance"],
        "fields": fields,
        "uncompared_source_fields": omitted,
        "unmapped_aws_fields": result["unmapped_aws_fields"],
        "warnings": result["warnings"]
        + [
            "Only mapped text fields are compared; all other source fields are unverified."
        ],
    }
