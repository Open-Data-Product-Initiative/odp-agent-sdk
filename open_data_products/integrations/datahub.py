"""DataHub OpenAPI metadata discovery and reviewed writes."""

import json
import hashlib
import ssl
from datetime import datetime, timezone
from http.client import HTTPException
from urllib import error, request
from urllib.parse import urlencode

import certifi

from .adapter import PlatformAdapter
from .config import IntegrationError
from .openmetadata import PlatformError, _NoRedirect


def _aspect(entity, name):
    value = entity.get(name, {})
    if not isinstance(value, dict):
        raise PlatformError("DataHub returned an unexpected aspect")
    value = value.get("value", {})
    if not isinstance(value, dict):
        raise PlatformError("DataHub returned an unexpected aspect value")
    return value


def _reference(entity, kind):
    if not isinstance(entity, dict) or not isinstance(entity.get("urn"), str):
        raise PlatformError("DataHub returned an unexpected entity")
    result = {"id": entity["urn"], "type": kind}
    properties = _aspect(entity, kind + "Properties")
    key = _aspect(entity, kind + "Key")
    for field in ("name", "description"):
        value = properties.get(field) or key.get(field)
        if isinstance(value, str):
            result[field] = value
    if isinstance(key.get("platform"), str):
        result["platform"] = key["platform"]
    return result


class DataHubAdapter(PlatformAdapter):
    """Inspect and manage DataHub metadata through OpenAPI."""

    def __init__(self, profile):
        if profile.platform != "datahub":
            raise IntegrationError("Unsupported adapter")
        super().__init__(profile)
        self._closed = False
        try:
            context = (
                ssl.create_default_context(cafile=profile.ca_bundle or certifi.where())
                if profile.verify_tls
                else ssl._create_unverified_context()
            )
        except (OSError, ssl.SSLError):
            raise IntegrationError("Unable to load TLS configuration") from None
        self._opener = request.build_opener(
            _NoRedirect(), request.HTTPSHandler(context=context)
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self):
        """Close this adapter for further use."""
        self._closed = True

    def capabilities(self):
        """Describe supported reads and their limits."""
        return {
            "metadata_discovery": "supported",
            "writes": "experimental_reviewed_create_update_delete",
            "assignments": "experimental_reviewed_owner_and_tag",
            "contract_import": "experimental_optional_datahub_odcs_ingestion",
            "odps_export": "sdk_preserved_sources_only",
            "odpc_catalog": "paginated_listing_and_bounded_search",
            "server_version": "unknown",
            "permissions": "unknown",
        }

    def _get(self, path, params):
        if self._closed:
            raise IntegrationError("Adapter is closed")
        url = self.profile.base_url + path + "?" + urlencode(params, doseq=True)
        req = request.Request(
            url,
            method="GET",
            headers={
                "Authorization": "Bearer " + self.profile.token(),
                "Accept": "application/json",
            },
        )
        try:
            with self._opener.open(
                req, timeout=self.profile.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                raise PlatformError("Platform response exceeds size limit")
            data = json.loads(raw.decode("utf-8"))
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise PlatformError(
                "Platform request returned HTTP " + str(status), status
            ) from None
        except (error.URLError, TimeoutError, OSError, ValueError, HTTPException):
            raise PlatformError(
                "Platform request failed or returned invalid JSON"
            ) from None
        if not isinstance(data, dict):
            raise PlatformError("DataHub returned an unexpected response")
        return data

    def _write(self, path, params, body):
        """Send one write; never retry an uncertain outcome."""
        self.require_write_access()
        if self._closed:
            raise IntegrationError("Adapter is closed")
        url = self.profile.base_url + path + "?" + urlencode(params, doseq=True)
        req = request.Request(
            url,
            method="POST",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self.profile.token(),
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with self._opener.open(
                req, timeout=self.profile.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
                if response.status not in (200, 201) or len(raw) > 5 * 1024 * 1024:
                    raise IntegrationError(
                        "DataHub write was not confirmed; inspect the target before retrying"
                    )
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            if status >= 500 or status in (408, 429) or 300 <= status < 400:
                raise IntegrationError(
                    "DataHub write outcome is uncertain; inspect the target before retrying"
                ) from None
            raise PlatformError(
                "Platform request returned HTTP " + str(status), status
            ) from None
        except (error.URLError, TimeoutError, OSError, HTTPException):
            raise IntegrationError(
                "DataHub write outcome is uncertain; inspect the target before retrying"
            ) from None

    def review_domain_create(self, *, name, domain_id, description, parent=None):
        """Review a domain creation."""
        from ._datahub_write import review_domain_create

        return review_domain_create(
            self, name=name, domain_id=domain_id, description=description, parent=parent
        )

    def create_domain(
        self, *, name, domain_id, description, reviewed_sha256, parent=None
    ):
        """Create a reviewed domain."""
        from ._datahub_write import create_domain

        return create_domain(
            self,
            name=name,
            domain_id=domain_id,
            description=description,
            parent=parent,
            reviewed_sha256=reviewed_sha256,
        )

    def review_create(self, source_yaml, *, domain, language="en"):
        """Review an ODPS product creation."""
        from ._datahub_write import review_create

        return review_create(self, source_yaml, domain, language)

    def create_product(self, source_yaml, *, domain, reviewed_sha256, language="en"):
        """Create a previously reviewed ODPS product."""
        from ._datahub_write import create_product

        return create_product(self, source_yaml, domain, reviewed_sha256, language)

    def review_update(self, product_id, *, title=None, description=None):
        """Review a native product title or description update."""
        from ._datahub_write import review_update

        return review_update(self, product_id, title, description)

    def update_product(
        self, product_id, *, reviewed_sha256, title=None, description=None
    ):
        """Apply a reviewed, conditional native product update."""
        from ._datahub_write import update_product

        return update_product(self, product_id, reviewed_sha256, title, description)

    def review_contract_import(self, source_yaml, *, product_id):
        """Review ODCS ingestion and DataHub product links."""
        from ._datahub_contract import review_contract_import

        return review_contract_import(self, source_yaml, product_id)

    def import_contract(self, source_yaml, *, product_id, reviewed_sha256):
        """Ingest and link an explicitly reviewed ODCS contract."""
        from ._datahub_contract import import_contract

        return import_contract(self, source_yaml, product_id, reviewed_sha256)

    def get_preserved_contract_source(self, product_id):
        """Retrieve the integrity-checked preserved ODCS source."""
        from ._datahub_contract import get_preserved_contract

        return get_preserved_contract(self, product_id)

    def review_assignments(self, product_id, *, owners=None, tags=None, domain=None):
        """Review additive owner and tag assignments."""
        from ._datahub_write import review_assignments

        return review_assignments(self, product_id, owners, tags, domain)

    def assign_metadata(
        self, product_id, *, reviewed_sha256, owners=None, tags=None, domain=None
    ):
        """Apply reviewed owner and tag assignments."""
        from ._datahub_write import assign_metadata

        return assign_metadata(self, product_id, reviewed_sha256, owners, tags, domain)

    def compare_product(self, source_yaml, *, product_id):
        """Compare source with the preserved ODPS and current native fields."""
        from ._datahub_write import compare_product

        return compare_product(self, source_yaml, product_id)

    def export_odps(self, product_id):
        """Restore an SDK-preserved ODPS document."""
        from ._datahub_write import export_odps

        return export_odps(self, product_id)

    def review_delete(self, product_id):
        """Review permanent deletion against a current snapshot."""
        from ._datahub_write import review_delete

        return review_delete(self, product_id)

    def delete_product(self, product_id, *, reviewed_sha256, confirm_permanent):
        """Delete a reviewed product permanently."""
        from ._datahub_write import delete_product

        return delete_product(self, product_id, reviewed_sha256, confirm_permanent)

    def _delete(self, path, params):
        """Send one permanent deletion without retrying uncertain outcomes."""
        self.require_write_access()
        if self._closed:
            raise IntegrationError("Adapter is closed")
        url = self.profile.base_url + path + "?" + urlencode(params, doseq=True)
        req = request.Request(
            url,
            method="DELETE",
            headers={
                "Authorization": "Bearer " + self.profile.token(),
                "Accept": "application/json",
            },
        )
        try:
            with self._opener.open(
                req, timeout=self.profile.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
                if response.status not in (200, 204) or len(raw) > 5 * 1024 * 1024:
                    raise IntegrationError(
                        "DataHub deletion was not confirmed; inspect the target before retrying"
                    )
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            if status >= 500 or status in (408, 429) or 300 <= status < 400:
                raise IntegrationError(
                    "DataHub deletion outcome is uncertain; inspect the target before retrying"
                ) from None
            raise PlatformError(
                "Platform request returned HTTP " + str(status), status
            ) from None
        except (error.URLError, TimeoutError, OSError, HTTPException):
            raise IntegrationError(
                "DataHub deletion outcome is uncertain; inspect the target before retrying"
            ) from None

    def _search_page(self, kind, query, limit, cursor=None):
        aspects = [kind + "Key", kind + "Properties"]
        params = {"query": query, "count": limit, "aspects": aspects}
        if cursor is not None:
            if not isinstance(cursor, str) or not cursor or len(cursor) > 16384:
                raise IntegrationError("Invalid DataHub pagination cursor")
            params["scrollId"] = cursor
        data = self._get(
            "/openapi/v3/entity/" + kind,
            params,
        )
        entities = data.get("entities")
        if not isinstance(entities, list) or len(entities) > limit:
            raise PlatformError("DataHub returned an unexpected search response")
        next_cursor = data.get("scrollId")
        if next_cursor is not None and (
            not isinstance(next_cursor, str)
            or not next_cursor
            or len(next_cursor) > 16384
        ):
            raise PlatformError("DataHub returned an invalid pagination cursor")
        return {
            "products": [_reference(item, kind) for item in entities],
            "next_cursor": next_cursor,
        }

    def _search(self, kind, query, limit):
        return self._search_page(kind, query, limit)["products"]

    def list_products_page(self, *, limit=20, cursor=None):
        """List one page and its opaque DataHub continuation cursor."""
        self._validate_limit(limit)
        return self._search_page("dataProduct", "*", limit, cursor)

    def search_products_page(self, query, *, limit=20, cursor=None):
        """Search one page and return its continuation cursor."""
        self._validate_limit(limit)
        self._validate_text(query)
        return self._search_page("dataProduct", query, limit, cursor)

    def list_products(self, *, limit=20):
        """List a bounded page of visible data products."""
        self._validate_limit(limit)
        return self._search("dataProduct", "*", limit)

    def search_products(self, query, *, limit=20):
        """Search a bounded page of data products."""
        self._validate_limit(limit)
        self._validate_text(query)
        return self._search("dataProduct", query, limit)

    def list_products_odpc(self, *, limit=20, max_pages=100):
        """Map a complete bounded product listing to an ODPC catalog."""
        from ._datahub_catalog import catalog

        if (
            isinstance(max_pages, bool)
            or not isinstance(max_pages, int)
            or not 1 <= max_pages <= 1000
        ):
            raise IntegrationError("Catalog page limit must be between 1 and 1000")
        products = []
        cursor = None
        seen = set()
        for _ in range(max_pages):
            page = self.list_products_page(limit=limit, cursor=cursor)
            products.extend(page["products"])
            cursor = page["next_cursor"]
            if cursor is None:
                return catalog(
                    self, products, operation="list", limit=limit, complete=True
                )
            if cursor in seen:
                raise IntegrationError("DataHub repeated a pagination cursor")
            seen.add(cursor)
        raise IntegrationError("DataHub product listing exceeded the page limit")

    def search_products_odpc(self, query, *, limit=20):
        """Map one bounded product search page to an ODPC catalog."""
        from ._datahub_catalog import catalog

        return catalog(
            self,
            self.search_products(query, limit=limit),
            operation="search",
            limit=limit,
        )

    def list_domains(self, *, limit=20):
        """List a bounded page of visible domains."""
        self._validate_limit(limit)
        return self._search("domain", "*", limit)

    def list_domains_page(self, *, limit=20, cursor=None):
        """List one domain page and its continuation cursor."""
        self._validate_limit(limit)
        page = self._search_page("domain", "*", limit, cursor)
        return {"domains": page["products"], "next_cursor": page["next_cursor"]}

    def get_lineage(self, asset_id, *, limit=20):
        """Retrieve one bounded page of direct dataset lineage in each direction."""
        self._validate_limit(limit)
        self._validate_text(asset_id)
        if not asset_id.startswith("urn:li:dataset:"):
            raise IntegrationError("A DataHub dataset URN is required")
        result = {
            "asset_id": asset_id,
            "upstream": [],
            "downstream": [],
            "incomplete": True,
        }
        for key, direction in (("upstream", "OUTGOING"), ("downstream", "INCOMING")):
            data = self._get(
                "/openapi/relationships/v1/",
                {
                    "urn": asset_id,
                    "relationshipTypes": "DownstreamOf",
                    "direction": direction,
                    "start": 0,
                    "count": limit,
                },
            )
            entities = data.get("entities")
            if not isinstance(entities, list) or len(entities) > limit:
                raise PlatformError("DataHub returned an unexpected lineage response")
            for entity in entities:
                if not isinstance(entity, dict) or not isinstance(
                    entity.get("urn"), str
                ):
                    raise PlatformError("DataHub returned an invalid lineage reference")
                result[key].append(
                    {
                        "urn": entity["urn"],
                        "relationshipType": entity.get("relationshipType"),
                    }
                )
        return result

    @staticmethod
    def _validate_limit(limit):
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise IntegrationError("Discovery limit must be between 1 and 100")

    @staticmethod
    def _validate_text(value):
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > 1024
            or any(ord(c) < 32 for c in value)
        ):
            raise IntegrationError("Invalid product ID or search query")

    def get_native(self, urn):
        """Retrieve selected native metadata for a product or dataset URN."""
        self._validate_text(urn)
        if urn.startswith("urn:li:dataProduct:"):
            aspects = [
                "dataProductKey",
                "dataProductProperties",
                "ownership",
                "domains",
                "globalTags",
                "glossaryTerms",
            ]
        elif urn.startswith("urn:li:dataset:"):
            aspects = [
                "datasetKey",
                "datasetProperties",
                "schemaMetadata",
                "ownership",
                "domains",
                "globalTags",
                "glossaryTerms",
            ]
        else:
            raise IntegrationError("Expected a DataHub product or dataset URN")
        data = self._get(
            "/openapi/entities/v1/latest", {"urns": urn, "aspectNames": aspects}
        )
        responses = data.get("responses")
        if not isinstance(responses, dict):
            raise PlatformError("DataHub returned an unexpected entity response")
        entity = responses.get(urn)
        if not isinstance(entity, dict) or not isinstance(entity.get("aspects"), dict):
            raise PlatformError("DataHub entity was not found or is inaccessible")
        if (
            urn.startswith("urn:li:dataProduct:")
            and "dataProductProperties" not in entity["aspects"]
        ):
            raise PlatformError(
                "DataHub entity properties were not found or are inaccessible"
            )
        return entity

    def get_product(self, product_id):
        """Retrieve a native product with provenance."""
        from ._datahub_write import _product_urn
        from .openmetadata import ProductResult, Provenance

        urn = _product_urn(product_id)
        data = self.get_native(urn)
        provenance = Provenance(
            self.profile.name,
            "datahub",
            urn,
            None,
            "datahub-json",
            datetime.now(timezone.utc).isoformat(),
        )
        return ProductResult(data, provenance)

    def check_connection(self):
        """Check read access without inferring write permissions."""
        self._search("dataset", "*", 1)
        return {
            "status": "connected",
            "read": "dataset search succeeded",
            "write_permission": "unknown",
            "server_version": "unknown",
        }

    def discover_context(self, *, product_id=None, query=None, limit=20):
        """Collect a bounded page of data-product and catalog metadata."""
        if not product_id and not query:
            raise IntegrationError("Provide a product ID or search query")
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise IntegrationError("Discovery limit must be between 1 and 100")
        for value in (product_id, query):
            if value is not None and (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 1024
                or any(ord(c) < 32 for c in value)
            ):
                raise IntegrationError("Invalid product ID or search query")
        if product_id and not product_id.startswith("urn:li:dataProduct:"):
            raise IntegrationError("Product ID must be a DataHub data product URN")
        result = {
            "product": None,
            "candidates": [],
            "assets": [],
            "lineage": [],
            "contracts": [],
            "errors": [],
            "incomplete": True,
            "notes": [
                "Results are bounded and require review; no sample rows were retrieved.",
                "Search covers datasets and data products; linked dataset lineage is bounded to one hop. Stored contracts are not evidence of native enforcement.",
            ],
        }
        if product_id:
            try:
                data = self._get(
                    "/openapi/entities/v1/latest",
                    {
                        "urns": product_id,
                        "aspectNames": ["dataProductKey", "dataProductProperties"],
                    },
                )
                responses = data.get("responses")
                if not isinstance(responses, dict):
                    raise PlatformError(
                        "DataHub returned an unexpected product response"
                    )
                product = responses.get(product_id)
                if not isinstance(product, dict) or not isinstance(
                    product.get("aspects"), dict
                ):
                    raise PlatformError(
                        "DataHub product was not found or is inaccessible"
                    )
                if "dataProductProperties" not in product["aspects"]:
                    raise PlatformError(
                        "DataHub product properties were not found or are inaccessible"
                    )
                entity = {"urn": product_id, **product["aspects"]}
                result["product"] = _reference(entity, "dataProduct")
                properties = _aspect(entity, "dataProductProperties")
                custom = properties.get("customProperties") or {}
                if isinstance(custom, dict) and (
                    "odcsSdkSource" in custom or "odcsSdkSourceSha256" in custom
                ):
                    source = custom.get("odcsSdkSource")
                    digest = custom.get("odcsSdkSourceSha256")
                    if (
                        isinstance(source, str)
                        and len(source.encode("utf-8")) <= 1024 * 1024
                        and hashlib.sha256(source.encode("utf-8")).hexdigest() == digest
                    ):
                        result["contracts"].append(
                            {
                                "origin": "SDK-preserved ODCS source",
                                "provenance": {
                                    "connection": self.profile.name,
                                    "platform": "datahub",
                                    "product_id": product_id,
                                },
                                "validation_status": "integrity checked only",
                                "content_status": "stored source; native enforcement not established",
                                "size_bytes": len(source.encode("utf-8")),
                                "sha256": digest,
                                "yaml": source,
                            }
                        )
                    else:
                        result["errors"].append(
                            {
                                "resource": "preserved ODCS source",
                                "message": "Stored contract failed integrity checks",
                                "incomplete": True,
                            }
                        )
                assets = properties.get("assets") or []
                if not isinstance(assets, list):
                    raise PlatformError("DataHub returned unexpected product assets")
                for asset in assets[:limit]:
                    if isinstance(asset, str):
                        result["assets"].append({"id": asset})
                    elif isinstance(asset, dict) and isinstance(
                        asset.get("destinationUrn"), str
                    ):
                        result["assets"].append({"id": asset["destinationUrn"]})
                result["product"]["assets"] = result["assets"]
            except PlatformError as exc:
                result["errors"].append(
                    {"resource": "product", "message": str(exc), "status": exc.status}
                )
            for asset in result["assets"]:
                identifier = asset.get("id")
                if isinstance(identifier, str) and identifier.startswith(
                    "urn:li:dataset:"
                ):
                    try:
                        result["lineage"].append(
                            self.get_lineage(identifier, limit=limit)
                        )
                    except IntegrationError as exc:
                        result["errors"].append(
                            {
                                "resource": "dataset lineage",
                                "message": str(exc),
                                "status": getattr(exc, "status", None),
                                "incomplete": True,
                            }
                        )
        if query:
            for kind in ("dataset", "dataProduct"):
                try:
                    result["candidates"].extend(self._search(kind, query, limit))
                except PlatformError as exc:
                    result["errors"].append(
                        {
                            "resource": kind + " search",
                            "message": str(exc),
                            "status": exc.status,
                        }
                    )
            result["candidates"] = result["candidates"][:limit]
        return result
