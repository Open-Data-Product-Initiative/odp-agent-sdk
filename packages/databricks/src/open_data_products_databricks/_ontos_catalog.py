"""Map Ontos product metadata to ODPC catalogs."""

from datetime import datetime, timezone
from uuid import UUID

from open_data_products.odpc.catalog import (
    SCHEMA_URI,
    default_catalog_metadata,
    validate_catalog,
)
from open_data_products.integrations.config import IntegrationError

from ._ontos_mapping import SOURCE_DOCUMENT_PROPERTIES, restore_odps


def _reference(adapter, item):
    if not isinstance(item, dict):
        raise IntegrationError("Ontos returned an invalid product in the catalog")
    try:
        ident = str(UUID(item.get("id")))
    except (ValueError, TypeError, AttributeError):
        raise IntegrationError("Ontos product has no valid UUID") from None
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        raise IntegrationError("Ontos product has no name")
    props = item.get("customProperties") or item.get("custom_properties") or []
    source_ids = [
        p.get("value")
        for p in props
        if isinstance(p, dict) and p.get("property") == "odpSourceProductId"
    ]
    if len(source_ids) > 1 or (
        source_ids and (not isinstance(source_ids[0], str) or not source_ids[0].strip())
    ):
        raise IntegrationError("Ontos product has ambiguous ODPS source identity")
    product_id = source_ids[0] if source_ids else ident
    version = item.get("version")
    has_version = isinstance(version, str) and bool(version.strip())
    native_api = item.get("apiVersion") or item.get("api_version")
    has_api = isinstance(native_api, str) and bool(native_api.strip())
    description = item.get("description")
    purpose = description.get("purpose") if isinstance(description, dict) else None
    has_description = isinstance(purpose, str) and bool(purpose.strip())
    source_versions = [
        v
        for v, prop in SOURCE_DOCUMENT_PROPERTIES.items()
        if any(
            isinstance(p, dict)
            and p.get("property") == prop
            for p in props
        )
    ]
    version_source = (
        "Ontos product version"
        if has_version
        else "placeholder: product version missing in Ontos"
    )
    if not has_version and source_versions:
        try:
            source = restore_odps(item)
            declared = source["product"]["details"]["en"].get("productVersion")
            if isinstance(declared, str) and declared.strip():
                version, has_version = declared, True
                version_source = (
                    "productVersion declared in validated preserved ODPS source"
                )
        except IntegrationError:
            pass
    reference = {
        "id": ident,
        "productID": product_id,
        "productVersion": version if has_version else "unknown",
        "name": {"en": name},
        "description": {
            "en": (
                purpose if has_description else "No description was provided by Ontos."
            )
        },
        "productModel": {
            "standard": "Ontos",
            "version": native_api if has_api else "unknown",
            "format": "api",
            "$ref": adapter.profile.base_url + "/api/data-products/" + ident,
        },
        "x-productID-source": (
            "preserved ODPS source product ID" if source_ids else "Ontos product UUID"
        ),
        "x-productVersion-source": version_source,
        "x-productModel-version-source": (
            "Ontos native product API version"
            if has_api
            else "placeholder: Ontos native product API version missing"
        ),
        "x-description-source": (
            "Ontos description purpose"
            if has_description
            else "placeholder: description missing in Ontos"
        ),
        "x-language-mapping": "Ontos text is not language-tagged; mapped to required en without translation",
        "x-odps-source-properties": source_versions,
    }
    status = item.get("status")
    if isinstance(status, str) and status:
        reference["status"] = status
        reference["x-status-source"] = "Ontos native lifecycle status"
    return reference


def _catalog(adapter, items, source):
    refs = []
    seen = set()
    for item in items:
        ref = _reference(adapter, item)
        if ref["id"] in seen:
            raise IntegrationError(
                "Ontos returned a repeated product; catalog is incomplete"
            )
        seen.add(ref["id"])
        refs.append(ref)
    metadata = default_catalog_metadata(
        catalog_id="ontos-" + adapter.profile.name,
        name="Ontos product catalog",
        description="Product references derived from visible Ontos product metadata.",
    )
    metadata["x-source"] = {
        "platform": "databricks-ontos",
        "connection": adapter.profile.name,
        "retrievedAt": datetime.now(timezone.utc).isoformat(),
        **source,
    }
    doc = {
        "schema": SCHEMA_URI,
        "version": "1.0",
        "kind": "Catalog",
        "catalog": {"metadata": metadata, "productReferences": refs},
    }
    result = validate_catalog(doc)
    if not result.valid:
        raise IntegrationError(
            "Generated ODPC catalog did not validate: " + "; ".join(result.errors)
        )
    return doc


def list_odpc_catalog(adapter):
    """Map the current visible Ontos product listing to ODPC."""
    return _catalog(
        adapter,
        adapter.list_products(),
        {
            "operation": "list",
            "listing": "Ontos visible product listing; versions may be collapsed; not an atomic snapshot",
        },
    )


def search_odpc_catalog(adapter, query, *, offset=0, limit=20):
    """Map one page of Ontos index candidates to ODPC."""
    if not isinstance(query, str) or not query.strip() or len(query) > 1024:
        raise IntegrationError("Search query must contain 1 to 1024 characters")
    if any(ord(c) < 32 for c in query):
        raise IntegrationError("Search query contains invalid control characters")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise IntegrationError("Search offset must be a nonnegative integer")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise IntegrationError("Search limit must be between 1 and 100")
    if offset + limit > 10000:
        raise IntegrationError("Search offset and limit cannot exceed 10000")
    hits = adapter.search_products(query)
    identifiers = []
    seen = set()
    for hit in hits:
        if not isinstance(hit, dict):
            raise IntegrationError("Ontos returned an invalid search result")
        if hit.get("type") != "data-product":
            continue
        raw_id = hit.get("id")
        if not isinstance(raw_id, str) or not raw_id.startswith("product::"):
            raise IntegrationError(
                "Ontos returned a product search hit without a valid ID"
            )
        try:
            ident = str(UUID(raw_id[len("product::") :]))
        except (ValueError, TypeError, AttributeError):
            raise IntegrationError(
                "Ontos returned a product search hit without a valid ID"
            ) from None
        if ident in seen:
            raise IntegrationError("Ontos returned a repeated product search hit")
        identifiers.append(ident)
        seen.add(ident)
    items = []
    unavailable = []
    for ident in identifiers[offset : offset + limit]:
        try:
            items.append(adapter.get_product(ident))
        except IntegrationError as exc:
            if str(exc) != "Ontos returned HTTP 404":
                raise
            unavailable.append(ident)
    return _catalog(
        adapter,
        items,
        {
            "operation": "search",
            "query": query,
            "offset": offset,
            "limit": limit,
            "matchedCandidates": len(identifiers),
            "nextOffset": offset + limit if offset + limit < len(identifiers) else None,
            "unavailableCandidateIds": unavailable,
            "searchScope": "Ontos shared search index; server candidate limits, index lag and permissions may omit products; pagination applies to index candidates before unavailable results are removed",
        },
    )
