"""Bounded Databricks workspace API access using existing OAuth settings."""

import json
import ssl
from urllib import error, request
from urllib.parse import quote, urlencode, urlsplit

import certifi

from open_data_products.integrations.config import IntegrationError
from open_data_products.integrations.adapter import PlatformAdapter
from .ontos import _NoRedirect


class DatabricksAPIError(IntegrationError):
    """A sanitized Databricks HTTP error with its status code."""

    def __init__(self, status):
        super().__init__("Databricks returned HTTP " + str(status))
        self.status = status


class DatabricksWorkspace:
    """Use a configured Databricks workspace without depending on Ontos APIs."""

    def __init__(self, profile):
        if profile.platform != "databricks" or not profile.workspace_url:
            raise IntegrationError("A Databricks workspace connection is required")
        url = profile.workspace_url
        try:
            parts = urlsplit(url) if isinstance(url, str) else None
            port = parts.port if parts else None
            valid = (
                parts
                and parts.scheme == "https"
                and parts.hostname
                and parts.username is None
                and parts.password is None
                and not parts.query
                and not parts.fragment
                and parts.path in ("", "/")
                and not any(
                    char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url
                )
                and (port is None or 1 <= port <= 65535)
            )
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise IntegrationError("Databricks workspace must be an HTTPS origin")
        try:
            from databricks.sdk.core import Config
        except ImportError:
            raise IntegrationError(
                "Install Databricks support with pip install 'open-data-products[databricks]'"
            ) from None
        try:
            self._auth = Config(
                host=profile.workspace_url.rstrip("/"), auth_type="external-browser"
            )
        except Exception:
            raise IntegrationError(
                "Unable to configure Databricks authentication"
            ) from None
        self.profile = profile
        self._opener = request.build_opener(
            _NoRedirect(),
            request.HTTPSHandler(
                context=ssl.create_default_context(cafile=certifi.where())
            ),
        )

    def request(self, method, path, *, query=None, body=None):
        """Make one bounded read-only request."""
        if method != "GET" or body is not None:
            raise IntegrationError("Databricks workspace access is read-only")
        if not path.startswith("/api/") or "?" in path or "#" in path:
            raise IntegrationError("Invalid Databricks endpoint")
        try:
            authorization = self._auth.authenticate().get("Authorization")
            if not authorization:
                raise ValueError("Missing authorization")
            headers = {"Authorization": authorization, "Accept": "application/json"}
            url = (
                self.profile.workspace_url.rstrip("/")
                + path
                + ("?" + urlencode(query) if query else "")
            )
            req = request.Request(url, method=method, headers=headers)
            with self._opener.open(
                req, timeout=self.profile.timeout_seconds
            ) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError("Response too large")
            payload = json.loads(raw) if raw else {}
            if not isinstance(payload, dict):
                raise ValueError("Unexpected response")
            return payload
        except error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise DatabricksAPIError(status) from None
        except IntegrationError:
            raise
        except Exception:
            raise IntegrationError(
                "Databricks request or authentication failed"
            ) from None


def list_page(client, path, key, *, size, token=None, filters=None):
    """Return one permission-limited page, preserving the continuation token."""
    if type(size) is not int or not 1 <= size <= 100:
        raise IntegrationError("Page size must be between 1 and 100")
    if token is not None and (
        not isinstance(token, str) or not token or len(token) > 4096
    ):
        raise IntegrationError("Invalid continuation token")
    query = dict(filters or {})
    query["page_size" if "marketplace-" in path else "max_results"] = size
    if token:
        query["page_token"] = token
    result = client.request("GET", path, query=query)
    entries = result.get(key, [])
    next_token = result.get("next_page_token")
    if (
        not isinstance(entries, list)
        or len(entries) > size
        or any(not isinstance(entry, dict) for entry in entries)
        or (
            next_token is not None
            and (not isinstance(next_token, str) or len(next_token) > 4096)
        )
    ):
        raise IntegrationError("Databricks returned an unexpected page")
    return entries, next_token or None


def _name(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value in (".", "..")
        or len(value) > 1024
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise IntegrationError("A valid Databricks name is required")
    return value


def unity_object(client, kind, name):
    """Retrieve and validate one catalog or schema identity."""
    if kind not in ("catalogs", "schemas"):
        raise IntegrationError("Unsupported Unity Catalog object")
    name = _name(name)
    result = client.request(
        "GET", "/api/2.1/unity-catalog/" + kind + "/" + quote(name, safe="")
    )
    expected = name if kind == "catalogs" else name.rsplit(".", 1)[-1]
    if result.get("name") != expected or (
        kind == "schemas" and result.get("full_name") != name
    ):
        raise IntegrationError("Unity Catalog object identity could not be verified")
    return {
        "object": {
            key: result[key]
            for key in ("name", "full_name", "comment", "owner", "updated_at")
            if key in result
        },
        "scope": "Permission-limited metadata; access to contained data is not verified.",
    }


def unity_catalogs(client, *, size=50, token=None):
    """List a single page of visible catalogs."""
    rows, next_token = list_page(
        client, "/api/2.1/unity-catalog/catalogs", "catalogs", size=size, token=token
    )
    return _page(rows, next_token, ("name", "comment", "catalog_type", "browse_only"))


def unity_schemas(client, catalog, *, size=50, token=None):
    """List a single page of schemas in a catalog."""
    rows, next_token = list_page(
        client,
        "/api/2.1/unity-catalog/schemas",
        "schemas",
        size=size,
        token=token,
        filters={"catalog_name": _name(catalog)},
    )
    return _page(
        rows,
        next_token,
        ("name", "full_name", "catalog_name", "comment", "browse_only"),
    )


def unity_tables(client, catalog, schema, *, size=50, token=None):
    """List a single page of table and view metadata."""
    rows, next_token = list_page(
        client,
        "/api/2.1/unity-catalog/tables",
        "tables",
        size=size,
        token=token,
        filters={
            "catalog_name": _name(catalog),
            "schema_name": _name(schema),
            "omit_columns": "true",
            "omit_properties": "true",
            "omit_username": "true",
        },
    )
    return _page(
        rows,
        next_token,
        (
            "name",
            "full_name",
            "table_type",
            "data_source_format",
            "comment",
            "browse_only",
        ),
    )


def unity_table(client, name):
    """Retrieve one table's available column metadata."""
    value = client.request(
        "GET", "/api/2.1/unity-catalog/tables/" + quote(_name(name), safe="")
    )
    columns = value.get("columns")
    if columns is not None and (
        not isinstance(columns, list) or any(not isinstance(c, dict) for c in columns)
    ):
        raise IntegrationError("Databricks returned unexpected column metadata")
    return {
        "table": {
            k: value[k]
            for k in (
                "name",
                "full_name",
                "table_type",
                "data_source_format",
                "comment",
                "browse_only",
            )
            if k in value
        },
        "columns": (
            None
            if columns is None
            else [
                {
                    k: c[k]
                    for k in (
                        "name",
                        "type_name",
                        "type_text",
                        "nullable",
                        "position",
                        "comment",
                    )
                    if k in c
                }
                for c in columns
            ]
        ),
        "scope": "Permission-limited metadata; this does not verify access to data or contract conformance.",
    }


def _page(rows, next_token, fields):
    return {
        "items": [{k: row[k] for k in fields if k in row} for row in rows],
        "next_page_token": next_token,
        "scope": "Permission-limited results; absence does not establish that an asset does not exist.",
    }


def marketplace_list(client, *, scope, size=50, token=None):
    """List a page of provider or consumer Marketplace listings."""
    if scope not in ("provider", "consumer"):
        raise IntegrationError("Choose provider or consumer listings")
    path = (
        "/api/2.0/marketplace-provider/listings"
        if scope == "provider"
        else "/api/2.1/marketplace-consumer/listings"
    )
    rows, next_token = list_page(client, path, "listings", size=size, token=token)
    return {
        "items": [_listing_summary(row) for row in rows],
        "next_page_token": next_token,
        "scope": "Listings visible to the selected account; listing visibility does not establish data access.",
    }


def _listing_summary(row):
    summary = row.get("summary") if isinstance(row.get("summary"), dict) else {}
    result = {
        "id": row.get("id"),
        **{
            k: summary[k]
            for k in ("name", "subtitle", "status", "listing_type", "provider_id")
            if k in summary
        },
    }
    setting = summary.get("setting")
    if isinstance(setting, dict) and isinstance(setting.get("visibility"), str):
        result["visibility"] = setting["visibility"]
    return result


def marketplace_get(client, listing_id, *, scope="consumer"):
    """Inspect one listing without returning credentials or asset contents."""
    if scope not in ("provider", "consumer"):
        raise IntegrationError("Choose provider or consumer listings")
    path = (
        "/api/2.0/marketplace-provider/listings/"
        if scope == "provider"
        else "/api/2.1/marketplace-consumer/listings/"
    )
    value = client.request("GET", path + quote(_name(listing_id), safe=""))
    listing = value.get("listing")
    if not isinstance(listing, dict):
        raise IntegrationError("Databricks returned an unexpected listing")
    detail = listing.get("detail") if isinstance(listing.get("detail"), dict) else {}
    return {
        "listing": _listing_summary(listing),
        "detail": {
            k: detail[k]
            for k in ("description", "documentation_link", "license", "pricing_model")
            if k in detail
        },
        "scope": "A listing does not establish that assets are shared or accessible.",
    }


def compare_contract(client, name, contract_path, *, model=None):
    """Compare one local contract model with visible Unity Catalog columns."""
    from pathlib import Path
    from open_data_products.contracts import extract_contract_schema

    path = Path(contract_path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise IntegrationError("Contract must be a local regular file at most 1 MiB")
    try:
        schema = extract_contract_schema(str(path))
    except (ValueError, OSError, UnicodeError):
        raise IntegrationError("Unable to load the local Data Contract") from None
    models = [entry for entry in schema.models if model is None or entry.name == model]
    if len(models) != 1:
        raise IntegrationError("Select exactly one contract schema model using --model")
    model_data = models[0]
    if not model_data.fields or len({field.name for field in model_data.fields}) != len(
        model_data.fields
    ):
        raise IntegrationError(
            "The contract model has no fields or has duplicate field names"
        )
    table = unity_table(client, name)
    columns = table["columns"]
    if columns is None:
        raise IntegrationError(
            "Column metadata was not returned; comparison is unverified"
        )
    if any(not isinstance(column.get("name"), str) for column in columns) or len(
        {column["name"] for column in columns}
    ) != len(columns):
        raise IntegrationError("Unity Catalog returned ambiguous column metadata")
    by_name = {column["name"]: column for column in columns}
    contract_names = {field.name for field in model_data.fields}
    comparisons = []
    for field in model_data.fields:
        column = by_name.get(field.name)
        if column is None:
            comparisons.append(
                {
                    "field": field.name,
                    "status": "missing",
                    "type": "unverified",
                    "required": "unverified",
                }
            )
            continue
        native_type = column.get("type_text") or column.get("type_name")
        if (
            field.type
            and isinstance(native_type, str)
            and field.type.strip().lower() == native_type.strip().lower()
        ):
            type_status = "matched"
        else:
            type_status = "unverified"
        nullable = column.get("nullable")
        required_status = (
            "conflicting_metadata"
            if field.required and nullable is True
            else "matched" if field.required and nullable is False else "unverified"
        )
        comparisons.append(
            {
                "field": field.name,
                "status": "found",
                "contract_type": field.type,
                "catalog_type": native_type,
                "type": type_status,
                "required": required_status,
            }
        )
    return {
        "table": table["table"],
        "model": model_data.name,
        "fields": comparisons,
        "extra_columns": sorted(set(by_name) - contract_names),
        "scope": "Exact field-name and declared metadata comparison only; no data, access, type equivalence, contract validation, or production readiness was verified.",
    }


class DatabricksWorkspaceAdapter(PlatformAdapter):
    """Expose a service-specific read-only connection check."""

    def __init__(self, profile):
        super().__init__(profile)
        self.client = DatabricksWorkspace(profile)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def capabilities(self):
        return {
            "workspace_metadata": "supported",
            "writes": "not supported by this adapter",
        }

    def check_connection(self):
        if self.profile.databricks_service == "marketplace":
            marketplace_list(self.client, scope="consumer", size=1)
        else:
            unity_catalogs(self.client, size=1)
        return {
            "status": "connected",
            "scope": "read-only metadata request succeeded; write permissions are unverified",
        }

    def close(self):
        """Close the workspace adapter."""


def statement_status(client, statement_id):
    """Inspect a SQL statement state without returning query results or logs."""
    import re

    if not isinstance(statement_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,128}", statement_id
    ):
        raise IntegrationError("A valid SQL statement ID is required")
    payload = client.request(
        "GET", "/api/2.0/sql/statements/" + quote(statement_id, safe="")
    )
    status = payload.get("status")
    if not isinstance(status, dict) or status.get("state") not in (
        "PENDING",
        "RUNNING",
        "SUCCEEDED",
        "FAILED",
        "CANCELED",
        "CLOSED",
    ):
        raise IntegrationError("Databricks returned an unexpected statement state")
    if payload.get("statement_id") != statement_id:
        raise IntegrationError("SQL statement identity could not be verified")
    return {
        "statement_id": statement_id,
        "state": status["state"],
        "scope": "Statement state only; table metadata and data were not checked.",
    }
