"""Shared source parsing and contract resolution for platform integrations."""

from pathlib import Path
from typing import Optional
from urllib import request
from urllib.parse import urlparse, urlsplit

import yaml

from .config import IntegrationError


class UnknownCreateOutcome(IntegrationError):
    """A create may have reached the server; inspect the target before retrying."""


class _UnambiguousLoader(yaml.SafeLoader):
    """Reject YAML mappings whose interpretation depends on key ordering."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                if key in result:
                    raise IntegrationError("ODPS YAML contains duplicate mapping keys")
                result[key] = self.construct_object(value_node, deep=deep)
            except TypeError:
                raise IntegrationError(
                    "ODPS YAML contains an invalid mapping key"
                ) from None
        return result


def _load_unambiguous_yaml(source: str) -> object:
    """Reject aliases, excessive nesting and duplicate keys before platform writes."""
    depth = 0
    try:
        for event in yaml.parse(source, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent):
                raise IntegrationError(
                    "ODPS YAML aliases are not supported for platform creation"
                )
            if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                depth += 1
                if depth > 64:
                    raise IntegrationError("ODPS YAML exceeds the nesting limit")
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                depth -= 1
        return yaml.load(source, Loader=_UnambiguousLoader)
    except (yaml.YAMLError, RecursionError):
        raise IntegrationError("Source is not valid ODPS YAML") from None


def _resolve_product_contract(
    document: object, source_path: Optional[str]
) -> Optional[str]:
    """Resolve one inline or linked ODCS 3.1 contract from an ODPS 4.1 product."""
    product = document.get("product") if isinstance(document, dict) else None
    contract = product.get("contract") if isinstance(product, dict) else None
    if contract is None:
        return None
    if not isinstance(contract, dict) or not contract:
        raise IntegrationError("Product contract is missing or invalid")
    if contract.get("type") not in (None, "ODCS"):
        raise IntegrationError("Only ODCS contracts can be imported with a product")
    inline = contract.get("spec")
    data: object
    links = [contract[key] for key in ("contractURL", "$ref") if key in contract]
    if (inline is not None and links) or len(links) > 1:
        raise IntegrationError(
            "Product contract must specify exactly one inline or linked source"
        )
    if inline is not None:
        if not isinstance(inline, dict):
            raise IntegrationError("Inline product contract must be a mapping")
        data = inline
        raw_source = None
    elif len(links) == 1 and isinstance(links[0], str) and links[0].strip():
        from ..contracts.loader import (
            _file_uri_path,
            _safe_http_uri,
            _safe_source_location,
        )

        location = links[0]
        parsed = urlsplit(location)
        if not parsed.scheme and not Path(location).is_absolute():
            if not source_path:
                raise IntegrationError(
                    "Relative contract links require the ODPS source file path"
                )
            location = str(Path(source_path).resolve().parent / location)
        try:
            parsed = urlsplit(location)
            if parsed.scheme in ("http", "https"):
                import ssl
                import certifi
                from .openmetadata import _NoRedirect

                _safe_http_uri(location)
                opener = request.build_opener(
                    _NoRedirect(),
                    request.HTTPSHandler(
                        context=ssl.create_default_context(cafile=certifi.where())
                    ),
                )
                with opener.open(
                    request.Request(
                        location,
                        headers={
                            "Accept": "application/yaml, text/yaml, application/json"
                        },
                    ),
                    timeout=10,
                ) as response:
                    raw = response.read(1024 * 1024 + 1)
            elif parsed.scheme in ("", "file") or Path(location).is_absolute():
                _safe_source_location(location)
                path = (
                    _file_uri_path(urlparse(location))
                    if parsed.scheme == "file"
                    else Path(location)
                )
                with path.open("rb") as handle:
                    raw = handle.read(1024 * 1024 + 1)
            else:
                raise ValueError("Unsupported contract URI")
            if len(raw) > 1024 * 1024:
                raise ValueError("Contract exceeds source limit")
            raw_source = raw.decode("utf-8")
            data = _load_unambiguous_yaml(raw_source)
        except (OSError, UnicodeError, ValueError, TypeError, IntegrationError):
            raise IntegrationError(
                "Cannot resolve the linked product contract"
            ) from None
    else:
        raise IntegrationError("Product contract has no resolvable inline spec or link")
    if (
        not isinstance(data, dict)
        or data.get("kind") != "DataContract"
        or data.get("apiVersion")
        not in (
            "v3.1.0",
            "3.1.0",
        )
    ):
        raise IntegrationError("Product contract must be an ODCS 3.1.0 DataContract")
    if not isinstance(data.get("version"), str) or not data["version"].strip():
        raise IntegrationError("ODCS contract version must be a nonempty string")
    source = (
        raw_source
        if raw_source is not None
        else yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    )
    if len(source.encode("utf-8")) > 1024 * 1024:
        raise IntegrationError("ODCS contract source exceeds the 1 MiB limit")
    return source


def _read_update_source(path: str) -> str:
    """Read a bounded local ODPS input file for a reviewed update."""
    source = Path(path)
    if source.suffix.lower() not in (".yaml", ".yml", ".json"):
        raise IntegrationError("Update input must be a YAML or JSON file")
    try:
        if source.stat().st_size > 5 * 1024 * 1024:
            raise IntegrationError("ODPS input is too large")
        return source.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise IntegrationError("Unable to read ODPS update input") from None
