"""CLI bindings for platform integration operations."""

from dataclasses import asdict
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Dict, List, Tuple
from uuid import UUID

from ..cli_core import print_error_payload
from .config import IntegrationError, _UniqueLoader


def add_integrations_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the integrations command tree."""
    parser = subparsers.add_parser(
        "api",
        help="Advanced reviewed OpenMetadata operations",
        description="Inspect connections and review platform operations.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  open-data-products openmetadata api list --config connections.yaml\n"
            "  open-data-products openmetadata api check openmetadata --config connections.yaml\n\n"
            "Next steps:\n"
            "  Use open-data-products openmetadata api COMMAND --help for options.\n"
            "  Writes require review and explicit execution."
        ),
    )
    commands = parser.add_subparsers(
        dest="integration_command", metavar="INTEGRATION_COMMAND", required=True
    )
    profiles = commands.add_parser("list", help="List configured connection names")
    profiles.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    profiles.add_argument("--json", action="store_true", help="Emit structured JSON")
    check = commands.add_parser("check", help="Check read connectivity")
    check.add_argument("connection", help="Named connection profile")
    check.add_argument("--config", required=True, help="Connection configuration YAML")
    check.add_argument("--json", action="store_true", help="Emit structured JSON")
    discovery = commands.add_parser(
        "discover", help="Discover bounded read-only context"
    )
    discovery.add_argument("connection", help="Named connection profile")
    discovery.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    discovery.add_argument("--id", help="Data product UUID to inspect")
    discovery.add_argument("--query", help="Catalog search query")
    discovery.add_argument(
        "--limit", type=int, default=20, help="Maximum results (default: 20)"
    )
    discovery.add_argument("--json", action="store_true", help="Emit structured JSON")
    domains = commands.add_parser("domains", help="List available OpenMetadata domains")
    domains.add_argument("connection", help="Named connection profile")
    domains.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    domains.add_argument(
        "--limit", type=int, default=100, help="Maximum results (default: 100)"
    )
    domains.add_argument("--after", help="Pagination cursor from the previous page")
    domains.add_argument("--json", action="store_true", help="Emit structured JSON")
    domain_create = commands.add_parser(
        "domain-create", help="Review or create an OpenMetadata domain"
    )
    domain_create.add_argument("connection", help="Named connection profile")
    domain_create.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    domain_create.add_argument("--name", required=True, help="Domain name")
    domain_create.add_argument(
        "--description", required=True, help="Domain description"
    )
    domain_create.add_argument(
        "--type",
        required=True,
        choices=("Source-aligned", "Consumer-aligned", "Aggregate"),
        help="OpenMetadata domain type",
    )
    domain_create.add_argument("--display-name", help="Optional display name")
    domain_create.add_argument("--parent", help="Parent domain FQN for a subdomain")
    domain_create.add_argument(
        "--execute",
        action="store_true",
        help="Execute the previously reviewed operation",
    )
    domain_create.add_argument(
        "--reviewed-sha256", help="Digest from the reviewed operation"
    )
    domain_create.add_argument(
        "--json", action="store_true", help="Emit structured JSON"
    )
    products = commands.add_parser(
        "products", help="Read, create, update or delete platform products"
    )
    actions = products.add_subparsers(dest="integration_action", required=True)
    listing = actions.add_parser("list", help="List one page of products")
    listing.add_argument("connection", help="Named connection profile")
    listing.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    listing.add_argument(
        "--limit", type=int, default=100, help="Maximum results (default: 100)"
    )
    listing.add_argument("--after", help="Pagination cursor from the previous page")
    listing.add_argument("--json", action="store_true", help="Emit structured JSON")
    search = actions.add_parser("search", help="Search platform data products")
    search.add_argument("connection", help="Named connection profile")
    search.add_argument("--config", required=True, help="Connection configuration YAML")
    search.add_argument("--query", required=True, help="OpenMetadata search query")
    search.add_argument(
        "--offset", type=int, default=0, help="Search result offset (default: 0)"
    )
    search.add_argument(
        "--limit", type=int, default=20, help="Maximum results (default: 20)"
    )
    search.add_argument("--json", action="store_true", help="Emit structured JSON")
    compare = actions.add_parser(
        "compare", help="Compare source ODPS with a retrieved product"
    )
    compare.add_argument("connection", help="Named connection profile")
    compare.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    compare.add_argument("--id", required=True, help="Platform product ID")
    compare.add_argument("--source", required=True, help="Reviewed ODPS YAML")
    compare.add_argument(
        "--domain", required=True, help="Intended destination domain FQN"
    )
    compare.add_argument(
        "--language", default="en", help="ODPS detail language (default: en)"
    )
    compare.add_argument(
        "--output", help="Save the comparison JSON without overwriting"
    )
    compare.add_argument("--json", action="store_true", help="Emit structured JSON")
    get = actions.add_parser("get", help="Retrieve a product")
    get.add_argument("connection", help="Named connection profile")
    get.add_argument("--config", required=True, help="Connection configuration YAML")
    get.add_argument("--id", required=True, help="Platform product UUID")
    get.add_argument(
        "--format",
        choices=("odps", "native"),
        default="odps",
        help="Response format (default: odps)",
    )
    get.add_argument(
        "--include-extensions",
        action="store_true",
        help="Include native custom properties",
    )
    get.add_argument(
        "--include-domains",
        action="store_true",
        help="Include native domain references",
    )
    get.add_argument("--output", help="Write the retrieved document; never overwrites")
    get.add_argument("--provenance", help="Write a separate provenance JSON file")
    get.add_argument(
        "--normalize-updated-timestamps",
        action="store_true",
        help="Derive UTC dates from OpenMetadata millisecond timestamps; save the original and provenance",
    )
    get.add_argument(
        "--strict",
        choices=("true", "false"),
        default="true",
        help="Block invalid ODPS when true (default); allow it with findings when false",
    )
    get.add_argument("--json", action="store_true", help="Emit structured JSON")
    create = actions.add_parser(
        "create", help="Review or explicitly create an ODPS product"
    )
    create.add_argument("connection", help="Named connection profile")
    create.add_argument("--config", required=True, help="Connection configuration YAML")
    create.add_argument("--source", required=True, help="Local ODPS YAML source")
    create.add_argument(
        "--domain",
        required=True,
        help="Destination OpenMetadata domain FQN; quote multiword values",
    )
    create.add_argument(
        "--language", default="en", help="ODPS detail language (default: en)"
    )
    create.add_argument(
        "--owner",
        action="append",
        dest="owners",
        help="Add an existing user:NAME or team:FQN; repeatable",
    )
    create.add_argument(
        "--no-owner",
        action="store_true",
        help="Do not assign the authenticated user by default",
    )
    create.add_argument(
        "--tag",
        action="append",
        dest="tags",
        help="Add an existing classification tag FQN; repeatable",
    )
    create.add_argument(
        "--execute", action="store_true", help="Execute a reviewed creation"
    )
    create.add_argument(
        "--reviewed-sha256", help="Digest from a previous create review"
    )
    create.add_argument("--json", action="store_true", help="Emit structured JSON")
    extensions = actions.add_parser(
        "publish-fields",
        help="Review or publish selected ODPS fields as custom properties",
    )
    extensions.add_argument("connection", help="Named OpenMetadata connection")
    extensions.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    extensions.add_argument("--id", required=True, help="Target data product UUID")
    extensions.add_argument("--source", required=True, help="Local ODPS YAML source")
    extensions.add_argument(
        "--field",
        dest="fields",
        action="append",
        required=True,
        help="ODPS JSON pointer to publish; repeat for each field",
    )
    extensions.add_argument(
        "--execute", action="store_true", help="Execute the reviewed operation"
    )
    extensions.add_argument("--reviewed-sha256", help="Digest from a previous review")
    extensions.add_argument("--json", action="store_true", help="Emit structured JSON")
    recover = actions.add_parser(
        "recover-create",
        help="Find possible outcomes of an uncertain create (read-only)",
    )
    recover.add_argument("connection", help="Named connection profile")
    recover.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    recover.add_argument(
        "--source", required=True, help="ODPS source used in the uncertain create"
    )
    recover.add_argument(
        "--domain",
        required=True,
        help="Destination domain FQN used in the create; quote the value",
    )
    recover.add_argument(
        "--language", default="en", help="ODPS detail language (default: en)"
    )
    recover.add_argument(
        "--max-pages",
        type=int,
        default=10,
        help="Maximum product-list pages to inspect (default: 10)",
    )
    recover.add_argument("--json", action="store_true", help="Emit structured JSON")
    contract = actions.add_parser(
        "contract-import", help="Review or import an ODCS contract for a data product"
    )
    contract.add_argument("connection", help="Named connection profile")
    contract.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    contract.add_argument("--id", required=True, help="Target data product UUID")
    contract.add_argument("--source", required=True, help="Local ODCS YAML document")
    contract.add_argument(
        "--object-name", help="Explicit schema object name for multi-object contracts"
    )
    contract.add_argument(
        "--execute",
        action="store_true",
        help="Execute the previously reviewed operation",
    )
    contract.add_argument(
        "--reviewed-sha256", help="Digest from the reviewed operation"
    )
    contract.add_argument("--json", action="store_true", help="Emit structured JSON")
    contract_get = actions.add_parser(
        "contract-get", help="Retrieve a data product's effective contract"
    )
    contract_get.add_argument("connection", help="Named connection profile")
    contract_get.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    contract_get.add_argument("--id", required=True, help="Target data product UUID")
    contract_get.add_argument(
        "--json", action="store_true", help="Emit structured JSON"
    )
    contract_source = actions.add_parser(
        "contract-source", help="Save the original SDK-preserved ODCS contract"
    )
    contract_source.add_argument("connection", help="Named connection profile")
    contract_source.add_argument(
        "--config", required=True, help="Connection configuration YAML"
    )
    contract_source.add_argument("--id", required=True, help="Target data product UUID")
    contract_source.add_argument(
        "--output", required=True, help="Destination for preserved ODCS source"
    )
    contract_source.add_argument(
        "--json", action="store_true", help="Emit structured JSON"
    )
    delete = actions.add_parser("delete", help="Review or permanently delete a product")
    delete.add_argument("connection", help="Named connection profile")
    delete.add_argument("--config", required=True, help="Connection configuration YAML")
    delete.add_argument("--id", required=True, help="Platform product UUID")
    delete.add_argument(
        "--execute", action="store_true", help="Execute a reviewed deletion"
    )
    delete.add_argument(
        "--reviewed-sha256", help="Digest from a previous deletion review"
    )
    delete.add_argument(
        "--confirm-permanent",
        action="store_true",
        help="Acknowledge permanent, recursive deletion",
    )
    delete.add_argument("--json", action="store_true", help="Emit structured JSON")
    update = actions.add_parser(
        "update", help="Review or update a product's title, description or domain"
    )
    update.add_argument("connection", help="Named connection profile")
    update.add_argument("--config", required=True, help="Connection configuration YAML")
    update.add_argument("--id", required=True, help="Platform product UUID")
    update.add_argument("--title", help="New product display title")
    update.add_argument(
        "--input", "-i", help="ODPS YAML or JSON file to review for this update"
    )
    update.add_argument("--description", help="New product description")
    update.add_argument(
        "--owner",
        action="append",
        dest="owners",
        help="Add an existing user:NAME or team:FQN; repeatable",
    )
    update.add_argument(
        "--tag",
        action="append",
        dest="tags",
        help="Add an existing classification tag FQN; repeatable",
    )
    update.add_argument(
        "--domain", help="Replace existing domains with this domain FQN"
    )
    update.add_argument(
        "--execute",
        action="store_true",
        help="Execute the previously reviewed operation",
    )
    update.add_argument(
        "--reviewed-sha256", help="Digest from a previous update review"
    )
    update.add_argument("--json", action="store_true", help="Emit structured JSON")


def _save_output_set(files: List[Tuple[Path, str]]) -> None:
    """Stage output files and roll back files created by a failed save."""
    staged = []
    published = []
    remaining = []
    failed = False
    interrupted = False
    try:
        for target, data in files:
            fd, name = tempfile.mkstemp(prefix=".odps-", dir=str(target.parent))
            staged.append(Path(name))
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(data)
        for (target, _), temporary in zip(files, staged):
            stat = temporary.stat()
            os.link(str(temporary), str(target))
            published.append((target, stat.st_dev, stat.st_ino))
    except (OSError, UnicodeError, KeyboardInterrupt) as exc:
        failed = True
        interrupted = isinstance(exc, KeyboardInterrupt)
        for target, device, inode in reversed(published):
            try:
                stat = target.stat()
                if (stat.st_dev, stat.st_ino) == (device, inode):
                    target.unlink()
                else:
                    remaining.append(target.name)
            except FileNotFoundError:
                pass
            except OSError:
                remaining.append(target.name)
    finally:
        for temporary in staged:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                remaining.append(temporary.name)
    if interrupted and not remaining:
        raise KeyboardInterrupt
    if failed or remaining:
        suffix = (
            "; files requiring inspection: " + ", ".join(remaining) if remaining else ""
        )
        message = (
            "Unable to save the complete output set"
            if failed
            else "Output was saved but temporary files could not be removed"
        )
        raise IntegrationError(message + suffix) from None


def handle_integrations(args: argparse.Namespace) -> int:
    """Dispatch advanced operations to the OpenMetadata extension."""
    try:
        from open_data_products_openmetadata.cli import handle_integrations as handle
    except ModuleNotFoundError as exc:
        if exc.name != "open_data_products_openmetadata":
            raise
        print_error_payload(
            "Install OpenMetadata support with pip install 'open-data-products[openmetadata]'",
            as_json=getattr(args, "json", False),
        )
        return 1
    return handle(args)
