"""Public adapters for Databricks Unity Catalog and Marketplace."""

from ._databricks_workspace import (
    DatabricksWorkspaceAdapter,
    compare_contract,
    marketplace_get,
    marketplace_list,
    statement_status,
    unity_catalogs,
    unity_schemas,
    unity_object,
    unity_table,
    unity_tables,
)


class UnityCatalogAdapter(DatabricksWorkspaceAdapter):
    """Inspect Unity Catalog objects."""

    def capabilities(self):
        """Describe available operations and their scope."""
        return {
            "catalogs": "read-only",
            "schemas": "read-only",
            "tables": "read-only",
            "contract_comparison": "metadata only",
        }

    def check_connection(self):
        """Check one page of catalog metadata."""
        unity_catalogs(self.client, size=1)
        return {
            "status": "connected",
            "scope": "read-only metadata request succeeded; write permissions are unverified",
        }

    def list_catalogs(self, *, size=50, token=None):
        """List a page of visible catalogs."""
        return unity_catalogs(self.client, size=size, token=token)

    def list_schemas(self, catalog, *, size=50, token=None):
        """List a page of schemas."""
        return unity_schemas(self.client, catalog, size=size, token=token)

    def list_tables(self, catalog, schema, *, size=50, token=None):
        """List a page of tables and views."""
        return unity_tables(self.client, catalog, schema, size=size, token=token)

    def get_object(self, kind, name):
        """Retrieve one catalog, schema or table."""
        if kind == "tables":
            return unity_table(self.client, name)
        return unity_object(self.client, kind, name)

    def compare_table_contract(self, name, contract_path, *, model=None):
        """Compare a local contract model with visible table metadata."""
        return compare_contract(self.client, name, contract_path, model=model)

    def get_statement_status(self, statement_id):
        """Inspect a SQL statement without returning result data."""
        return statement_status(self.client, statement_id)


class DatabricksMarketplaceAdapter(DatabricksWorkspaceAdapter):
    """Inspect Databricks Marketplace listings."""

    def capabilities(self):
        """Describe listing operations and their limits."""
        return {
            "listings": "read-only",
            "publication": "not supported",
            "shares": "not supported",
        }

    def check_connection(self):
        """Check one page of consumer listing metadata."""
        marketplace_list(self.client, scope="consumer", size=1)
        return {
            "status": "connected",
            "scope": "read-only consumer listing request succeeded; provider access is unverified",
        }

    def list_listings(self, *, scope="consumer", size=50, token=None):
        """List one page of provider or consumer listings."""
        return marketplace_list(self.client, scope=scope, size=size, token=token)

    def get_listing(self, listing_id, *, scope="consumer"):
        """Retrieve one consumer or provider listing's selected metadata."""
        return marketplace_get(self.client, listing_id, scope=scope)
