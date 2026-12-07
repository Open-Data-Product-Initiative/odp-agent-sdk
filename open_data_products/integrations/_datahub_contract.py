"""Reviewed ODCS ingestion through DataHub's optional ODCS source."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import yaml

from ..contracts.datacontract_cli_adapter import validate_contract
from ._datahub_write import _digest, _product_urn, _snapshot
from .config import IntegrationError
from ._source import _load_unambiguous_yaml

_SOURCE = "odcsSdkSource"
_HASH = "odcsSdkSourceSha256"


def _validate_source(source):
    with tempfile.TemporaryDirectory(prefix="odps-odcs-validate-") as folder:
        path = Path(folder) / "contract.yaml"
        path.write_text(source, encoding="utf-8")
        validation = validate_contract(str(path))
    if not validation.passed:
        raise IntegrationError(
            "ODCS validation failed or datacontract-cli is unavailable"
        )


def _plan(adapter, source, product_id):
    _product_urn(product_id)
    if (
        not isinstance(source, str)
        or not source.strip()
        or len(source.encode("utf-8")) > 1024 * 1024
    ):
        raise IntegrationError("ODCS source is missing or exceeds 1 MiB")
    document = _load_unambiguous_yaml(source)
    if (
        not isinstance(document, dict)
        or document.get("kind") != "DataContract"
        or document.get("apiVersion") not in ("v3.1.0", "3.1.0")
    ):
        raise IntegrationError("Only ODCS 3.1.0 DataContract documents are supported")
    ident, version, schema = (
        document.get("id"),
        document.get("version"),
        document.get("schema"),
    )
    if (
        not isinstance(ident, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", ident)
        or not isinstance(version, str)
        or not version.strip()
        or not isinstance(schema, list)
        or not 1 <= len(schema) <= 100
    ):
        raise IntegrationError(
            "ODCS requires a safe ID, version, and one to 100 schema objects"
        )
    names = []
    for obj in schema:
        name = obj.get("name") if isinstance(obj, dict) else None
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name)
            or name in names
        ):
            raise IntegrationError(
                "ODCS schema object names must be unique safe identifiers"
            )
        names.append(name)
    _validate_source(source)
    path, current, revision = _snapshot(adapter, product_id)
    custom = current.get("customProperties") or {}
    if not isinstance(custom, dict):
        raise IntegrationError("DataHub product custom properties are invalid")
    if _SOURCE in custom or _HASH in custom:
        raise IntegrationError("A preserved contract already exists for this product")
    assets = current.get("assets") or []
    if not isinstance(assets, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("destinationUrn"), str)
        for item in assets
    ):
        raise IntegrationError("DataHub product assets are invalid")
    urns = [
        "urn:li:dataset:(urn:li:dataPlatform:odcs," + ident + "." + name + ",PROD)"
        for name in names
    ]
    executable = shutil.which("datahub")
    fingerprint = {
        "operation": "odcs-ingest",
        "source": source,
        "profile": adapter.profile.name,
        "base_url": adapter.profile.base_url,
        "product_id": product_id,
        "properties": current,
        "version": revision,
        "datasets": urns,
        "datahub_cli": executable,
    }
    return {
        "path": path,
        "current": current,
        "version": revision,
        "datasets": urns,
        "cli": executable,
        "review_sha256": _digest(fingerprint),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
    }


def review_contract_import(adapter, source, product_id):
    """Review ODCS ingestion and the resulting DataHub product links."""
    plan = _plan(adapter, source, product_id)
    return {
        "product_id": product_id,
        "logical_datasets": plan["datasets"],
        "source_sha256": plan["source_sha256"],
        "review_sha256": plan["review_sha256"],
        "write_enabled": not adapter.profile.read_only,
        "executable": bool(plan["cli"]) and not adapter.profile.read_only,
        "warnings": [
            "Requires the DataHub CLI with the ODCS source and datacontract-cli; plugin and server compatibility are unverified.",
            "Ingestion can create or update datasets, assertions, ownership and tags; it is not transactional.",
            "The source emits logical datasets and may link existing physical datasets; the SDK associates verified logical datasets with this product afterward.",
            "The ingestion source may record the temporary source-file location; the full contract is separately preserved in product metadata.",
        ],
    }


def _run_ingest(adapter, source, executable):
    with tempfile.TemporaryDirectory(prefix="odps-datahub-odcs-") as folder:
        path = Path(folder) / "contract.yaml"
        recipe_path = Path(folder) / "recipe.yaml"
        path.write_text(source, encoding="utf-8")
        sink = {
            "server": adapter.profile.base_url,
            "token": "${ODPS_DATAHUB_INGEST_TOKEN}",
            "mode": "SYNC",
            "retry_max_times": 0,
            "timeout_sec": adapter.profile.timeout_seconds,
            "disable_ssl_verification": not adapter.profile.verify_tls,
        }
        if adapter.profile.ca_bundle:
            sink["ca_certificate_path"] = adapter.profile.ca_bundle
        recipe = {
            "source": {
                "type": "odcs",
                "config": {
                    "path": str(path),
                    "strict_validation": True,
                    "stateful_ingestion": {"enabled": False},
                },
            },
            "sink": {"type": "datahub-rest", "config": sink},
        }
        recipe_path.write_text(
            yaml.safe_dump(recipe, sort_keys=False), encoding="utf-8"
        )
        env = os.environ.copy()
        env["ODPS_DATAHUB_INGEST_TOKEN"] = adapter.profile.token()
        try:
            result = subprocess.run(
                [executable, "ingest", "-c", str(recipe_path)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=300,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise IntegrationError(
                "DataHub ODCS ingestion outcome is uncertain; inspect datasets before retrying"
            ) from None
        if result.returncode != 0:
            raise IntegrationError(
                "DataHub ODCS ingestion failed or was partially applied; inspect datasets before retrying"
            )


def _verify_dataset(adapter, urn):
    data = adapter._get(
        "/openapi/entities/v1/latest",
        {"urns": urn, "aspectNames": ["datasetProperties", "schemaMetadata"]},
    )
    responses = data.get("responses")
    entity = responses.get(urn) if isinstance(responses, dict) else None
    aspects = entity.get("aspects") if isinstance(entity, dict) else None
    if (
        not isinstance(aspects, dict)
        or "datasetProperties" not in aspects
        or "schemaMetadata" not in aspects
    ):
        raise IntegrationError(
            "Ingested dataset metadata could not be verified; inspect before retrying"
        )


def _ensure_dataset_absent(adapter, urn):
    from .openmetadata import PlatformError

    try:
        data = adapter._get(
            "/openapi/entities/v1/latest",
            {"urns": urn, "aspectNames": ["datasetProperties"]},
        )
    except PlatformError as exc:
        if exc.status == 404:
            return
        raise
    responses = data.get("responses")
    if not isinstance(responses, dict):
        raise IntegrationError("DataHub dataset existence could not be checked")
    entity = responses.get(urn)
    if entity is not None and (
        not isinstance(entity, dict) or not isinstance(entity.get("aspects"), dict)
    ):
        raise IntegrationError("DataHub dataset existence could not be checked")
    if (
        isinstance(entity, dict)
        and isinstance(entity.get("aspects"), dict)
        and "datasetProperties" in entity["aspects"]
    ):
        raise IntegrationError(
            "A planned ODCS dataset already exists; import is blocked"
        )


def import_contract(adapter, source, product_id, reviewed_sha256):
    """Ingest ODCS, verify datasets, and link them to the reviewed product."""
    adapter.require_write_access()
    plan = _plan(adapter, source, product_id)
    if not isinstance(reviewed_sha256, str) or reviewed_sha256 != plan["review_sha256"]:
        raise IntegrationError("Contract review changed; review the operation again")
    if not plan["cli"]:
        raise IntegrationError(
            "Install acryl-datahub[odcs] to run DataHub ODCS ingestion"
        )
    for urn in plan["datasets"]:
        _ensure_dataset_absent(adapter, urn)
    _run_ingest(adapter, source, plan["cli"])
    for urn in plan["datasets"]:
        _verify_dataset(adapter, urn)
    path, current, version = _snapshot(adapter, product_id)
    if version != plan["version"] or _digest(current) != _digest(plan["current"]):
        raise IntegrationError(
            "ODCS ingestion completed but the product changed; inspect datasets and review again"
        )
    value = dict(current)
    assets = list(value.get("assets") or [])
    for urn in plan["datasets"]:
        if not any(item.get("destinationUrn") == urn for item in assets):
            assets.append({"destinationUrn": urn, "outputPort": False})
    value["assets"] = assets
    properties = dict(value.get("customProperties") or {})
    properties[_SOURCE], properties[_HASH] = source, plan["source_sha256"]
    value["customProperties"] = properties
    try:
        adapter._write(
            path,
            {"async": "false", "createIfNotExists": "false"},
            {"value": value, "headers": {"If-Version-Match": version}},
        )
    except IntegrationError as exc:
        raise IntegrationError(
            "ODCS ingestion completed but product linking failed or is uncertain; inspect before retrying"
        ) from exc
    return {
        "status": "ingested_and_linked",
        "product_id": product_id,
        "logical_datasets": plan["datasets"],
        "source_sha256": plan["source_sha256"],
        "verification": "dataset metadata verified; product link not re-read",
    }


def get_preserved_contract(adapter, product_id):
    """Retrieve the integrity-checked ODCS source preserved on a product."""
    _, value, _ = _snapshot(adapter, product_id)
    properties = value.get("customProperties") or {}
    if not isinstance(properties, dict):
        raise IntegrationError("DataHub product custom properties are invalid")
    source, digest = properties.get(_SOURCE), properties.get(_HASH)
    if (
        not isinstance(source, str)
        or len(source.encode("utf-8")) > 1024 * 1024
        or hashlib.sha256(source.encode("utf-8")).hexdigest() != digest
    ):
        raise IntegrationError("No valid SDK-preserved ODCS contract is available")
    return {"product_id": product_id, "source": source, "sha256": digest}
