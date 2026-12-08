"""Databricks Ontos native product access."""

import json
import ssl
from urllib import error, request
from urllib.parse import urlencode
from uuid import UUID

import certifi

from open_data_products.integrations.adapter import PlatformAdapter
from open_data_products.integrations.config import IntegrationError


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OntosAdapter(PlatformAdapter):
    """Connect to Ontos using Databricks unified authentication."""

    def __init__(self, profile):
        if profile.platform != "databricks" or not profile.workspace_url:
            raise IntegrationError("An Ontos connection is required")
        super().__init__(profile)
        try:
            from databricks.sdk.core import Config
        except ImportError:
            raise IntegrationError(
                "Install Databricks support with pip install 'open-data-products[databricks]'"
            ) from None
        try:
            self._auth = Config(
                host=profile.workspace_url, auth_type="external-browser"
            )
        except Exception:
            raise IntegrationError(
                "Unable to configure Databricks authentication"
            ) from None
        self._opener = request.build_opener(
            _NoRedirect(),
            request.HTTPSHandler(
                context=ssl.create_default_context(cafile=certifi.where())
            ),
        )
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        """Close this adapter."""
        self._closed = True

    def capabilities(self):
        """Describe implemented operations."""
        return {
            "list_products": "supported",
            "get_native": "supported",
            "writes": "requires professional-databricks",
        }

    def _request(self, method, path, body=None):
        if self._closed:
            raise IntegrationError("Adapter is closed")
        if method != "GET":
            raise IntegrationError("Remote writes require professional-databricks")
        try:
            headers = self._auth.authenticate()
            if not headers.get("Authorization"):
                raise ValueError("missing authorization")
            headers = {
                "Authorization": headers["Authorization"],
                "Accept": "application/json",
            }
            data = None
            if body is not None:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            req = request.Request(
                self.profile.base_url + "/api/" + path,
                headers=headers,
                data=data,
                method=method,
            )
            with self._opener.open(
                req, timeout=self.profile.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                raise IntegrationError("Ontos response exceeds the size limit")
            return json.loads(raw) if raw else None
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise IntegrationError("Ontos returned HTTP " + str(status)) from None
        except IntegrationError:
            raise
        except Exception:
            raise IntegrationError("Ontos request or authentication failed") from None

    def check_connection(self):
        """Check product-list access without modifying Ontos."""
        self.list_products()
        return {"status": "connected"}

    def list_products(self):
        """Retrieve visible Ontos product records."""
        result = self._request("GET", "data-products")
        if not isinstance(result, list):
            raise IntegrationError("Ontos returned an unexpected product list")
        return result

    def list_products_odpc(self):
        """Return visible Ontos products as an ODPC catalog."""
        from ._ontos_catalog import list_odpc_catalog

        return list_odpc_catalog(self)

    def search_products(self, query):
        """Search the Ontos shared index."""
        if not isinstance(query, str) or not query.strip() or len(query) > 1024:
            raise IntegrationError("Search query must contain 1 to 1024 characters")
        if any(ord(c) < 32 for c in query):
            raise IntegrationError("Search query contains invalid control characters")
        result = self._request("GET", "search?" + urlencode({"search_term": query}))
        if not isinstance(result, list):
            raise IntegrationError("Ontos returned an unexpected search response")
        return result

    def search_products_odpc(self, query, *, offset=0, limit=20):
        """Return Ontos product search results as an ODPC catalog."""
        from ._ontos_catalog import search_odpc_catalog

        return search_odpc_catalog(self, query, offset=offset, limit=limit)

    def get_product(self, product_id):
        """Retrieve one Ontos product by UUID."""
        try:
            product_id = str(UUID(product_id))
        except (ValueError, TypeError, AttributeError):
            raise IntegrationError("Ontos product ID must be a UUID") from None
        result = self._request("GET", "data-products/" + product_id)
        if not isinstance(result, dict) or result.get("id") != product_id:
            raise IntegrationError("Ontos returned an unexpected product")
        return result

    def get_product_contracts(self, product_id):
        """Retrieve contract IDs linked to a product's deliverables."""
        result = self._request(
            "GET", "data-products/" + str(UUID(product_id)) + "/contracts"
        )
        if not isinstance(result, list):
            raise IntegrationError("Ontos returned an unexpected product contract list")
        return result

    def list_product_versions(self, product_id):
        """Return visible versions in an Ontos product family."""
        result = self._request(
            "GET", "data-products/" + str(UUID(product_id)) + "/versions"
        )
        if not isinstance(result, list):
            raise IntegrationError("Ontos returned an unexpected version list")
        return result

    def export_odps(self, product_id):
        """Return a validated ODPS 4.1 or 4.2 document preserved in Ontos."""
        from ._ontos_mapping import restore_odps

        return restore_odps(self.get_product(product_id))

    def compare_product(self, source_yaml, *, product_id):
        """Compare a proposed ODPS document with an Ontos product."""
        from ._ontos_comparison import compare_product_source

        return compare_product_source(self, source_yaml, product_id=product_id)
