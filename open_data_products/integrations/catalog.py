"""Common read-only catalog operations across platform adapters."""

from typing import Any, Dict, Optional

from .config import IntegrationError


class CatalogFacade:
    """Present common catalog reads while retaining platform limitations."""

    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.profile = adapter.profile
        self.platform = self.profile.platform
        if self.platform == "databricks" and self.profile.databricks_service not in (
            None,
            "ontos",
        ):
            raise IntegrationError(
                "This Databricks service does not support product catalog reads"
            )
        if self.platform not in ("aws", "openmetadata", "databricks", "datahub"):
            raise IntegrationError(
                "This connection does not support product catalog reads"
            )

    def _scope(self, scope: Optional[str]) -> None:
        if self.platform == "aws":
            if scope not in ("inventory", "listings"):
                raise IntegrationError(
                    "AWS requires scope inventory or listings; use --scope inventory "
                    "for project products or --scope listings for published products"
                )
        elif scope is not None:
            raise IntegrationError("Scope is not supported for this connection")

    def products(
        self,
        *,
        query: Optional[str] = None,
        scope: Optional[str] = None,
        limit: int = 20,
        cursor: Optional[str] = None,
    ) -> Dict[str, object]:
        """List or search one bounded page of visible product references."""
        self._scope(scope)
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 50
        ):
            raise IntegrationError("Limit must be between 1 and 50")
        if query is not None and (not isinstance(query, str) or not query.strip()):
            raise IntegrationError("Search query must not be empty")
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise IntegrationError("Invalid cursor")
        warnings = ["Results reflect caller visibility and may change during paging."]
        next_cursor = None
        complete = None
        if self.platform == "aws":
            result = self.adapter.search_products(
                scope=scope, query=query, cursor=cursor, max_pages=1, page_size=limit
            )
            source = result["items"]
            next_cursor = result["next_cursor"]
            complete = result["complete"]
        elif self.platform == "datahub":
            if query is None:
                result = self.adapter.list_products_page(limit=limit, cursor=cursor)
            else:
                result = self.adapter.search_products_page(
                    query, limit=limit, cursor=cursor
                )
            source = result["products"]
            next_cursor = result["next_cursor"]
            complete = next_cursor is None
        elif self.platform == "openmetadata":
            if query is not None:
                if cursor is not None and (
                    not cursor.startswith("offset:") or not cursor[7:].isdigit()
                ):
                    raise IntegrationError("Invalid OpenMetadata search cursor")
                offset = int(cursor[7:]) if cursor else 0
                result = self.adapter.search_products(query, limit=limit, offset=offset)
                source = result.products
                next_cursor = (
                    "offset:" + str(result.next_offset)
                    if result.next_offset is not None
                    else None
                )
                complete = (
                    next_cursor is None
                    and result.total_relation == "eq"
                    and result.offset + len(source) >= result.total
                )
                warnings.extend(result.warnings)
            else:
                result = self.adapter.list_products(limit=limit, after=cursor)
                source = result.products
                next_cursor = result.after
                complete = next_cursor is None
        else:
            if cursor is not None:
                raise IntegrationError(
                    "Ontos does not support a continuation cursor here"
                )
            if query is None:
                source = self.adapter.list_products()
            else:
                catalog = self.adapter.search_products_odpc(
                    query, offset=0, limit=limit
                )
                source = catalog["catalog"]["productReferences"]
            if len(source) > limit:
                source = source[:limit]
                warnings.append(
                    "Results were truncated; no continuation cursor is available."
                )
            warnings.append(
                "Completeness cannot be established from the Ontos response."
            )
        items = []
        for item in source:
            if not isinstance(item, dict):
                raise IntegrationError("Platform returned an invalid product reference")
            identifier = item.get("entityId") if scope == "listings" else item.get("id")
            if scope == "listings" and not identifier and item.get("listingId"):
                warnings.append(
                    "A listing has no product ID; inventory retrieval is unavailable for it."
                )
                identifier = None
            elif not isinstance(identifier, str) or not identifier:
                raise IntegrationError(
                    "Platform returned a product without an identifier"
                )
            name = item.get("displayName") or item.get("name")
            if isinstance(name, dict):
                name = name.get("en")
            result_item = {
                "id": identifier,
                "name": name if isinstance(name, str) else None,
            }
            if scope == "listings":
                result_item["listing_id"] = item.get("listingId")
            items.append(result_item)
        return {
            "platform": self.platform,
            "connection": self.profile.name,
            "scope": scope,
            "items": items,
            "next_cursor": next_cursor,
            "complete": complete,
            "warnings": warnings,
        }

    def get(
        self, product_id: str, *, revision: Optional[str] = None
    ) -> Dict[str, object]:
        """Get a consistent product summary."""
        if not isinstance(product_id, str) or not product_id:
            raise IntegrationError("A product ID is required")
        if self.platform == "aws":
            data = self.adapter.get_product(product_id=product_id, revision=revision)[
                "product"
            ]
        else:
            if revision is not None:
                raise IntegrationError(
                    "Product revision selection is not supported for this connection"
                )
            data = self.adapter.get_product(product_id)
            if self.platform == "openmetadata":
                data = data.data
            elif self.platform == "datahub":
                data = data.data
                if not isinstance(data, dict) or not isinstance(
                    data.get("aspects"), dict
                ):
                    raise IntegrationError("Platform returned an invalid product")
                properties = data["aspects"].get("dataProductProperties")
                if not isinstance(properties, dict) or not isinstance(
                    properties.get("value"), dict
                ):
                    raise IntegrationError(
                        "Platform returned invalid product properties"
                    )
                data = properties["value"]
        if not isinstance(data, dict):
            raise IntegrationError("Platform returned an invalid product")
        details = data
        name = details.get("displayName") or details.get("name")
        description = details.get("description")
        if self.platform == "databricks" and isinstance(description, dict):
            description = description.get("purpose")
        result = {
            "platform": self.platform,
            "connection": self.profile.name,
            "product_id": product_id,
            "product": {
                "id": product_id,
                "name": name if isinstance(name, str) else None,
                "description": description if isinstance(description, str) else None,
            },
            "warnings": ["Missing fields are not inferred."],
        }
        if self.platform == "aws" and isinstance(data.get("items"), list):
            result["assets"] = [
                {
                    "id": item.get("identifier"),
                    "type": item.get("itemType"),
                    "revision": item.get("revision"),
                }
                for item in data["items"]
                if isinstance(item, dict)
            ]
        if self.platform == "aws" and data.get("revision") is not None:
            result["revision"] = data["revision"]
        if self.platform == "aws" and "formsOutput" in data:
            result["metadata_forms"] = data["formsOutput"]
        if self.platform == "aws" and "glossaryTerms" in data:
            result["glossary_terms"] = data["glossaryTerms"]
        return result

    def revisions(
        self, product_id: str, *, cursor: Optional[str] = None
    ) -> Dict[str, object]:
        """List product revisions when the selected platform supports them."""
        if self.platform != "aws":
            raise IntegrationError(
                "Product revisions are not supported for this connection"
            )
        result = self.adapter.list_revisions(
            product_id=product_id, cursor=cursor, max_pages=1
        )
        if not isinstance(result.get("items"), list) or any(
            not isinstance(item, dict) for item in result["items"]
        ):
            raise IntegrationError("Platform returned invalid product revisions")
        return {
            "platform": self.platform,
            "connection": self.profile.name,
            "product_id": product_id,
            "items": result["items"],
            "next_cursor": result["next_cursor"],
            "complete": result["complete"],
        }

    def draft(self, product_id: str, *, language=None, revision=None):
        """Generate a partial draft where supported."""
        if self.platform == "aws":
            return self.adapter.draft_product(
                product_id=product_id, language=language, revision=revision
            )
        if self.platform == "databricks":
            if revision is not None or language not in (None, "en"):
                raise IntegrationError(
                    "Ontos draft supports English and no revision option"
                )
            from ..agent import validate_document
            from ._ontos_cli import _native_odps_draft

            document = _native_odps_draft(self.adapter.get_product(product_id), "4.2")
            return {
                "draft": document,
                "validation": validate_document(document).to_dict(),
                "complete": False,
                "warnings": [
                    "The Ontos draft is incomplete and its English language is a mapping assumption."
                ],
            }
        raise IntegrationError("Draft generation is not supported for this connection")

    def compare(
        self, product_id: str, source, *, language=None, revision=None, domain=None
    ):
        """Compare a source document where supported."""
        if self.platform == "aws":
            if domain is not None:
                raise IntegrationError("AWS comparison uses the configured domain")
            return self.adapter.compare_product(
                source, product_id=product_id, language=language, revision=revision
            )
        if revision is not None:
            raise IntegrationError(
                "Revision selection is not supported for this connection"
            )
        if not isinstance(source, str):
            raise IntegrationError("Comparison source must be YAML or JSON text")
        if self.platform == "databricks":
            if domain is not None or language not in (None, "en"):
                raise IntegrationError(
                    "Ontos comparison supports English and no domain option"
                )
            return self.adapter.compare_product(source, product_id=product_id)
        if self.platform == "datahub":
            if domain is not None or language is not None:
                raise IntegrationError(
                    "DataHub comparison does not use domain or language"
                )
            return self.adapter.compare_product(source, product_id=product_id)
        if not domain:
            raise IntegrationError("OpenMetadata comparison requires a domain")
        return self.adapter.compare_product(
            source, product_id=product_id, domain=domain, language=language or "en"
        ).to_dict()

    def asset(
        self, asset_id: str, *, revision: Optional[str] = None
    ) -> Dict[str, object]:
        """Inspect one asset when the selected platform supports it."""
        if self.platform != "aws":
            raise IntegrationError(
                "Asset inspection is not supported for this connection"
            )
        result = self.adapter.get_asset(asset_id=asset_id, revision=revision)
        return {
            "platform": self.platform,
            "connection": self.profile.name,
            "asset": result["asset"],
        }

    def schema(
        self, database: str, table: str, *, catalog_id: Optional[str] = None
    ) -> Dict[str, object]:
        """Inspect a table schema when the selected platform supports it."""
        if self.platform != "aws":
            raise IntegrationError(
                "Schema inspection is not supported for this connection"
            )
        result = self.adapter.get_glue_table(
            database=database, table=table, catalog_id=catalog_id
        )
        return {"platform": self.platform, "connection": self.profile.name, **result}
