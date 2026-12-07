"""Read-only Amazon DataZone product discovery."""

from typing import Any, Dict, Optional

from open_data_products.integrations.adapter import PlatformAdapter
from open_data_products.integrations.config import (
    ConnectionProfile,
    ConfigurationError,
    IntegrationError,
    load_integration_config,
)


class AWSDiscoveryError(IntegrationError):
    """A safe-to-display AWS discovery error."""

    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def _error(exc: Exception, operation: Optional[str] = None) -> AWSDiscoveryError:
    name = type(exc).__name__
    response = getattr(exc, "response", {})
    code = (
        response.get("Error", {}).get("Code", "") if isinstance(response, dict) else ""
    )
    if name in (
        "NoCredentialsError",
        "PartialCredentialsError",
        "NoRegionError",
        "ProfileNotFound",
    ):
        category = "configuration"
    elif code in (
        "AccessDeniedException",
        "UnauthorizedException",
        "AccessDenied",
    ):
        category = "permission"
    elif code in (
        "ExpiredToken",
        "ExpiredTokenException",
        "ExpiredTokenFault",
    ) or name in (
        "TokenRetrievalError",
        "UnauthorizedSSOTokenError",
        "SSOTokenLoadError",
        "CredentialRetrievalError",
    ):
        category = "credentials"
    elif "Throttl" in code or code in (
        "TooManyRequestsException",
        "RequestLimitExceeded",
    ):
        category = "throttling"
    elif code in (
        "ResourceNotFoundException",
        "ResourceNotFound",
        "EntityNotFoundException",
    ):
        category = "not_found"
    elif name in (
        "UnknownServiceError",
        "UnknownOperationError",
        "OperationNotFoundError",
        "AttributeError",
    ):
        category = "unsupported"
    elif name in (
        "EndpointConnectionError",
        "ConnectTimeoutError",
        "ReadTimeoutError",
        "ConnectionClosedError",
    ):
        category = "network"
    elif (
        code in ("ValidationException", "ValidationError")
        or name == "ParamValidationError"
    ):
        category = "configuration"
    else:
        category = "aws_error"
    message = "AWS discovery failed ({})".format(category)
    if category == "permission":
        if operation in (
            "get_data_product",
            "list_data_product_revisions",
            "search",
            "get_asset",
        ):
            advice = (
                "check project membership and AWS permissions with your administrator"
            )
        elif operation == "search_listings":
            advice = "check catalog access and AWS permissions with your administrator"
        elif operation == "get_domain":
            advice = "check domain access and AWS permissions with your administrator"
        elif operation == "get_table":
            advice = (
                "check Glue table access and AWS permissions with your administrator"
            )
        else:
            advice = "check the selected identity and AWS permissions with your administrator"
        message += "; " + advice
    elif category == "credentials":
        message += (
            "; for Identity Center, run 'open-data-products connect CONNECTION' "
            "interactively; otherwise renew the credential provider"
        )
    elif category == "configuration":
        if name in ("NoCredentialsError", "PartialCredentialsError"):
            message += "; configure AWS credentials or an Identity Center connection"
        elif name == "ProfileNotFound":
            message += "; check the profile in the selected connection"
        elif name == "NoRegionError":
            message += "; set the AWS region in the connection"
        else:
            message += "; check the connection settings and request parameters"
    elif category == "not_found":
        message += (
            "; check the ID, account, region and domain or catalog; "
            "also check access with your administrator"
        )
    elif category == "throttling":
        message += (
            "; wait and retry, or ask your administrator to review service quotas"
        )
    elif category == "network":
        message += "; check network access to AWS and retry"
    elif category == "unsupported":
        message += "; check the installed AWS dependency and SDK versions"
    return AWSDiscoveryError(category, message)


class AWSDiscovery(PlatformAdapter):
    """Discover AWS products without any write operations."""

    @classmethod
    def from_connection(
        cls,
        config: str = "connections.yaml",
        connection: Optional[str] = None,
        *,
        session: Any = None,
    ):
        """Load a named AWS connection without storing credentials."""
        try:
            profile = load_integration_config(config).select(connection)
        except ConfigurationError as exc:
            raise AWSDiscoveryError("configuration", str(exc)) from None
        return cls.from_profile(profile, session=session)

    @classmethod
    def from_profile(cls, profile: ConnectionProfile, *, session: Any = None):
        """Create a discovery service from a named AWS connection."""
        if profile.platform != "aws" or not profile.read_only:
            raise AWSDiscoveryError(
                "configuration", "Select a read-only AWS connection"
            )
        sso_session_created = bool(profile.aws_sso_start_url and session is None)
        if sso_session_created:
            from ._aws_sso import make_session

            try:
                session = make_session(profile)
            except ImportError:
                raise AWSDiscoveryError(
                    "configuration",
                    "Install the optional extra: open-data-products[aws]",
                ) from None
            except Exception as exc:
                raise _error(exc) from None
        service = cls(
            region=profile.aws_region, profile=profile.aws_profile, session=session
        )
        if sso_session_created:
            from botocore.config import Config

            service._config = Config(
                retries={"mode": "standard", "total_max_attempts": 3},
                connect_timeout=10,
                read_timeout=30,
            )
        service.domain = profile.aws_domain
        service.project = profile.aws_project
        service.profile = profile
        return service

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        """Release service resources."""

    def capabilities(self):
        """Describe the implemented AWS operations."""
        return {
            "reads": [
                "diagnose",
                "search_products",
                "get_product",
                "list_revisions",
                "get_asset",
                "get_glue_table",
                "draft_product",
                "compare_product",
            ],
            "writes": False,
        }

    def check_connection(self):
        """Check the named connection domain and caller."""
        result = self.diagnose(domain=getattr(self, "domain", None))
        return {"status": "connected", **result}

    def login(self):
        """Sign in interactively if this connection uses IAM Identity Center."""
        from ._aws_sso import login, profile_from_session

        profile = (
            self.profile
            if getattr(self.profile, "aws_sso_start_url", None)
            else profile_from_session(self.session)
        )
        login(profile)

    def __init__(
        self,
        *,
        region: Optional[str] = None,
        profile: Optional[str] = None,
        session: Any = None,
    ):
        try:
            if session is None:
                try:
                    import boto3
                    from botocore.config import Config
                except ImportError:
                    raise AWSDiscoveryError(
                        "configuration",
                        "Install the optional extra: open-data-products[aws]",
                    ) from None
                session = boto3.Session(profile_name=profile, region_name=region)
                self._config = Config(
                    retries={"mode": "standard", "total_max_attempts": 3},
                    connect_timeout=10,
                    read_timeout=30,
                )
            else:
                self._config = None
            self.session = session
            self.region = region or session.region_name
            if not self.region:
                raise AWSDiscoveryError("configuration", "An AWS region is required")
        except AWSDiscoveryError:
            raise
        except Exception as exc:
            raise _error(exc) from None

    def _client(self, service: str):
        try:
            kwargs = {"region_name": self.region}
            if self._config is not None:
                kwargs["config"] = self._config
            return self.session.client(service, **kwargs)
        except Exception as exc:
            raise _error(exc) from None

    def _call(self, client: Any, operation: str, **kwargs: Any) -> Dict[str, Any]:
        try:
            response = getattr(client, operation)(**kwargs)
        except Exception as exc:
            raise _error(exc, operation) from None
        if not isinstance(response, dict):
            raise AWSDiscoveryError(
                "unsupported", "AWS returned an unexpected response"
            )
        return response

    def diagnose(self, *, domain: Optional[str] = None) -> Dict[str, Any]:
        """Check caller identity and explicitly requested domain access."""
        domain = domain or getattr(self, "domain", None)
        if not domain:
            raise AWSDiscoveryError("configuration", "A domain is required")
        identity = self._call(self._client("sts"), "get_caller_identity")
        details = self._call(self._client("datazone"), "get_domain", identifier=domain)
        return {
            "region": self.region,
            "domain": domain,
            "caller_account": identity.get("Account"),
            "caller_arn": identity.get("Arn"),
            "domain_status": details.get("status"),
        }

    def search_products(
        self,
        *,
        domain: Optional[str] = None,
        scope: str,
        project: Optional[str] = None,
        query: Optional[str] = None,
        cursor: Optional[str] = None,
        max_pages: int = 10,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Search product inventory or published listings with bounded paging."""
        domain = domain or getattr(self, "domain", None)
        if not domain or scope not in ("inventory", "listings"):
            raise AWSDiscoveryError(
                "configuration", "A domain and valid scope are required"
            )
        if (
            isinstance(max_pages, bool)
            or not isinstance(max_pages, int)
            or not 1 <= max_pages <= 100
            or isinstance(page_size, bool)
            or not isinstance(page_size, int)
            or not 1 <= page_size <= 50
        ):
            raise AWSDiscoveryError(
                "configuration", "max_pages must be 1–100 and page_size 1–50"
            )
        client = self._client("datazone")
        operation = "search" if scope == "inventory" else "search_listings"
        params = {"domainIdentifier": domain, "maxResults": page_size}
        if scope == "inventory":
            params["searchScope"] = "DATA_PRODUCT"
            project = project or getattr(self, "project", None)
            if not project:
                raise AWSDiscoveryError(
                    "configuration",
                    "AWS inventory search requires a project ID in the connection; "
                    "edit the selected connection configuration (for connections.yaml, "
                    "use 'open-data-products config connections edit --name CONNECTION')",
                )
            params["owningProjectIdentifier"] = project
        if query is not None:
            params["searchText"] = query
        items = []
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise AWSDiscoveryError("configuration", "Invalid search cursor")
        seen = {cursor} if cursor else set()
        next_token = cursor
        pages = 0
        for _ in range(max_pages):
            if next_token:
                params["nextToken"] = next_token
            response = self._call(client, operation, **params)
            pages += 1
            page = response.get("items", [])
            if not isinstance(page, list):
                raise AWSDiscoveryError(
                    "unsupported", "AWS returned an unexpected search response"
                )
            key = "dataProductItem" if scope == "inventory" else "dataProductListing"
            for item in page:
                if not isinstance(item, dict):
                    raise AWSDiscoveryError(
                        "unsupported", "AWS returned an unexpected search item"
                    )
                if key in item:
                    if not isinstance(item[key], dict):
                        raise AWSDiscoveryError(
                            "unsupported", "AWS returned an unexpected product item"
                        )
                    items.append(item[key])
                elif scope != "listings" or "assetListing" not in item:
                    raise AWSDiscoveryError(
                        "unsupported", "AWS returned an unknown search item"
                    )
            next_token = response.get("nextToken")
            if not next_token:
                break
            if not isinstance(next_token, str) or next_token in seen:
                raise AWSDiscoveryError(
                    "unsupported", "AWS returned an invalid pagination token"
                )
            seen.add(next_token)
        return {
            "region": self.region,
            "domain": domain,
            "scope": scope,
            "items": items,
            "pages": pages,
            "complete": not bool(next_token),
            "next_cursor": next_token,
            "note": "Search results reflect caller visibility and may change while paging.",
        }

    def get_product(
        self,
        *,
        domain: Optional[str] = None,
        product_id: str,
        revision: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve an inventory product and its references."""
        domain = domain or getattr(self, "domain", None)
        if not domain or not product_id:
            raise AWSDiscoveryError(
                "configuration", "A domain and product ID are required"
            )
        params = {"domainIdentifier": domain, "identifier": product_id}
        if revision is not None:
            params["revision"] = revision
        product = self._call(self._client("datazone"), "get_data_product", **params)
        product.pop("ResponseMetadata", None)
        return {"region": self.region, "domain": domain, "product": product}

    def draft_product(self, *, product_id: str, language: str, revision=None):
        """Create an evidence-based partial ODPS draft without writing to AWS."""
        from ._aws_mapping import draft_product

        return draft_product(
            self, product_id=product_id, language=language, revision=revision
        )

    def compare_product(self, source, *, product_id: str, language: str, revision=None):
        """Compare an ODPS source with AWS product metadata without writing."""
        from ._aws_mapping import compare_product

        return compare_product(
            self, source, product_id=product_id, language=language, revision=revision
        )

    def list_revisions(
        self,
        *,
        domain: Optional[str] = None,
        product_id: str,
        max_pages: int = 10,
        cursor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve a bounded list of product revisions."""
        domain = domain or getattr(self, "domain", None)
        if (
            not domain
            or not product_id
            or isinstance(max_pages, bool)
            or not isinstance(max_pages, int)
            or not 1 <= max_pages <= 100
        ):
            raise AWSDiscoveryError(
                "configuration",
                "A domain, product ID and max_pages between 1 and 100 are required",
            )
        client = self._client("datazone")
        params = {
            "domainIdentifier": domain,
            "identifier": product_id,
            "maxResults": 50,
        }
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise AWSDiscoveryError("configuration", "Invalid revision cursor")
        seen, items = ({cursor} if cursor else set()), []
        token = cursor
        for _ in range(max_pages):
            if token:
                params["nextToken"] = token
            result = self._call(client, "list_data_product_revisions", **params)
            page = result.get("items")
            if not isinstance(page, list):
                raise AWSDiscoveryError(
                    "unsupported", "AWS returned an unexpected revision response"
                )
            items.extend(page)
            token = result.get("nextToken")
            if not token:
                break
            if not isinstance(token, str) or token in seen:
                raise AWSDiscoveryError(
                    "unsupported", "AWS returned an invalid pagination token"
                )
            seen.add(token)
        return {
            "region": self.region,
            "domain": domain,
            "product_id": product_id,
            "items": items,
            "complete": not bool(token),
            "next_cursor": token,
        }

    def get_asset(
        self,
        *,
        domain: Optional[str] = None,
        asset_id: str,
        revision: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Read one referenced DataZone asset without accessing data rows."""
        domain = domain or getattr(self, "domain", None)
        if not domain or not asset_id:
            raise AWSDiscoveryError(
                "configuration", "A domain and asset ID are required"
            )
        params = {"domainIdentifier": domain, "identifier": asset_id}
        if revision:
            params["revision"] = revision
        asset = self._call(self._client("datazone"), "get_asset", **params)
        asset.pop("ResponseMetadata", None)
        return {"region": self.region, "domain": domain, "asset": asset}

    def get_glue_table(
        self, *, database: str, table: str, catalog_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Read the column schema of an explicitly selected Glue table."""
        if not database or not table:
            raise AWSDiscoveryError(
                "configuration", "A Glue database and table are required"
            )
        params = {"DatabaseName": database, "Name": table}
        if catalog_id:
            params["CatalogId"] = catalog_id
        response = self._call(self._client("glue"), "get_table", **params)
        value = response.get("Table")
        if not isinstance(value, dict):
            raise AWSDiscoveryError(
                "unsupported", "AWS returned an unexpected Glue response"
            )
        storage = value.get("StorageDescriptor")
        if storage is None:
            raise AWSDiscoveryError(
                "unsupported", "Glue table has no supported storage schema"
            )
        if not isinstance(storage, dict):
            raise AWSDiscoveryError(
                "unsupported", "AWS returned an unexpected Glue schema"
            )
        if not isinstance(storage.get("Columns"), list) or not isinstance(
            value.get("PartitionKeys", []), list
        ):
            raise AWSDiscoveryError(
                "unsupported", "Glue table has no supported column schema"
            )
        return {
            "region": self.region,
            "database": database,
            "table": table,
            "catalog_id": catalog_id,
            "columns": storage.get("Columns", []),
            "partition_keys": value.get("PartitionKeys", []),
        }
