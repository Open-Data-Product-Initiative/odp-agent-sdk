"""OpenMetadata read operations and reviewed ODPS creation."""

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import re
import ssl
import time
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING
from urllib import error, request
from urllib.parse import quote, urlencode

import certifi
import yaml

from ..agent import validate_document
from ..odps.versions import detect_version
from ..results import ValidationResult
from .adapter import PlatformAdapter
from .config import ConnectionProfile, IntegrationError

if TYPE_CHECKING:
    from .create import CreateResult, CreateReview
    from .delete import DeleteResult, DeleteReview
    from .domains import DomainCreateResult, DomainCreateReview
    from .contracts import ContractImportResult, ContractImportReview
    from ._comparison import ProductComparison
    from .update import UpdateResult, UpdateReview
    from ._openmetadata_extensions import ExtensionReview


class PlatformError(IntegrationError):
    """A sanitized platform request error."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


class UnsupportedOperation(IntegrationError):
    """An operation not implemented by this adapter."""


@dataclass(frozen=True)
class Provenance:
    """Source identity and retrieval evidence without connection credentials."""

    profile: str
    platform: str
    product_id: Optional[str]
    fqn: Optional[str]
    source_format: str
    retrieved_at: str
    revision: Optional[str] = None


@dataclass
class ProductResult:
    """Retrieved data with provenance and optional validation findings."""

    data: object
    provenance: Provenance
    validation: Optional[ValidationResult] = None
    warnings: Tuple[str, ...] = ()


@dataclass
class ProductPage:
    """A page of native products and an opaque continuation cursor."""

    products: List[object]
    after: Optional[str]
    provenance: Provenance


@dataclass
class ProductSearchPage:
    """A bounded product-search page with platform total and offset state."""

    products: List[Dict[str, object]]
    offset: int
    limit: int
    total: int
    total_relation: str
    next_offset: Optional[int]
    provenance: Provenance
    warnings: Tuple[str, ...] = ()


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(
        self, req: object, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> None:
        return None


def __getattr__(name):
    """Resolve OpenMetadata-specific exports from the extension."""
    if name not in {
        "OpenMetadataAdapter",
        "NormalizedOdpsExport",
        "UpdatedDateChange",
        "normalize_openmetadata_updated_dates",
    }:
        raise AttributeError(name)
    try:
        from importlib import import_module

        module = import_module("open_data_products_openmetadata.openmetadata")
    except ModuleNotFoundError as exc:
        if exc.name != "open_data_products_openmetadata":
            raise

        def unavailable(*args, **kwargs):
            raise IntegrationError(
                "Install OpenMetadata support with pip install 'open-data-products[openmetadata]'"
            )

        return unavailable
    return getattr(module, name)
