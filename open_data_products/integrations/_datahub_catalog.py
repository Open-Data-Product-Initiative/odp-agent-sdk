"""Map bounded DataHub product pages to ODPC catalogs."""

from urllib.parse import urlencode

from ..odpc.catalog import SCHEMA_URI, default_catalog_metadata, validate_catalog
from .config import IntegrationError
from ._datahub_write import _product_urn


def catalog(adapter, products, *, operation, limit, complete=False):
    """Create a validated catalog and record its listing scope."""
    references = []
    seen = set()
    for item in products:
        if not isinstance(item, dict):
            raise IntegrationError("DataHub returned an invalid product")
        urn = _product_urn(item.get("id"))
        name = item.get("name")
        if not isinstance(name, str) or not name.strip() or urn in seen:
            raise IntegrationError(
                "DataHub returned a product without a unique ID and name"
            )
        seen.add(urn)
        description = item.get("description")
        has_description = isinstance(description, str) and bool(description.strip())
        references.append(
            {
                "id": urn,
                "productID": urn.split(":", 3)[-1],
                "productVersion": "unknown",
                "name": {"en": name},
                "description": {
                    "en": (
                        description
                        if has_description
                        else "No description was provided by DataHub."
                    )
                },
                "productModel": {
                    "standard": "DataHub",
                    "version": "unknown",
                    "format": "api",
                    "$ref": adapter.profile.base_url
                    + "/openapi/entities/v1/latest?"
                    + urlencode({"urns": urn}),
                },
                "x-productVersion-source": "placeholder: product release version not available",
                "x-description-source": (
                    "DataHub"
                    if has_description
                    else "placeholder: description missing in DataHub"
                ),
                "x-language-mapping": "DataHub text is not language-tagged; mapped to en without translation",
            }
        )
    metadata = default_catalog_metadata(
        catalog_id="datahub-" + adapter.profile.name,
        name="DataHub product catalog",
        description="Product references from a bounded DataHub result page.",
    )
    metadata["x-source"] = {
        "platform": "datahub",
        "connection": adapter.profile.name,
        "operation": operation,
        "limit": limit,
        "complete": complete,
    }
    document = {
        "schema": SCHEMA_URI,
        "version": "1.0",
        "kind": "Catalog",
        "catalog": {"metadata": metadata, "productReferences": references},
    }
    validation = validate_catalog(document)
    if not validation.valid:
        raise IntegrationError(
            "Generated ODPC catalog did not validate: " + "; ".join(validation.errors)
        )
    return document
