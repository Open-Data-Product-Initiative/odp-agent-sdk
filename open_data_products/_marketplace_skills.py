"""Join the configured marketplace's skill and product listings with the SDK bundle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Dict, List, Tuple
from urllib.parse import urlsplit

import yaml

from .skill_library import SkillLibraryError, _identity, _SHA

_SDK_SOURCE = "https://github.com/Open-Data-Product-Initiative/odp-agent-sdk/blob/"


def marketplace_origin(value: str) -> str:
    """Accept a host-configured HTTPS origin or a loopback preview."""
    parsed = urlsplit(value)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or not (
            parsed.scheme == "https"
            or (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        )
    ):
        raise SkillLibraryError("Expected an HTTPS marketplace origin or HTTP loopback")
    return value.rstrip("/")


def _sdk_records() -> Dict[str, dict]:
    # Wheels contain the same skill documents as the source checkout.
    folder = Path(__file__).parent / "_skill_documents"
    if not folder.is_dir():
        folder = Path(__file__).resolve().parents[1] / "skills"
    documents = sorted(folder.glob("*/SKILL.md"))
    if not documents:
        raise SkillLibraryError(
            "SDK skill documents are missing from this installation"
        )
    records = {}
    for path in documents:
        meta = yaml.safe_load(path.read_text(encoding="utf-8").split("---\n", 2)[1])
        ident = _identity(meta["name"])
        if path.parent.name != ident:
            raise SkillLibraryError("SDK skill name differs from its directory")
        records[ident] = {
            "id": ident,
            "name": ident,
            "purpose": meta["description"],
            "kind": "skill",
            "status": "bundled",
            "source_type": "sdk",
            "source_url": _SDK_SOURCE + "main/skills/" + ident + "/SKILL.md",
            "delivery": "sdk-repository",
            "environments": {
                "codex": {"status": "unknown"},
                "claude-code": {"status": "unknown"},
            },
        }
    return records


def _list(payload: dict, key: str) -> List[dict]:
    rows = payload[key]
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise SkillLibraryError("Invalid marketplace records: " + key)
    return rows


def marketplace_records(
    origin: str, read: Callable[[str], bytes]
) -> Tuple[str, List[dict]]:
    """Load complete marketplace listings, keeping ownership separate from use."""
    try:
        snapshot = json.loads(read(origin + "/api/skills"))
        catalog = json.loads(read(origin + "/api/catalog"))
        index = json.loads(read(origin + "/api/plugin-index"))
        if snapshot["schema_version"] != "1.0" or index["schema_version"] != "1.0":
            raise SkillLibraryError("Unsupported marketplace discovery schema")
        revision = snapshot["revision"]
        if not isinstance(revision, str) or not _SHA.fullmatch(revision):
            raise SkillLibraryError("Missing marketplace skill snapshot revision")
        records = {}
        sdk = _sdk_records()
        for skill in _list(snapshot, "skills"):
            ident = _identity(skill["id"])
            if ident in records:
                raise SkillLibraryError("Duplicate marketplace skill ID: " + ident)
            records[ident] = dict(skill, delivery="skill-library")
            for field in ("kind", "name", "purpose", "status"):
                if not isinstance(skill.get(field), str) or not skill[field]:
                    raise SkillLibraryError("Invalid marketplace skill " + field)
            source_url = skill.get("source_url") or ""
            if ident in sdk and source_url.startswith(_SDK_SOURCE):
                sdk.pop(ident)
        sdk_ids = {}
        for ident, skill in sdk.items():
            key = "sdk:" + ident if ident in records else ident
            records[key] = dict(skill, id=key, skill_id=ident)
            sdk_ids[ident] = key
        listings = {row["id"]: row for row in _list(index, "plugins")}
        for group in ("products", "pypi", "source"):
            for product in _list(catalog, group):
                slug = _identity(product["slug"])
                rows = _list(product, "skills") if "skills" in product else []
                if not rows:
                    continue
                listing = listings[slug]
                association = {
                    "store_plugin_id": slug,
                    "sdk_plugin_id": listing.get("sdk_plugin_id"),
                    "name": listing["name"],
                    "details_url": origin + "/plugins/" + slug + "/",
                    "license_class": listing["license_class"],
                    "availability": listing.get("availability", "unknown"),
                }
                distribution = (product.get("release") or {}).get(
                    "distribution"
                ) or product.get("distribution")
                for row in rows:
                    ident = _identity(row["name"])
                    source = row.get("source")
                    if source == "Open SDK":
                        key = sdk_ids.get(ident, ident)
                    else:
                        key = "plugin:" + slug + ":" + ident
                    if key not in records:
                        records[key] = {
                            "id": key,
                            "skill_id": ident,
                            "name": ident,
                            "purpose": row["description"],
                            "kind": "skill",
                            "status": "listed",
                            "source_type": "product-listing",
                            "environments": {
                                "codex": {"status": "unknown"},
                                "claude-code": {"status": "unknown"},
                            },
                            "plugins": (
                                None
                                if source == "Open SDK"
                                else [
                                    {
                                        "id": listing.get("sdk_plugin_id") or slug,
                                        "required": True,
                                        "store_plugin_id": slug,
                                        "license_class": (
                                            listing["license_class"]
                                            if listing["license_class"] != "free"
                                            else "unknown"
                                        ),
                                    }
                                ]
                            ),
                            "delivery": (
                                "sdk-repository"
                                if source == "Open SDK"
                                else "plugin-bundle"
                            ),
                        }
                    records[key].setdefault("product_listings", []).append(
                        dict(
                            association,
                            source=source,
                            distribution=distribution,
                            description=row["description"],
                            details=row.get("details"),
                        )
                    )
        return revision, [records[key] for key in sorted(records)]
    except (
        KeyError,
        TypeError,
        AttributeError,
        UnicodeError,
        json.JSONDecodeError,
    ) as exc:
        raise SkillLibraryError("Invalid marketplace discovery response") from exc
