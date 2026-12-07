"""Compare ODPS documents with Ontos product metadata."""

import hashlib
import json
from datetime import datetime, timezone

from open_data_products.agent import validate_document
from ._ontos_mapping import (
    SOURCE_DOCUMENT_PROPERTIES,
    _check_json_keys,
    _json_value,
    restore_odps,
)
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations._source import _load_unambiguous_yaml

_MISSING = object()
_MAX_FIELDS = 5000
_MAX_VALUE_CHARS = 2048


class _Fields(list):
    def __init__(self):
        super().__init__()
        self.preserved_slots = []


def _display(value):
    if value is _MISSING:
        return None
    if isinstance(value, (dict, list)):
        return "present"
    if isinstance(value, str) and len(value) > _MAX_VALUE_CHARS:
        return {
            "truncated": True,
            "characters": len(value),
            "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
        }
    return value


def _field(path, source, target, evidence):
    if source is _MISSING and target is _MISSING:
        status, explanation = (
            "preserved",
            "Neither source nor platform specifies this field.",
        )
    elif source is _MISSING:
        status, explanation = (
            "removed",
            "Field exists in Ontos but is absent from the proposed source.",
        )
    elif target is _MISSING:
        status, explanation = (
            "added",
            "Field exists in the proposed source but is absent from Ontos.",
        )
    elif type(source) is type(target) and source == target:
        status, explanation = "preserved", "Values match."
    else:
        status, explanation = "changed", "Values differ."
    return {
        "path": path,
        "status": status,
        "source_value": _display(source),
        "platform_value": _display(target),
        "evidence": evidence,
        "explanation": explanation,
    }


def _compare_values(source, target, path, out, counts):
    if isinstance(source, dict) and isinstance(target, dict):
        if not source and not target:
            _record(_field(path, source, target, "preserved_odps"), out, counts)
            return
        for key in sorted(set(source) | set(target)):
            pointer = path + "/" + key.replace("~", "~0").replace("/", "~1")
            _compare_values(
                source.get(key, _MISSING),
                target.get(key, _MISSING),
                pointer,
                out,
                counts,
            )
        return
    if isinstance(source, list) and isinstance(target, list):
        if not source and not target:
            _record(_field(path, source, target, "preserved_odps"), out, counts)
            return
        for index in range(max(len(source), len(target))):
            _compare_values(
                source[index] if index < len(source) else _MISSING,
                target[index] if index < len(target) else _MISSING,
                path + "/" + str(index),
                out,
                counts,
            )
        return
    _record(_field(path or "/", source, target, "preserved_odps"), out, counts)


def _record(field, out, counts):
    counts[field["status"]] = counts.get(field["status"], 0) + 1
    if len(out) < _MAX_FIELDS:
        if field["status"] == "preserved":
            out.preserved_slots.append(len(out))
        out.append(field)
    elif field["status"] != "preserved" and out.preserved_slots:
        out[out.preserved_slots.pop()] = field


def compare_product_source(adapter, source_yaml, *, product_id):
    """Compare a proposed ODPS source with a freshly retrieved Ontos product."""
    if (
        not isinstance(source_yaml, str)
        or not source_yaml.strip()
        or len(source_yaml.encode("utf-8")) > 5 * 1024 * 1024
    ):
        raise IntegrationError("ODPS source is missing or too large")
    document = _load_unambiguous_yaml(source_yaml)
    if not isinstance(document, dict):
        raise IntegrationError("ODPS source must be a mapping")
    try:
        _check_json_keys(document)
        normalized = json.loads(
            json.dumps(
                document, ensure_ascii=False, default=_json_value, allow_nan=False
            )
        )
        validation = validate_document(normalized)
    except (TypeError, ValueError, RecursionError, UnicodeError):
        raise IntegrationError("ODPS source cannot be safely compared") from None
    if validation.spec != "odps":
        raise IntegrationError("Comparison requires an ODPS document")
    native = adapter.get_product(product_id)
    product = normalized.get("product")
    details = (
        product.get("details", {}).get("en", {})
        if isinstance(product, dict) and isinstance(product.get("details"), dict)
        else {}
    )
    details = details if isinstance(details, dict) else {}
    properties = native.get("customProperties") or native.get("custom_properties") or []
    snapshots = [
        p
        for p in properties
        if isinstance(p, dict)
        and p.get("property") in SOURCE_DOCUMENT_PROPERTIES.values()
    ]
    source_ids = [
        p.get("value")
        for p in properties
        if isinstance(p, dict) and p.get("property") == "odpSourceProductId"
    ]
    native_description = native.get("description")
    native_purpose = (
        native_description.get("purpose", _MISSING)
        if isinstance(native_description, dict)
        else _MISSING
    )
    native_fields = [
        _field(
            "/product/details/en/name",
            details.get("name", _MISSING),
            native.get("name", _MISSING),
            "native_name",
        ),
        _field(
            "/product/details/en/description",
            details.get("description", _MISSING),
            native_purpose,
            "native_description_purpose",
        ),
    ]
    if len(source_ids) == 1:
        native_fields.append(
            _field(
                "/product/details/en/productID",
                details.get("productID", _MISSING),
                source_ids[0],
                "source_id_property",
            )
        )
    else:
        native_fields.append(
            {
                "path": "/product/details/en/productID",
                "status": "unverified",
                "source_value": _display(details.get("productID", _MISSING)),
                "platform_value": None,
                "evidence": "source_id_property",
                "explanation": "A unique preserved ODPS source ID is unavailable.",
            }
        )
    warnings = [
        "Comparison reports metadata only; it does not verify business approval, actual data, access, or controls.",
        "A comparison is not an update review or an atomic conflict check; retrieve a fresh baseline and review the update before writing.",
        "Native Ontos status and permissions are not the preserved ODPS source status or visibility.",
    ]
    if len(source_ids) != 1 or source_ids[0] != details.get("productID"):
        warnings.append(
            "The source product ID does not match a unique Ontos source ID; the current ODPS update workflow will reject it."
        )
    status = "missing"
    saved = None
    if snapshots:
        try:
            saved = restore_odps(native)
            status = "available"
        except IntegrationError:
            status = "invalid"
            warnings.append(
                "Preserved ODPS source is ambiguous, invalid, or conflicts with native source metadata; inspect before updating."
            )
    else:
        warnings.append(
            "No preserved ODPS source exists; only the displayed native fields can be compared."
        )
    fields = _Fields()
    counts = {}
    if saved is not None:
        _compare_values(normalized, saved, "", fields, counts)
    else:
        fields.append(
            {
                "path": "/",
                "status": "unverified",
                "source_value": "present",
                "platform_value": None,
                "evidence": "preserved_odps",
                "explanation": "The complete preserved ODPS source is unavailable.",
            }
        )
        counts["unverified"] = 1
    total = sum(counts.values())
    if total > len(fields):
        warnings.append(
            "Field output is limited to 5000 entries; summary counts include all compared fields."
        )
    source_version = validation.version
    target_version = str(saved.get("version")) if saved is not None else None
    if (
        target_version
        and source_version
        and target_version.lstrip("vV") != source_version.lstrip("vV")
    ):
        warnings.append(
            "ODPS versions differ; Ontos updates do not convert preserved versions."
        )
    if saved is not None and any(
        isinstance(p, dict) and p.get("property") == "odpSourceOdcs31"
        for p in properties
    ):
        if isinstance(product, dict) and product.get("contract") != saved.get(
            "product", {}
        ).get("contract"):
            warnings.append(
                "The linked contract reference differs; the current ODPS update workflow will reject that change."
            )
    return {
        "product_id": product_id,
        "source_product_id": details.get("productID"),
        "source_sha256": hashlib.sha256(source_yaml.encode("utf-8")).hexdigest(),
        "source_version": source_version,
        "source_validation": validation.to_dict(),
        "target_source_status": status,
        "target_source_version": target_version,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "fields": fields,
        "native_fields": native_fields,
        "summary": counts,
        "fields_truncated": total > len(fields),
        "warnings": warnings,
    }
