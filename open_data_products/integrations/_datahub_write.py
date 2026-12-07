"""Reviewed ODPS and DataHub metadata writes."""

import hashlib
import json
import re
from urllib.parse import quote

from ..agent import validate_document
from ._serialization import _json_value, _check_json_keys
from .config import IntegrationError
from ._source import _load_unambiguous_yaml

SOURCE_KEY = "odpsSdkSource"
SOURCE_HASH = "odpsSdkSourceSha256"


def _digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=_json_value,
        ).encode("utf-8")
    ).hexdigest()


def _product_urn(urn):
    if not isinstance(urn, str) or not re.fullmatch(
        r"urn:li:dataProduct:[A-Za-z0-9_.-]{1,128}", urn
    ):
        raise IntegrationError("A valid DataHub data product URN is required")
    return urn


def _domain(adapter, urn):
    if not isinstance(urn, str) or not re.fullmatch(
        r"urn:li:domain:[A-Za-z0-9_.-]{1,128}", urn
    ):
        raise IntegrationError("An explicit DataHub domain URN is required")
    response = adapter._get(
        "/openapi/entities/v1/latest",
        {"urns": urn, "aspectNames": ["domainProperties"]},
    )
    responses = response.get("responses")
    entity = responses.get(urn) if isinstance(responses, dict) else None
    if (
        not isinstance(entity, dict)
        or not isinstance(entity.get("aspects"), dict)
        or "domainProperties" not in entity["aspects"]
    ):
        raise IntegrationError("DataHub domain was not found or is inaccessible")


def _create_candidate(source, language):
    if not isinstance(source, str) or len(source.encode("utf-8")) > 1024 * 1024:
        raise IntegrationError(
            "ODPS source is missing or exceeds the preservation limit"
        )
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}", language):
        raise IntegrationError("Invalid language")
    document = _load_unambiguous_yaml(source)
    if not isinstance(document, dict):
        raise IntegrationError("Invalid ODPS source")
    validation = validate_document(document)
    if (
        not validation.valid
        or validation.spec != "odps"
        or validation.version not in ("4.1", "4.2")
    ):
        raise IntegrationError("A valid ODPS 4.1 or 4.2 document is required")
    try:
        details = document["product"]["details"][language]
        identifier, name = details["productID"], details["name"]
        _check_json_keys(document)
        preserved = json.dumps(
            document,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=_json_value,
        )
    except (KeyError, TypeError, ValueError):
        raise IntegrationError("ODPS source cannot be mapped or preserved") from None
    urn = _product_urn("urn:li:dataProduct:" + str(identifier))
    if not isinstance(name, str) or not name.strip():
        raise IntegrationError("ODPS product name is required")
    description = details.get("description") or details.get("valueProposition")
    properties = {
        "__type": "DataProductProperties",
        "name": name,
        "customProperties": {
            SOURCE_KEY: preserved,
            SOURCE_HASH: hashlib.sha256(preserved.encode("utf-8")).hexdigest(),
        },
    }
    if isinstance(description, str):
        properties["description"] = description
    return urn, properties


def review_create(adapter, source, domain, language="en"):
    """Prepare an exact-source review of a new DataHub product."""
    urn, properties = _create_candidate(source, language)
    properties["customProperties"]["odpsSdkLanguage"] = language
    _domain(adapter, domain)
    payload = {
        "operation": "create",
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "source": source,
        "domain": domain,
        "language": language,
        "urn": urn,
        "properties": properties,
    }
    return {
        "product_id": urn,
        "domain": domain,
        "name": properties["name"],
        "description": properties.get("description"),
        "review_sha256": _digest(payload),
        "compatible": True,
        "write_enabled": not adapter.profile.read_only,
        "warnings": [
            "ODPS source is preserved in custom properties; only name and description become native fields.",
            "The domain assignment is a second request; failure can leave a product without a domain.",
            "This workflow requires DataHub conditional create support and has not been verified on this deployment.",
        ],
    }


def create_product(adapter, source, domain, reviewed_sha256, language="en"):
    """Create an exactly reviewed product and assign its domain once."""
    adapter.require_write_access()
    review = review_create(adapter, source, domain, language)
    if (
        not isinstance(reviewed_sha256, str)
        or review["review_sha256"] != reviewed_sha256
    ):
        raise IntegrationError("Create review changed; review the operation again")
    urn, properties = _create_candidate(source, language)
    properties["customProperties"]["odpsSdkLanguage"] = language
    adapter._write(
        "/openapi/entities/v1/",
        {"createEntityIfNotExists": "true"},
        [
            {
                "entityType": "dataProduct",
                "entityUrn": urn,
                "aspectName": "dataProductProperties",
                "aspect": properties,
            }
        ],
    )
    try:
        adapter._write(
            "/openapi/v3/entity/dataProduct/" + quote(urn, safe="") + "/domains",
            {"async": "false", "createIfNotExists": "false"},
            {"value": {"domains": [domain]}, "headers": {"If-Version-Match": "-1"}},
        )
    except IntegrationError as exc:
        raise IntegrationError(
            "Product creation was accepted but domain assignment failed or is uncertain; inspect the product before retrying"
        ) from exc
    try:
        native = adapter.get_native(urn)
        aspect = native["aspects"]["dataProductProperties"]["value"]
        actual_domain = (
            native["aspects"].get("domains", {}).get("value", {}).get("domains", [])
        )
        verified = aspect.get("name") == properties["name"] and domain in actual_domain
    except (IntegrationError, KeyError, TypeError, AttributeError):
        verified = False
    return {
        "status": "created",
        "product_id": urn,
        "review_sha256": reviewed_sha256,
        "verification": "matched" if verified else "unverified",
    }


def _snapshot(adapter, urn):
    _product_urn(urn)
    path = (
        "/openapi/v3/entity/dataProduct/"
        + quote(urn, safe="")
        + "/dataProductProperties"
    )
    data = adapter._get(path, {"systemMetadata": "true"})
    value, metadata = data.get("value"), data.get("systemMetadata")
    version = metadata.get("version") if isinstance(metadata, dict) else None
    if (
        not isinstance(value, dict)
        or not isinstance(version, (str, int))
        or isinstance(version, bool)
        or not str(version).isdigit()
    ):
        raise IntegrationError(
            "DataHub aspect version is unavailable; update is blocked"
        )
    return path, value, str(version)


def review_update(adapter, urn, title=None, description=None):
    """Review a conditional update of native product properties."""
    if title is None and description is None:
        raise IntegrationError("Provide a title or description")
    for value in (title, description):
        if value is not None and (
            not isinstance(value, str) or not value.strip() or len(value) > 100000
        ):
            raise IntegrationError("Invalid product title or description")
    path, before, version = _snapshot(adapter, urn)
    proposed = dict(before)
    if title is not None:
        proposed["name"] = title
    if description is not None:
        proposed["description"] = description
    payload = {
        "operation": "update",
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "urn": urn,
        "version": version,
        "before": before,
        "proposed": proposed,
    }
    return {
        "product_id": urn,
        "before": {
            "name": before.get("name"),
            "description": before.get("description"),
        },
        "proposed": {
            "name": proposed.get("name"),
            "description": proposed.get("description"),
        },
        "version": version,
        "review_sha256": _digest(payload),
        "write_enabled": not adapter.profile.read_only,
        "warnings": ["The server must enforce the aspect-level version precondition."],
    }


def update_product(adapter, urn, reviewed_sha256, title=None, description=None):
    """Apply a freshly rechecked and version-conditional product update."""
    adapter.require_write_access()
    review = review_update(adapter, urn, title, description)
    if (
        not isinstance(reviewed_sha256, str)
        or review["review_sha256"] != reviewed_sha256
    ):
        raise IntegrationError("Update review changed; review the operation again")
    path, before, version = _snapshot(adapter, urn)
    if version != review["version"]:
        raise IntegrationError("Product changed after review")
    value = dict(before)
    if title is not None:
        value["name"] = title
    if description is not None:
        value["description"] = description
    adapter._write(
        path,
        {"async": "false", "createIfNotExists": "false"},
        {"value": value, "headers": {"If-Version-Match": version}},
    )
    try:
        _, observed, _ = _snapshot(adapter, urn)
        verified = all(
            observed.get(key) == value.get(key) for key in ("name", "description")
        )
        verification = "matched" if verified else "mismatch"
    except IntegrationError:
        verification = "unavailable"
    return {
        "status": "updated",
        "product_id": urn,
        "previous_version": version,
        "review_sha256": reviewed_sha256,
        "verification": verification,
    }


def export_odps(adapter, urn):
    """Restore and validate an SDK-preserved ODPS document."""
    _product_urn(urn)
    entity = adapter.get_native(urn)
    try:
        properties = entity["aspects"]["dataProductProperties"]["value"]
        custom = properties["customProperties"]
        source = custom[SOURCE_KEY]
        if (
            not isinstance(source, str)
            or len(source.encode("utf-8")) > 1024 * 1024
            or hashlib.sha256(source.encode("utf-8")).hexdigest() != custom[SOURCE_HASH]
        ):
            raise ValueError("integrity")
        document = json.loads(source)
        details = document["product"]["details"][custom.get("odpsSdkLanguage", "en")]
        if _product_urn("urn:li:dataProduct:" + details["productID"]) != urn:
            raise ValueError("identity")
        if not isinstance(properties.get("name"), str) or not properties["name"]:
            raise ValueError("name")
        details["name"] = properties["name"]
        if isinstance(properties.get("description"), str):
            details["description"] = properties["description"]
        validation = validate_document(document)
        if (
            not validation.valid
            or validation.spec != "odps"
            or validation.version not in ("4.1", "4.2")
        ):
            raise ValueError("validation")
        return document
    except (ValueError, TypeError, KeyError, AttributeError, IntegrationError):
        raise IntegrationError(
            "Preserved ODPS source failed integrity or validation checks"
        ) from None


def review_delete(adapter, urn):
    """Review permanent deletion against a current product snapshot."""
    _product_urn(urn)
    snapshot = adapter.get_native(urn)
    value = {
        "operation": "delete-permanent",
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "urn": urn,
        "snapshot": snapshot,
    }
    return {
        "product_id": urn,
        "review_sha256": _digest(value),
        "write_enabled": not adapter.profile.read_only,
        "permanent": True,
        "warnings": [
            "Deletion is permanent; DataHub controls the handling of associated assets and relationships.",
            "The target is rechecked, but deletion is not atomic with the review and concurrent changes can race.",
        ],
    }


def delete_product(adapter, urn, reviewed_sha256, confirm_permanent):
    """Recheck and permanently delete an explicitly reviewed product."""
    adapter.require_write_access()
    if confirm_permanent is not True:
        raise IntegrationError("Permanent deletion requires explicit confirmation")
    review = review_delete(adapter, urn)
    if (
        not isinstance(reviewed_sha256, str)
        or reviewed_sha256 != review["review_sha256"]
    ):
        raise IntegrationError("Delete review changed; review the operation again")
    adapter._delete("/openapi/entities/v1/", {"urns": urn, "soft": "false"})
    return {
        "status": "delete_accepted",
        "product_id": urn,
        "review_sha256": reviewed_sha256,
        "verification": "not performed",
    }


def review_domain_create(adapter, *, name, domain_id, description, parent=None):
    """Review a domain create and its optional parent."""
    if not isinstance(domain_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,128}", domain_id
    ):
        raise IntegrationError("A valid DataHub domain ID is required")
    for value in (name, description):
        if not isinstance(value, str) or not value.strip() or len(value) > 100000:
            raise IntegrationError("Domain name and description are required")
    urn = "urn:li:domain:" + domain_id
    if parent is not None:
        if parent == urn:
            raise IntegrationError("A domain cannot be its own parent")
        _domain(adapter, parent)
    payload = {
        "operation": "create-domain",
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "urn": urn,
        "name": name,
        "description": description,
        "parent": parent,
    }
    return {
        "domain_id": urn,
        "name": name,
        "description": description,
        "parent": parent,
        "review_sha256": _digest(payload),
        "write_enabled": not adapter.profile.read_only,
        "warnings": [
            "DataHub domain types do not directly correspond to OpenMetadata domain types."
        ],
    }


def create_domain(adapter, *, name, domain_id, description, parent, reviewed_sha256):
    """Create a domain with a server-side entity-existence guard."""
    adapter.require_write_access()
    review = review_domain_create(
        adapter, name=name, domain_id=domain_id, description=description, parent=parent
    )
    if (
        not isinstance(reviewed_sha256, str)
        or review["review_sha256"] != reviewed_sha256
    ):
        raise IntegrationError(
            "Domain create review changed; review the operation again"
        )
    properties = {
        "__type": "DomainProperties",
        "name": name,
        "description": description,
        "customProperties": {},
    }
    if parent is not None:
        properties["parentDomain"] = parent
    urn = review["domain_id"]
    adapter._write(
        "/openapi/entities/v1/",
        {"createEntityIfNotExists": "true"},
        [
            {
                "entityType": "domain",
                "entityUrn": urn,
                "aspectName": "domainProperties",
                "aspect": properties,
            }
        ],
    )
    return {
        "status": "create_accepted",
        "domain_id": urn,
        "review_sha256": reviewed_sha256,
        "verification": "not performed",
    }


def compare_product(adapter, source_yaml, product_id):
    """Compare valid ODPS source with the preserved DataHub product."""
    _product_urn(product_id)
    if (
        not isinstance(source_yaml, str)
        or len(source_yaml.encode("utf-8")) > 1024 * 1024
    ):
        raise IntegrationError(
            "ODPS source is missing or exceeds the preservation limit"
        )
    source = _load_unambiguous_yaml(source_yaml)
    validation = validate_document(source)
    if not validation.valid or validation.spec != "odps":
        raise IntegrationError("A valid ODPS source is required")
    target = adapter.export_odps(product_id)
    try:
        source = json.loads(json.dumps(source, default=_json_value))
    except (TypeError, ValueError):
        raise IntegrationError("ODPS source cannot be compared") from None
    paths = []

    def walk(left, right, path):
        if isinstance(left, dict) and isinstance(right, dict):
            for key in sorted(set(left) | set(right)):
                pointer = path + "/" + str(key).replace("~", "~0").replace("/", "~1")
                if key not in left or key not in right:
                    paths.append(pointer)
                else:
                    walk(left[key], right[key], pointer)
        elif isinstance(left, list) and isinstance(right, list):
            for index in range(max(len(left), len(right))):
                pointer = path + "/" + str(index)
                if index >= len(left) or index >= len(right):
                    paths.append(pointer)
                else:
                    walk(left[index], right[index], pointer)
        elif left != right or type(left) is not type(right):
            paths.append(path or "/")

    walk(source, target, "")
    return {
        "product_id": product_id,
        "matches": not paths,
        "different_paths": paths,
        "scope": "Comparison with SDK-preserved ODPS and current native name and description; not business approval.",
    }


def _assignment_snapshot(adapter, urn, aspect):
    from .openmetadata import PlatformError

    path = "/openapi/v3/entity/dataProduct/" + quote(urn, safe="") + "/" + aspect
    try:
        result = adapter._get(path, {"systemMetadata": "true"})
    except PlatformError as exc:
        if exc.status == 404:
            return path, None, "-1"
        raise
    value, metadata = result.get("value"), result.get("systemMetadata")
    version = metadata.get("version") if isinstance(metadata, dict) else None
    if (
        not isinstance(value, dict)
        or isinstance(version, bool)
        or not isinstance(version, (str, int))
        or not str(version).isdigit()
    ):
        raise IntegrationError("DataHub assignment aspect version is unavailable")
    return path, value, str(version)


def _verify_reference(adapter, urn, pattern, aspect):
    if not isinstance(urn, str) or not re.fullmatch(pattern, urn):
        raise IntegrationError("Invalid DataHub owner or tag URN")
    data = adapter._get(
        "/openapi/entities/v1/latest", {"urns": urn, "aspectNames": [aspect, "status"]}
    )
    responses = data.get("responses")
    entity = responses.get(urn) if isinstance(responses, dict) else None
    aspects = entity.get("aspects") if isinstance(entity, dict) else None
    if (
        not isinstance(aspects, dict)
        or aspect not in aspects
        or (aspects.get("status", {}).get("value", {}).get("removed") is True)
    ):
        raise IntegrationError("DataHub owner or tag was not found or is inactive")


def _assignment_plan(adapter, urn, owners, tags, domain=None):
    _product_urn(urn)
    _snapshot(adapter, urn)
    owners = [] if owners is None else owners
    tags = [] if tags is None else tags
    if (
        not isinstance(owners, list)
        or not isinstance(tags, list)
        or not (owners or tags or domain)
        or len(owners) + len(tags) > 100
    ):
        raise IntegrationError("Provide up to 100 owner or tag URNs")
    for owner in owners:
        if isinstance(owner, str) and owner.startswith("urn:li:corpuser:"):
            _verify_reference(
                adapter,
                owner,
                r"urn:li:corpuser:[A-Za-z0-9_.@-]{1,200}",
                "corpUserInfo",
            )
        else:
            _verify_reference(
                adapter,
                owner,
                r"urn:li:corpGroup:[A-Za-z0-9_.@-]{1,200}",
                "corpGroupInfo",
            )
    for tag in tags:
        _verify_reference(
            adapter, tag, r"urn:li:tag:[A-Za-z0-9_.@-]{1,200}", "tagProperties"
        )
    changes = []
    if domain is not None:
        _domain(adapter, domain)
        path, current, version = _assignment_snapshot(adapter, urn, "domains")
        changes.append(
            {
                "aspect": "domains",
                "path": path,
                "version": version,
                "before": current,
                "value": {"domains": [domain]},
            }
        )
    for aspect, requested, key, ref in (
        ("ownership", owners, "owners", "owner"),
        ("globalTags", tags, "tags", "tag"),
    ):
        if not requested:
            continue
        path, current, version = _assignment_snapshot(adapter, urn, aspect)
        value = dict(current or {key: []})
        existing = value.get(key)
        if not isinstance(existing, list) or any(
            not isinstance(item, dict) or not isinstance(item.get(ref), str)
            for item in existing
        ):
            raise IntegrationError("DataHub returned invalid existing assignments")
        entries = list(existing)
        for item in requested:
            if not any(entry[ref] == item for entry in entries):
                entry = {ref: item}
                if aspect == "ownership":
                    entry["type"] = "DATAOWNER"
                entries.append(entry)
        value[key] = entries
        if aspect == "ownership" and current is None:
            value["lastModified"] = {"time": 0, "actor": "urn:li:corpuser:unknown"}
        changes.append(
            {"aspect": aspect, "path": path, "version": version, "value": value}
        )
    return changes


def review_assignments(adapter, urn, owners=None, tags=None, domain=None):
    """Review additive owner and tag assignments against current aspect versions."""
    changes = _assignment_plan(adapter, urn, owners, tags, domain)
    payload = {
        "operation": "assign",
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "urn": urn,
        "changes": changes,
    }
    return {
        "product_id": urn,
        "owners": owners or [],
        "tags": tags or [],
        "domain": domain,
        "current_domains": next(
            (item["before"] for item in changes if item["aspect"] == "domains"), None
        ),
        "aspect_versions": {item["aspect"]: item["version"] for item in changes},
        "review_sha256": _digest(payload),
        "write_enabled": not adapter.profile.read_only,
        "warnings": [
            "Updates are separate conditional writes; a later failure can leave earlier assignments applied."
        ]
        + (
            [
                "Domain replacement removes the previous domain association metadata and does not revalidate linked assets."
            ]
            if domain is not None
            else []
        ),
    }


def assign_metadata(adapter, urn, reviewed_sha256, owners=None, tags=None, domain=None):
    """Apply additive owner and tag assignments with version preconditions."""
    adapter.require_write_access()
    review = review_assignments(adapter, urn, owners, tags, domain)
    if (
        not isinstance(reviewed_sha256, str)
        or review["review_sha256"] != reviewed_sha256
    ):
        raise IntegrationError("Assignment review changed; review the operation again")
    changes = _assignment_plan(adapter, urn, owners, tags, domain)
    if {item["aspect"]: item["version"] for item in changes} != review[
        "aspect_versions"
    ]:
        raise IntegrationError("Assignments changed after review")
    applied = []
    for item in changes:
        try:
            adapter._write(
                item["path"],
                {"async": "false", "createIfNotExists": "false"},
                {
                    "value": item["value"],
                    "headers": {"If-Version-Match": item["version"]},
                },
            )
        except IntegrationError as exc:
            if applied:
                raise IntegrationError(
                    "Assignment partially applied; inspect the product before retrying"
                ) from exc
            raise
        applied.append(item["aspect"])
    return {
        "status": "updated",
        "product_id": urn,
        "aspects": applied,
        "verification": "not performed",
    }
