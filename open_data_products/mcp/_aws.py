"""Read-only AWS product summaries for MCP."""

from ..integrations.aws import AWSDiscovery, AWSDiscoveryError
from ._response import json_envelope


def _service(args):
    if args.get("connection") or args.get("config") or not args.get("domain"):
        if any(args.get(k) for k in ("domain", "region", "profile")):
            raise AWSDiscoveryError(
                "configuration",
                "Use connection settings or direct AWS options, not both",
            )
        service = AWSDiscovery.from_connection(
            args.get("config", "connections.yaml"), args.get("connection")
        )
        return service, service.domain
    return (
        AWSDiscovery(region=args.get("region"), profile=args.get("profile")),
        args["domain"],
    )


def _search(args):
    service, domain = _service(args)
    result = service.search_products(
        domain=domain,
        scope=args["scope"],
        project=args.get("project"),
        query=args.get("query"),
        cursor=args.get("cursor"),
        max_pages=2,
        page_size=20,
    )
    keys = (
        "id",
        "name",
        "owningProjectId",
        "listingId",
        "listingRevision",
        "entityId",
        "entityRevision",
    )
    result["items"] = [
        {key: item[key] for key in keys if key in item} for item in result["items"]
    ]
    return json_envelope(result)


def _get(args):
    service, domain = _service(args)
    result = service.get_product(
        domain=domain,
        product_id=args["product_id"],
        revision=args.get("revision"),
    )
    product = result["product"]
    keys = ("id", "name", "domainId", "owningProjectId", "revision", "status")
    result["product"] = {key: product[key] for key in keys if key in product}
    result["product"]["asset_count"] = len(product.get("items", []))
    return json_envelope(result)


def tool_definitions(object_schema):
    """Define read-only AWS summary tools."""
    common = {
        "region": {"type": "string"},
        "profile": {"type": "string"},
        "domain": {"type": "string", "minLength": 1},
        "config": {"type": "string"},
        "connection": {"type": "string"},
    }
    return [
        {
            "name": "aws_search_products",
            "description": "Search accessible AWS inventory products or published listings; results are bounded summaries.",
            "class": "safe",
            "inputSchema": object_schema(
                {
                    **common,
                    "scope": {"type": "string", "enum": ["inventory", "listings"]},
                    "project": {"type": "string", "minLength": 1},
                    "query": {"type": "string"},
                    "cursor": {"type": "string", "minLength": 1},
                },
                ["scope"],
            ),
            "handler": _search,
        },
        {
            "name": "aws_get_product",
            "description": "Get an AWS inventory product summary without returning metadata forms.",
            "class": "safe",
            "inputSchema": object_schema(
                {
                    **common,
                    "product_id": {"type": "string", "minLength": 1},
                    "revision": {"type": "string"},
                },
                ["product_id"],
            ),
            "handler": _get,
        },
    ]
