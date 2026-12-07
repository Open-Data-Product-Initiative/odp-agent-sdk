"""Review and publish selected ODPS fields as OpenMetadata custom properties."""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from http.client import HTTPException
import hashlib
import json
import re
from typing import Dict, List, Optional, Tuple
from urllib import error, request
from urllib.parse import quote
from uuid import UUID

from open_data_products.agent import validate_document
from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations._source import _load_unambiguous_yaml


@dataclass(frozen=True)
class ExtensionReview:
    """A proposal bound to source, selected fields, definitions and product state."""

    product_id: str
    revision: str
    extension_sha256: str
    fields: Tuple[Dict[str, object], ...]
    definitions_to_create: Tuple[str, ...]
    review_sha256: str
    executable: bool
    warnings: Tuple[str, ...]

    def to_dict(self):
        """Return the review, including selected values."""
        return asdict(self)


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Unsupported ODPS value")


def _check_keys(value):
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("ODPS mappings require string keys")
        for child in value.values():
            _check_keys(child)
    elif isinstance(value, list):
        for child in value:
            _check_keys(child)
    elif isinstance(value, tuple):
        raise ValueError("Unsupported ODPS value")


def _pointer(document, pointer):
    if (
        not isinstance(pointer, str)
        or not pointer.startswith("/")
        or len(pointer) > 512
        or any(ord(char) < 32 or ord(char) == 127 for char in pointer)
    ):
        raise IntegrationError("Select fields using ODPS JSON pointers")
    value = document
    for encoded in pointer[1:].split("/"):
        if re.search(r"~(?![01])", encoded):
            raise IntegrationError("Invalid ODPS JSON pointer")
        key = encoded.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif (
            isinstance(value, list)
            and re.fullmatch(r"0|[1-9][0-9]*", key)
            and int(key) < len(value)
        ):
            value = value[int(key)]
        else:
            raise IntegrationError("A selected ODPS field does not exist")
    return value


def _property_name(pointer):
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", pointer) if part]
    suffix = "".join(part[:1].upper() + part[1:] for part in parts[-2:])[:32]
    return "odps" + suffix + hashlib.sha256(pointer.encode("utf-8")).hexdigest()[:12]


def _description(pointer):
    return (
        "ODPS source metadata at " + pointer + "; value is JSON encoded by the ODP SDK."
    )


def _definition_state(adapter):
    entity = adapter._json("metadata/types/name/dataProduct?fields=customProperties")
    string_type = adapter._json("metadata/types/name/string")
    definitions = entity.get("customProperties")
    if (
        not isinstance(definitions, list)
        or not isinstance(entity.get("id"), str)
        or not isinstance(string_type.get("id"), str)
    ):
        raise IntegrationError(
            "Unable to inspect OpenMetadata custom property definitions"
        )
    try:
        entity_id, type_id = str(UUID(entity["id"])), str(UUID(string_type["id"]))
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError(
            "OpenMetadata returned invalid property type identifiers"
        ) from None
    if any(
        not isinstance(p, dict) or not isinstance(p.get("name"), str)
        for p in definitions
    ) or len({p["name"] for p in definitions}) != len(definitions):
        raise IntegrationError(
            "OpenMetadata returned ambiguous custom property definitions"
        )
    return entity_id, type_id, definitions


def review_extensions(adapter, source_yaml, *, product_id, fields):
    """Review selected fields and definitions without changing OpenMetadata."""
    try:
        product_id = str(UUID(product_id))
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError("A valid product UUID is required") from None
    if (
        not isinstance(source_yaml, str)
        or len(source_yaml.encode("utf-8")) > 5 * 1024 * 1024
    ):
        raise IntegrationError("ODPS source is missing or too large")
    document = _load_unambiguous_yaml(source_yaml)
    try:
        validation = validate_document(document)
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError("A valid ODPS product is required") from None
    if (
        not validation.valid
        or validation.spec != "odps"
        or validation.version not in ("4.1", "4.2")
    ):
        raise IntegrationError("A valid ODPS 4.1 or 4.2 product is required")
    if (
        not isinstance(fields, (list, tuple))
        or not fields
        or len(fields) > 40
        or any(not isinstance(field, str) for field in fields)
        or len(set(fields)) != len(fields)
    ):
        raise IntegrationError("Select between 1 and 40 distinct ODPS fields")
    if adapter._json("system/version").get("version") != "2.1.0":
        raise IntegrationError(
            "Custom property publication supports OpenMetadata 2.1.0 only"
        )
    selected = []
    for pointer in fields:
        try:
            value = _pointer(document, pointer)
            _check_keys(value)
            encoded = json.dumps(
                value,
                default=_json_default,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError, RecursionError, UnicodeError):
            raise IntegrationError(
                "A selected ODPS field cannot be encoded as JSON"
            ) from None
        if len(encoded.encode("utf-8")) > 65536:
            raise IntegrationError("A selected ODPS field exceeds the 64 KiB limit")
        selected.append(
            {
                "source_pointer": pointer,
                "property": _property_name(pointer),
                "json_value": encoded,
            }
        )
    if len({item["property"] for item in selected}) != len(selected):
        raise IntegrationError("Selected ODPS fields map to the same custom property")
    product = adapter.get_product(product_id, include_extensions=True)
    native = product.data
    revision = product.provenance.revision
    if (
        not isinstance(native, dict)
        or not isinstance(revision, str)
        or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", revision)
        or type(native.get("version")) not in (int, float)
    ):
        raise IntegrationError("Product revision or native data is unavailable")
    try:
        source_id = document["product"]["details"]["en"]["productID"]
    except (KeyError, TypeError):
        raise IntegrationError(
            "ODPS English product ID is required to verify the target"
        ) from None
    if native.get("name") != source_id:
        raise IntegrationError("ODPS product ID does not match the OpenMetadata target")
    extension = native.get("extension")
    if extension is None:
        extension = {}
    if not isinstance(extension, dict):
        raise IntegrationError("Product custom properties cannot be inspected")
    entity_id, type_id, definitions = _definition_state(adapter)
    by_name = {entry["name"]: entry for entry in definitions}
    missing = []
    for item in selected:
        name, pointer = item["property"], item["source_pointer"]
        existing = by_name.get(name)
        if existing is None:
            missing.append(name)
        elif (
            existing.get("description") != _description(pointer)
            or not isinstance(existing.get("propertyType"), dict)
            or existing["propertyType"].get("id") != type_id
        ):
            raise IntegrationError(
                "A selected custom property name conflicts with an existing definition"
            )
        item["current_json_value"] = extension.get(name)
        if name in extension and not isinstance(extension[name], str):
            raise IntegrationError(
                "An existing selected property has an incompatible value"
            )
    fingerprint = {
        "source_sha256": hashlib.sha256(source_yaml.encode("utf-8")).hexdigest(),
        "connection": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "product_id": product_id,
        "revision": revision,
        "native_version": native["version"],
        "extension": extension,
        "entity_type_id": entity_id,
        "string_type_id": type_id,
        "definitions": definitions,
        "fields": selected,
    }
    digest = hashlib.sha256(
        json.dumps(
            fingerprint,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    extension_sha256 = hashlib.sha256(
        json.dumps(
            extension,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    return ExtensionReview(
        product_id,
        revision,
        extension_sha256,
        tuple(selected),
        tuple(missing),
        digest,
        not adapter.profile.read_only,
        (
            "Custom property definitions are shared by all OpenMetadata data products.",
            "Selected ODPS values are stored as JSON text; they are not native OpenMetadata controls or a complete ODPS round trip.",
            "Definition and product updates are separate operations; partial or unknown outcomes require inspection before retrying.",
            "The definition API is an upsert without a verified atomic absence check; a concurrent definition with the same name could be overwritten.",
            "Product revision protection depends on the target deployment enforcing the supplied preconditions.",
        ),
    )


def _write(adapter, method, path, data, *, revision=None):
    from open_data_products.integrations.openmetadata import PlatformError

    base = adapter.profile.base_url
    headers = {
        "Authorization": "Bearer " + adapter.profile.token(),
        "Accept": "application/json",
        "Content-Type": (
            "application/json-patch+json" if method == "PATCH" else "application/json"
        ),
    }
    if revision is not None:
        headers["If-Match"] = 'W/"' + revision + '"'
    req = request.Request(
        base + ("/v1/" if base.endswith("/api") else "/api/v1/") + path,
        data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        method=method,
        headers=headers,
    )
    try:
        with adapter._opener.open(
            req, timeout=adapter.profile.timeout_seconds
        ) as response:
            if response.status not in (200, 201, 204):
                raise IntegrationError(
                    "Write outcome is unknown; inspect the platform before retrying"
                )
    except error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 408 or code >= 500 or 300 <= code < 400:
            raise IntegrationError(
                "Write outcome is unknown; inspect the platform before retrying"
            ) from None
        raise PlatformError("Platform write returned HTTP " + str(code), code) from None
    except (error.URLError, TimeoutError, OSError, HTTPException):
        raise IntegrationError(
            "Write outcome is unknown; inspect the platform before retrying"
        ) from None


def execute_extensions(adapter, source_yaml, *, product_id, fields, reviewed_sha256):
    """Create selected definitions and apply the reviewed product extension."""
    adapter.require_write_access()
    review = review_extensions(
        adapter, source_yaml, product_id=product_id, fields=fields
    )
    if not reviewed_sha256 or review.review_sha256 != reviewed_sha256:
        raise IntegrationError(
            "Source, selection, definitions or product changed since review"
        )
    completed = []
    try:
        for item in review.fields:
            name, pointer = item["property"], item["source_pointer"]
            if name not in review.definitions_to_create:
                continue
            entity_id, type_id, definitions = _definition_state(adapter)
            if any(entry["name"] == name for entry in definitions):
                raise IntegrationError(
                    "Definition changed after review; inspect and review again"
                )
            _write(
                adapter,
                "PUT",
                "metadata/types/" + quote(entity_id, safe=""),
                {
                    "name": name,
                    "description": _description(pointer),
                    "propertyType": {"id": type_id, "type": "type"},
                },
            )
            completed.append(name)
        product = adapter.get_product(review.product_id, include_extensions=True)
        if product.provenance.revision != review.revision or not isinstance(
            product.data, dict
        ):
            raise IntegrationError("Product changed after review")
        native = product.data
        extension = native.get("extension") or {}
        if not isinstance(extension, dict):
            raise IntegrationError("Product custom properties cannot be inspected")
        current_hash = hashlib.sha256(
            json.dumps(
                extension,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        if current_hash != review.extension_sha256:
            raise IntegrationError("Product custom properties changed after review")
        _, type_id, definitions = _definition_state(adapter)
        by_name = {entry["name"]: entry for entry in definitions}
        for item in review.fields:
            definition = by_name.get(item["property"])
            if (
                not isinstance(definition, dict)
                or definition.get("description") != _description(item["source_pointer"])
                or not isinstance(definition.get("propertyType"), dict)
                or definition["propertyType"].get("id") != type_id
            ):
                raise IntegrationError(
                    "Custom property definitions changed during execution"
                )
        proposed = dict(extension)
        proposed.update(
            {item["property"]: item["json_value"] for item in review.fields}
        )
        patch = [
            {"op": "test", "path": "/version", "value": native["version"]},
            {"op": "add", "path": "/extension", "value": proposed},
        ]
        _write(
            adapter,
            "PATCH",
            "dataProducts/" + quote(review.product_id, safe=""),
            patch,
            revision=review.revision,
        )
        actual = adapter.get_product(review.product_id, include_extensions=True)
        actual_values = (
            actual.data.get("extension") if isinstance(actual.data, dict) else None
        )
        verified = isinstance(actual_values, dict) and all(
            actual_values.get(key) == value for key, value in proposed.items()
        )
        return {
            "status": "verified" if verified else "unverified",
            "product_id": review.product_id,
            "definitions_created": completed,
            "properties": [item["property"] for item in review.fields],
            "review_sha256": review.review_sha256,
        }
    except IntegrationError as exc:
        raise IntegrationError(
            "Custom property operation may be partially applied; inspect definitions and product before retrying. "
            + str(exc)
        ) from None
