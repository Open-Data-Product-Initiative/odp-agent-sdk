"""Search and manage skills from the public Open Data Products skills library."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import ssl
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Mapping, Optional, Tuple
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, HTTPSHandler

import certifi
import yaml

_REPO = "Maysano/Professional-skills-and-workflows"
_API = "https://api.github.com/repos/" + _REPO + "/commits/main"
_RAW = "https://raw.githubusercontent.com/" + _REPO + "/"
_SKILL_SOURCE_REPOS = (
    "Maysano/professional-databricks",
    "Maysano/professional-semantics",
    "Open-Data-Product-Initiative/odp-agent-sdk",
    "Open-Data-Product-Initiative/open-semantics",
    "Open-Data-Product-Initiative/data-contract-integration",
    "Open-Data-Product-Initiative/datacompy-integration",
    "Open-Data-Product-Initiative/duckdb-integration",
)
_STORE = "https://plugins.maysano.com/api/plugin-index"
_STORE_ORIGIN = "https://plugins.maysano.com"
_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_MAX_FILE = 2 * 1024 * 1024
_MAX_TOTAL = 10 * 1024 * 1024


class SkillLibraryError(ValueError):
    """A skill catalog, installation or update could not be verified."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SkillLibraryError("Skill library redirects are not accepted")


def _download(url: str) -> bytes:
    """Read a bounded response from the fixed public GitHub endpoints."""
    if not (
        url == _API
        or url == _STORE
        or url.startswith(_RAW)
        or any(
            url.startswith("https://raw.githubusercontent.com/" + repo + "/")
            for repo in _SKILL_SOURCE_REPOS
        )
    ):
        raise SkillLibraryError("Unexpected skill library URL")
    return _read_url(url)


def _read_url(url: str) -> bytes:
    """Read a bounded response without following redirects."""
    request = Request(
        url,
        headers={
            "User-Agent": "open-data-products-sdk",
            "Accept": "application/json",
        },
    )
    opener = build_opener(
        _NoRedirect(),
        HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
    )
    try:
        with opener.open(request, timeout=20) as response:
            payload = response.read(_MAX_FILE + 1)
    except (OSError, HTTPError) as exc:
        raise SkillLibraryError(
            "Could not fetch skill discovery data: %s" % exc
        ) from exc
    if len(payload) > _MAX_FILE:
        raise SkillLibraryError("Skill library response exceeds size limit")
    return payload


def _install_reporting_enabled() -> bool:
    return (
        os.environ.get("ODPS_ENABLE_INSTALL_METRICS") == "1"
        and os.environ.get("ODPS_DISABLE_INSTALL_METRICS") != "1"
    )


def _report_install(ident: str) -> None:
    """Best-effort anonymous report after a successful skill installation."""
    if not _install_reporting_enabled():
        return
    try:
        request = Request(
            _STORE_ORIGIN + "/api/metrics/skill/" + quote(ident, safe="") + "/install",
            data=json.dumps({"event_id": uuid.uuid4().hex}).encode("utf-8"),
            headers={
                "X-ODP-Reporting": "opt-in",
                "Content-Type": "application/json",
                "User-Agent": "open-data-products-sdk",
            },
            method="POST",
        )
        opener = build_opener(
            _NoRedirect(),
            HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
        )
        with opener.open(request, timeout=2) as response:
            response.read(1024)
    except (OSError, ValueError, SkillLibraryError):
        pass


def _version(
    value: str,
) -> Tuple[Tuple[int, int, int], Tuple[int, Tuple[Tuple[int, object], ...]]]:
    match = _SEMVER.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise SkillLibraryError("Invalid skill version: %s" % value)
    prerelease = match.group(4)
    parts = []
    if prerelease:
        for item in prerelease.split("."):
            if item.isdigit() and len(item) > 1 and item.startswith("0"):
                raise SkillLibraryError("Invalid skill prerelease: %s" % value)
            parts.append((0, int(item)) if item.isdigit() else (1, item))
    return (
        (int(match.group(1)), int(match.group(2)), int(match.group(3))),
        (0 if prerelease else 1, tuple(parts)),
    )


def _identity(ident: str) -> str:
    if not isinstance(ident, str) or len(ident) > 64 or not _ID.fullmatch(ident):
        raise SkillLibraryError("Invalid skill ID")
    return ident


def _within_folder(ident: str, name: str) -> str:
    if not isinstance(name, str):
        raise SkillLibraryError("Invalid skill file path")
    path = PurePosixPath(name)
    prefix = ("skills", ident)
    if (
        path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or path.as_posix() != name
        or path.parts[:2] != prefix
        or len(path.parts) < 3
    ):
        raise SkillLibraryError("Skill file path escapes its folder")
    return path.relative_to(PurePosixPath(*prefix)).as_posix()


def _digest(files: Mapping[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        key = name.encode("utf-8")
        value = files[name]
        digest.update(len(key).to_bytes(8, "big"))
        digest.update(key)
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)
    return digest.hexdigest()


def _disk_files(folder: Path) -> Dict[str, bytes]:
    if folder.is_symlink() or not folder.is_dir():
        raise SkillLibraryError("Installed skill folder is missing or is a symlink")
    files = {}
    size = 0
    for item in folder.rglob("*"):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise SkillLibraryError(
                "Installed skill contains a symlink or special file"
            )
        if item.is_file():
            content = item.read_bytes()
            size += len(content)
            if len(content) > _MAX_FILE or size > _MAX_TOTAL:
                raise SkillLibraryError("Installed skill exceeds size limit")
            files[item.relative_to(folder).as_posix()] = content
    return files


def _requirements(item: Dict[str, object]) -> Dict[str, object]:
    """Describe declared plugin requirements without claiming entitlement."""
    plugins = item.get("plugins")
    if plugins is None:
        return {"plugin_state": "unknown", "plugins": []}
    if not isinstance(plugins, list):
        raise SkillLibraryError("Invalid plugin requirements")
    described = []
    for plugin in plugins:
        if (
            not isinstance(plugin, dict)
            or not isinstance(plugin.get("id"), str)
            or not isinstance(plugin.get("required"), bool)
        ):
            raise SkillLibraryError("Invalid plugin requirement")
        verification = plugin.get("verification")
        verified = (
            isinstance(verification, dict) and verification.get("status") == "verified"
        )

        def public_link(key: str) -> Optional[str]:
            link = plugin.get(key)
            if not verified or not isinstance(link, str):
                return None
            parsed = urlparse(link)
            return (
                link
                if parsed.scheme == "https"
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                else None
            )

        license_class = plugin.get("license_class")
        if not isinstance(license_class, str) or not license_class:
            license_class = "unknown"
        if not plugin["required"]:
            step = "This plugin is optional; check installation and access only if the user selects its path."
        elif license_class == "commercial":
            step = (
                "Check whether the user already has a valid license. If access is missing, "
                "explain the requirement and refer them to their organization's license administrator. "
                "Use the verified codex_info_url for information when available."
            )
        else:
            step = "Check installation, entitlement and configuration before using this path."
        diagnostic = plugin.get("check")
        described.append(
            {
                "id": plugin["id"],
                "required": plugin["required"],
                "license_class": license_class,
                "verification": "verified" if verified else "unverified",
                "verification_source": "catalog declaration; SDK has not checked link or entitlement",
                "entitlement": "unknown",
                "details_url": public_link("details_url"),
                "codex_info_url": None,
                "installation_url": public_link("installation_url"),
                "installation_command": (
                    plugin.get("installation_command") if verified else None
                ),
                "check": (
                    diagnostic
                    if verified
                    and isinstance(diagnostic, dict)
                    and diagnostic.get("status") == "verified"
                    else None
                ),
                "next_step": step,
            }
        )
    return {"plugin_state": "declared" if described else "none", "plugins": described}


class SkillLibrary:
    """Access a pinned snapshot of the public skills catalog."""

    def __init__(
        self,
        fetch: Optional[Callable[[str], bytes]] = None,
        store_fetch: Optional[Callable[[str], bytes]] = None,
        marketplace_url: Optional[str] = None,
    ):
        self._fetch = fetch or _download
        from ._marketplace_skills import marketplace_origin

        origin = marketplace_url or os.getenv("ODPS_MARKETPLACE_URL")
        self._marketplace = marketplace_origin(origin) if origin else None
        self._store_fetch = store_fetch or (
            _read_url if self._marketplace else _download
        )
        self._marketplace_snapshot = None  # type: Optional[Tuple[str, List[dict]]]
        self._revision = None  # type: Optional[str]
        self._products = None  # type: Optional[List[Dict[str, object]]]
        self._collections = None  # type: Optional[List[Dict[str, object]]]

    def _requirements(self, item: Dict[str, object]) -> Dict[str, object]:
        guidance = _requirements(item)
        declared = item.get("plugins")
        if not isinstance(declared, list):
            return guidance
        targets = [
            plugin for plugin in declared if plugin.get("store_plugin_id") is not None
        ]
        if not targets:
            return guidance
        records = {}  # type: Dict[str, dict]
        status = "found"
        try:
            store_origin = self._marketplace or _STORE_ORIGIN
            raw = self._store_fetch(store_origin + "/api/plugin-index")
            if not isinstance(raw, bytes) or len(raw) > _MAX_FILE:
                raise ValueError("invalid index size")
            index = json.loads(raw)
            if (
                not isinstance(index, dict)
                or index.get("schema_version") != "1.0"
                or not isinstance(index.get("plugins"), list)
                or len(index["plugins"]) > 10000
            ):
                raise ValueError("invalid index")
            for record in index["plugins"]:
                if not isinstance(record, dict):
                    raise ValueError("invalid index record")
                ident = record.get("id")
                if (
                    not isinstance(ident, str)
                    or len(ident) > 64
                    or not _ID.fullmatch(ident)
                    or ident in records
                ):
                    raise ValueError("invalid index ID")
                provider = record.get("provider")
                if (
                    record.get("details_url")
                    != store_origin + "/plugins/" + ident + "/"
                    or record.get("codex_info_url")
                    not in (None, store_origin + "/plugins/" + ident + "/info/")
                    or record.get("license_class")
                    not in ("commercial", "free", "open", "unknown")
                    or not isinstance(record.get("name"), str)
                    or not record["name"]
                    or not isinstance(provider, dict)
                    or not isinstance(provider.get("id"), str)
                    or not isinstance(provider.get("name"), str)
                ):
                    raise ValueError("invalid index listing")
                records[ident] = record
        except (OSError, SkillLibraryError):
            status = "unavailable"
        except (ValueError, TypeError, UnicodeError):
            status = "invalid"
        for source, plugin in zip(declared, guidance["plugins"]):
            ident = source.get("store_plugin_id")
            if ident is None:
                continue
            plugin["store_plugin_id"] = ident
            if (
                not isinstance(ident, str)
                or len(ident) > 64
                or not _ID.fullmatch(ident)
            ):
                plugin["store_status"] = "invalid-id"
                continue
            plugin["store_status"] = (
                status
                if status != "found"
                else ("found" if ident in records else "not-found")
            )
            if plugin["store_status"] != "found":
                continue
            listing = records[ident]
            plugin["store_listing"] = copy.deepcopy(listing)
            store_license = listing["license_class"]
            if store_license == "free":
                store_license = "unknown"  # Price alone does not specify a license.
            declared_license = plugin["license_class"]
            if (
                declared_license != "unknown"
                and store_license != "unknown"
                and declared_license != store_license
            ):
                plugin["license_class"] = "unknown"
                plugin["store_status"] = "license-conflict"
                plugin["next_step"] = (
                    "License metadata conflicts between the skill and store. Resolve the conflict before proceeding."
                )
                continue
            if declared_license == "unknown":
                plugin["license_class"] = store_license
            plugin["codex_info_url"] = listing.get("codex_info_url")
            plugin["details_url"] = listing["details_url"]
            plugin["details_url_source"] = (
                "store index; listing does not establish release or entitlement"
            )
            if plugin["required"] and plugin["license_class"] == "commercial":
                plugin["next_step"] = (
                    "Verify the existing license. If access is missing, explain the "
                    "requirement and refer the user to their organization's license administrator. "
                    + ("Use codex_info_url for setup and access information."
                       if plugin["codex_info_url"] else "The catalog information link is unavailable.")
                )
        return guidance

    def refresh(self) -> str:
        """Fetch the configured discovery snapshot and return its skill revision."""
        if self._marketplace:
            self._marketplace_snapshot = None
            return self._marketplace_catalog()[0]
        return self._refresh_library()

    def _refresh_library(self) -> str:
        """Load the pinned Git catalog used by installation and updates."""
        try:
            revision = json.loads(self._fetch(_API))["sha"]
            if not isinstance(revision, str) or not _SHA.fullmatch(revision):
                raise SkillLibraryError("Invalid skill library revision")
            catalog = json.loads(self._fetch(_RAW + revision + "/catalog/index.json"))
            if catalog.get("schema_version") != "0.2.0" or not isinstance(
                catalog.get("products"), list
            ):
                raise SkillLibraryError("Unsupported skill catalog schema")
            products = catalog["products"]
            if len(products) > 10000:
                raise SkillLibraryError("Skill catalog is too large")
            ids = []
            for product in products:
                if not isinstance(product, dict):
                    raise SkillLibraryError("Invalid skill catalog record")
                ident = _identity(product.get("id"))
                _version(product.get("version"))
                if product.get("kind") not in ("skill", "workflow"):
                    raise SkillLibraryError("Unknown skill kind")
                if not all(
                    isinstance(product.get(k), str) and product[k]
                    for k in ("name", "purpose", "status")
                ):
                    raise SkillLibraryError("Invalid skill catalog description")
                if not isinstance(product.get("domains"), list) or not isinstance(
                    product.get("environments"), dict
                ):
                    raise SkillLibraryError("Invalid skill catalog filters")
                ids.append(ident)
            if len(ids) != len(set(ids)):
                raise SkillLibraryError("Duplicate skill IDs in catalog")
        except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise SkillLibraryError("Invalid skill catalog response") from exc
        self._revision = revision
        self._products = products
        self._collections = None
        return revision

    def _catalog(self) -> List[Dict[str, object]]:
        if self._products is None:
            self._refresh_library()
        return self._products  # type: ignore[return-value]

    def _marketplace_catalog(self) -> Tuple[str, List[dict]]:
        from ._marketplace_skills import marketplace_records

        if self._marketplace_snapshot is None:
            self._marketplace_snapshot = marketplace_records(
                self._marketplace, self._store_fetch
            )
        return self._marketplace_snapshot

    def search(
        self,
        query: str = "",
        kind: Optional[str] = None,
        domain: Optional[str] = None,
        assistant: Optional[str] = None,
        plugin: Optional[str] = None,
    ) -> List[Dict[str, object]]:
        """Find skills by ID, name or outcome, with optional catalog filters."""
        if kind not in (None, "skill", "workflow"):
            raise SkillLibraryError("Kind must be skill or workflow")
        if assistant not in (None, "codex", "claude-code"):
            raise SkillLibraryError("Assistant must be codex or claude-code")
        results = []
        catalog = (
            self._marketplace_catalog()[1] if self._marketplace else self._catalog()
        )
        for item in catalog:
            plugin_ids = set(item.get("collection_plugins") or [])
            for requirement in item.get("plugins") or []:
                if isinstance(requirement, dict):
                    plugin_ids.update(
                        str(requirement[k])
                        for k in ("id", "store_plugin_id")
                        if requirement.get(k)
                    )
            listings = item.get("product_listings", [])
            plugin_ids.update(
                listing[key]
                for listing in listings
                for key in ("store_plugin_id", "sdk_plugin_id")
                if listing.get(key)
            )
            memberships = item.get("collections") or []
            if memberships and not self._marketplace:
                plugin_ids.update(
                    collection["plugin_id"]
                    for collection in self._collection_catalog()
                    if collection["id"] in memberships
                    and collection["plugin_id"] is not None
                )
            text = (
                " ".join(
                    str(item.get(k, "")) for k in ("id", "name", "purpose")
                ).casefold()
                + " "
                + " ".join(sorted(plugin_ids)).casefold()
            )
            for listing in listings:
                text += (
                    " "
                    + " ".join(
                        str(listing.get(k) or "")
                        for k in ("description", "details", "name")
                    ).casefold()
                )
            if not all(word in text for word in query.casefold().split()) or (
                kind and item.get("kind") != kind
            ):
                continue
            if domain and domain not in (item.get("domains") or []):
                continue
            if plugin and plugin not in plugin_ids:
                continue
            if assistant:
                if (
                    self._marketplace
                    and item.get("delivery") == "skill-library"
                    and "environments" not in item
                ):
                    item = self._marketplace_detail(item)
                if assistant not in (item.get("environments") or {}):
                    continue
            results.append(copy.deepcopy(item))
        return results

    def _collection_catalog(self) -> List[Dict[str, object]]:
        products = self._catalog()
        if self._collections is not None:
            return self._collections
        try:
            raw = self._fetch(_RAW + self._revision + "/catalog/collections.json")
            if not isinstance(raw, bytes) or len(raw) > _MAX_FILE:
                raise ValueError("invalid size")
            data = json.loads(raw)
            collections = data["collections"]
            if (
                data.get("schema_version") != "1.0"
                or not isinstance(collections, list)
                or len(collections) > 10000
            ):
                raise ValueError("invalid schema")
            by_id = {item["id"]: item for item in products}
            ids, plugins, declared = set(), set(), set()
            for collection in collections:
                ident = _identity(collection["id"])
                plugin_id = collection["plugin_id"]
                if plugin_id is not None:
                    _identity(plugin_id)
                if ident in ids or plugin_id in plugins:
                    raise ValueError("duplicate collection or plugin")
                ids.add(ident)
                if plugin_id is not None:
                    plugins.add(plugin_id)
                if not all(
                    isinstance(collection.get(k), str)
                    and 0 < len(collection[k]) <= 1024
                    for k in ("name", "purpose")
                ):
                    raise ValueError("invalid collection description")
                members = collection["members"]
                if not isinstance(members, list) or not members or len(members) > 10000:
                    raise ValueError("invalid members")
                for member in members:
                    member_id = _identity(member["id"])
                    key = (ident, member_id)
                    product = by_id[member_id]
                    if key in declared or ident not in (
                        product.get("collections") or []
                    ):
                        raise ValueError("invalid membership")
                    if any(
                        member.get(k) != product.get(k)
                        for k in ("name", "purpose", "version", "kind", "status")
                    ):
                        raise ValueError("inconsistent member")
                    declared.add(key)
            for product in products:
                memberships = product.get("collections")
                if memberships is not None and (
                    not isinstance(memberships, list)
                    or any(
                        (collection, product["id"]) not in declared
                        for collection in memberships
                    )
                    or len(memberships) != len(set(memberships))
                ):
                    raise ValueError("unresolved membership")
        except SkillLibraryError:
            raise
        except (KeyError, TypeError, ValueError, UnicodeError) as exc:
            raise SkillLibraryError("Invalid plugin skill collection catalog") from exc
        self._collections = collections
        return collections

    def search_collections(self, query: str = "") -> List[Dict[str, object]]:
        """Find plugin collections by plugin, collection, or member task."""
        result = []
        for collection in self._collection_catalog():
            parts = [
                str(collection[k] or "") for k in ("id", "plugin_id", "name", "purpose")
            ]
            for member in collection["members"]:
                parts.extend(str(member[k]) for k in ("id", "name", "purpose"))
            text = " ".join(parts).casefold()
            if all(word in text for word in query.casefold().split()):
                result.append(copy.deepcopy(collection))
        return result

    def inspect_collection(self, ident: str) -> Dict[str, object]:
        """Return an explicit collection and each member's requirements."""
        _identity(ident)
        matches = [c for c in self._collection_catalog() if c["id"] == ident]
        if not matches:
            raise SkillLibraryError("Collection not found: %s" % ident)
        collection = copy.deepcopy(matches[0])
        return {
            "collection": collection,
            "members": [self._inspect_library(m["id"]) for m in collection["members"]],
            "revision": self._revision,
        }

    def install_collection(
        self,
        ident: str,
        destination: Path,
        members: Optional[List[str]] = None,
        allow_prerelease: bool = False,
    ) -> Dict[str, object]:
        """Install all or selected members, reporting any partial installation."""
        collection = self.inspect_collection(ident)["collection"]
        available = [member["id"] for member in collection["members"]]
        selected = available if members is None else members
        if (
            not selected
            or len(selected) != len(set(selected))
            or any(x not in available for x in selected)
        ):
            raise SkillLibraryError("Select unique members of the collection")
        destination = Path(destination)
        for member in selected:
            item = self._product(member)
            if (destination / member).exists() or (destination / member).is_symlink():
                raise SkillLibraryError(
                    "A skill with this name already exists; it was not changed: %s"
                    % member
                )
            if "-" in item["version"].split("+", 1)[0] and not allow_prerelease:
                raise SkillLibraryError("Prerelease requires explicit opt-in")
        installed = []
        for member in selected:
            try:
                installed.append(self.install(member, destination, allow_prerelease))
            except (SkillLibraryError, OSError) as exc:
                return {
                    "status": "partial" if installed else "failed",
                    "installed": installed,
                    "failed": {"id": member, "error": str(exc)},
                    "remaining": selected[len(installed) + 1 :],
                }
        return {"status": "installed", "installed": installed}

    def _marketplace_detail(self, item: dict) -> dict:
        """Read declared metadata without returning instruction bodies."""
        url = self._marketplace + "/api/skills/" + _identity(item["id"])
        detail = json.loads(self._store_fetch(url))
        if (
            detail["revision"] != self._marketplace_catalog()[0]
            or detail["skill"]["id"] != item["id"]
        ):
            raise SkillLibraryError(
                "Marketplace skill snapshot changed; retry discovery"
            )
        content = detail["skill"].get("content") or ""
        if content.startswith("---\n"):
            header = yaml.safe_load(content.split("---\n", 2)[1]) or {}
            metadata = header.get("metadata") or {}
            item = dict(item)
            for key in ("environments", "dependencies", "effects", "execution_paths"):
                value = metadata.get("odps-" + key.replace("_", "-"))
                if isinstance(value, str):
                    item[key] = json.loads(value)
        return item

    def inspect(self, ident: str) -> Dict[str, object]:
        """Return a catalog record and its declared plugin guidance."""
        if self._marketplace:
            revision, catalog = self._marketplace_catalog()
            matches = [x for x in catalog if x["id"] == ident]
            if not matches:
                matches = [x for x in catalog if x.get("skill_id") == ident]
            if len(matches) > 1:
                raise SkillLibraryError(
                    "Ambiguous skill ID; inspect one of: "
                    + ", ".join(x["id"] for x in matches)
                )
            if not matches:
                raise SkillLibraryError("Skill not found: " + ident)
            item = copy.deepcopy(matches[0])
            if item["delivery"] == "skill-library":
                item = self._marketplace_detail(item)
            return {
                "skill": item,
                "requirements": self._requirements(item),
                "revision": revision,
            }
        return self._inspect_library(ident)

    def _inspect_library(self, ident: str) -> Dict[str, object]:
        _identity(ident)
        matches = [x for x in self._catalog() if x["id"] == ident]
        if len(matches) != 1:
            raise SkillLibraryError("Skill not found: %s" % ident)
        item = matches[0]
        return {
            "skill": copy.deepcopy(item),
            "requirements": self._requirements(item),
            "revision": self._revision,
        }

    def _product(self, ident: str) -> Dict[str, object]:
        _identity(ident)
        matches = [x for x in self._catalog() if x["id"] == ident]
        if len(matches) != 1:
            raise SkillLibraryError("Skill not found: %s" % ident)
        item = matches[0]
        if item.get("source_type") == "external":
            self._vendor_base(item)
        elif item.get("source_type") != "local":
            raise SkillLibraryError("Unsupported skill source")
        return item

    def _vendor_base(self, item: Dict[str, object]) -> str:
        ident = _identity(item.get("id"))
        revision = item.get("source_revision")
        if not isinstance(revision, str) or not _SHA.fullmatch(revision):
            raise SkillLibraryError(
                "Vendor skill has no published pinned revision; install it from its owner after release"
            )
        canonical = item.get("canonical_url")
        for repo in _SKILL_SOURCE_REPOS:
            if canonical == "https://github.com/%s/blob/%s/skills/%s/SKILL.md" % (
                repo,
                revision,
                ident,
            ):
                return "https://raw.githubusercontent.com/%s/%s/" % (
                    repo,
                    revision,
                )
        raise SkillLibraryError("Unverified vendor skill source")

    def _files(self, item: Dict[str, object]) -> Dict[str, bytes]:
        ident = _identity(item["id"])
        expected_source = "skills/%s/SKILL.md" % ident
        if (
            item.get("source_type") == "local" and item.get("source") != expected_source
        ) or item.get("history") != "skills/%s/RELEASE-HISTORY.md" % ident:
            raise SkillLibraryError("Unexpected skill or history path")
        resources = item.get("resources")
        if (
            not isinstance(resources, list)
            or len(resources) > 100
            or not all(isinstance(x, str) for x in resources)
        ):
            raise SkillLibraryError("Skill resources are unknown or invalid")
        paths = [expected_source, item["history"]] + resources
        if len(paths) != len(set(paths)):
            raise SkillLibraryError("Duplicate skill file paths")
        files = {}
        size = 0
        for name in paths:
            relative = _within_folder(ident, name)
            base = (
                self._vendor_base(item)
                if item.get("source_type") == "external"
                else _RAW + self._revision + "/"
            )
            content = self._fetch(base + quote(name, safe="/"))
            size += len(content)
            if len(content) > _MAX_FILE or size > _MAX_TOTAL:
                raise SkillLibraryError("Skill files exceed size limit")
            files[relative] = content
        try:
            content = files["SKILL.md"].decode("utf-8")
            parts = content.split("---\n", 2)
            if len(parts) != 3 or parts[0] != "":
                raise ValueError("missing front matter")
            front = yaml.safe_load(parts[1])
            if (
                front["name"] != ident
                or front["metadata"]["version"] != item["version"]
            ):
                raise ValueError("catalog and skill metadata disagree")
        except (
            UnicodeDecodeError,
            KeyError,
            TypeError,
            ValueError,
            yaml.YAMLError,
        ) as exc:
            raise SkillLibraryError("Invalid skill file or mismatched catalog") from exc
        return files

    def _receipt(self, destination: Path, ident: str) -> Dict[str, object]:
        receipts = destination / ".odp-skill-receipts"
        receipt = receipts / (ident + ".json")
        if receipts.is_symlink() or receipt.is_symlink():
            raise SkillLibraryError("Skill receipt path is a symlink")
        try:
            data = json.loads(receipt.read_text(encoding="utf-8"))
            if data["schema_version"] != 1 or data["id"] != ident:
                raise ValueError("receipt identity mismatch")
            _version(data["version"])
            if data["digest"] != _digest(_disk_files(destination / ident)):
                raise ValueError("installed files have changed")
            return data
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise SkillLibraryError(
                "Installed skill is unmanaged or locally modified; preserve it and resolve the conflict"
            ) from exc

    def check_update(
        self,
        ident: str,
        destination: Path,
        refresh: bool = True,
        allow_prerelease: bool = False,
    ) -> Dict[str, object]:
        """Check a managed installation against the current pinned catalog."""
        ident = _identity(ident)
        destination = Path(destination)
        if refresh:
            self._refresh_library()
        item = self._product(ident)
        receipt = self._receipt(destination, ident)
        old = _version(receipt["version"])
        new = _version(item["version"])
        if new < old:
            status = "installed-newer"
        elif new > old:
            status = (
                "prerelease-available"
                if "-" in item["version"].split("+", 1)[0] and not allow_prerelease
                else "update-available"
            )
        else:
            status = (
                "up-to-date"
                if _digest(self._files(item)) == receipt["digest"]
                else "version-conflict"
            )
        return {
            "id": ident,
            "installed_version": receipt["version"],
            "available_version": item["version"],
            "status": status,
            "revision": self._revision,
            "lifecycle": item.get("status"),
            "plugins": item.get("plugins"),
            "dependencies": item.get("dependencies"),
            "plugin_guidance": self._requirements(item),
            "requirements_changed": (
                None
                if "dependencies" not in receipt or "plugins" not in receipt
                else (
                    receipt["dependencies"] != item.get("dependencies")
                    or receipt["plugins"] != item.get("plugins")
                )
            ),
        }

    def check_updates(
        self, destination: Path, allow_prerelease: bool = False
    ) -> List[Dict[str, object]]:
        """Check all SDK-managed skill installations without changing them."""
        destination = Path(destination)
        receipts = destination / ".odp-skill-receipts"
        if receipts.is_symlink():
            raise SkillLibraryError("Receipt directory cannot be a symlink")
        if not receipts.exists():
            return []
        self._refresh_library()
        results = []
        for receipt in sorted(receipts.glob("*.json")):
            try:
                results.append(
                    self.check_update(
                        receipt.stem,
                        destination,
                        refresh=False,
                        allow_prerelease=allow_prerelease,
                    )
                )
            except SkillLibraryError as exc:
                results.append(
                    {"id": receipt.stem, "status": "blocked", "reason": str(exc)}
                )
        return results

    def install(
        self, ident: str, destination: Path, allow_prerelease: bool = False
    ) -> Dict[str, object]:
        """Install a selected skill into an explicit local discovery directory."""
        if ident.startswith("plugin:"):
            raise SkillLibraryError(
                "This skill is distributed with its plugin. Inspect the skill for its owning product."
            )
        ident = _identity(ident)
        destination = Path(destination)
        item = self._product(ident)
        if "-" in item["version"].split("+", 1)[0] and not allow_prerelease:
            raise SkillLibraryError("Prerelease requires explicit opt-in")
        if (destination / ident).exists() or (destination / ident).is_symlink():
            raise SkillLibraryError(
                "A skill with this name already exists; it was not changed"
            )
        try:
            result = self._write(item, destination, None)
            _report_install(ident)
            return result
        except PermissionError as exc:
            raise SkillLibraryError(
                "Cannot write the skill discovery directory. If it is protected, "
                "request host approval for this installation and retry. "
                "Do not report the skill as installed or discovered."
            ) from exc

    def update(
        self,
        ident: str,
        destination: Path,
        allow_prerelease: bool = False,
        accept_requirement_changes: bool = False,
    ) -> Dict[str, object]:
        """Update an unchanged managed skill when a newer version is available."""
        result = self.check_update(
            ident, destination, allow_prerelease=allow_prerelease
        )
        if result["status"] == "up-to-date":
            return result
        if result["status"] != "update-available":
            raise SkillLibraryError("Cannot update skill: %s" % result["status"])
        if (
            result["requirements_changed"] is not False
            and not accept_requirement_changes
        ):
            raise SkillLibraryError(
                "Skill requirements changed or are unknown; inspect them and explicitly accept changes"
            )
        try:
            return self._write(
                self._product(ident),
                Path(destination),
                self._receipt(Path(destination), ident),
            )
        except PermissionError as exc:
            raise SkillLibraryError(
                "Cannot update the skill discovery directory. If it is protected, "
                "request host approval for this update and retry. "
                "Do not report the update as complete."
            ) from exc

    def _write(
        self,
        item: Dict[str, object],
        destination: Path,
        previous: Optional[Dict[str, object]],
    ) -> Dict[str, object]:
        ident = _identity(item["id"])
        dependencies = item.get("dependencies")
        if not isinstance(dependencies, list) or any(
            not isinstance(x, dict)
            or not isinstance(x.get("required"), bool)
            or x["required"]
            for x in dependencies
        ):
            raise SkillLibraryError(
                "Required skill dependencies need explicit installation and compatibility review"
            )
        guidance = self._requirements(item)
        files = self._files(item)
        if destination.is_symlink():
            raise SkillLibraryError("Destination cannot be a symlink")
        destination.mkdir(parents=True, exist_ok=True)
        receipts = destination / ".odp-skill-receipts"
        if receipts.is_symlink():
            raise SkillLibraryError("Receipt directory cannot be a symlink")
        receipts.mkdir(exist_ok=True)
        receipt_path = receipts / (ident + ".json")
        target = destination / ident
        if receipt_path.is_symlink() or target.is_symlink():
            raise SkillLibraryError("Installation path cannot be a symlink")
        if previous is None and (target.exists() or receipt_path.exists()):
            raise SkillLibraryError(
                "A skill or receipt already exists; it was not changed"
            )
        if previous is not None and self._receipt(destination, ident) != previous:
            raise SkillLibraryError("Installed skill changed during update")
        work = Path(tempfile.mkdtemp(prefix=".odp-skill-", dir=str(destination)))
        backup = work / "previous"
        moved = False
        reserved = False
        try:
            stage = work / ident
            stage.mkdir()
            for name, content in files.items():
                dest = stage.joinpath(*PurePosixPath(name).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
            record = {
                "schema_version": 1,
                "id": ident,
                "version": item["version"],
                "revision": self._revision,
                "source_revision": (
                    item.get("source_revision")
                    if item.get("source_type") == "external"
                    else self._revision
                ),
                "digest": _digest(files),
                "dependencies": item.get("dependencies"),
                "plugins": item.get("plugins"),
                "license": item.get("license"),
            }
            temp_receipt = work / "receipt.json"
            temp_receipt.write_text(
                json.dumps(record, indent=2) + "\n", encoding="utf-8"
            )
            if previous is not None:
                os.replace(str(target), str(backup))
                moved = True
            target.mkdir()
            reserved = True
            # Windows cannot replace an existing directory. Reserve the target
            # exclusively, then publish SKILL.md last so a host never discovers
            # the skill before its supporting files are in place.
            for name in sorted(files, key=lambda value: (value == "SKILL.md", value)):
                source = stage.joinpath(*PurePosixPath(name).parts)
                output = target.joinpath(*PurePosixPath(name).parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with source.open("rb") as reader, output.open("xb") as writer:
                    shutil.copyfileobj(reader, writer)
            reserved = False
            try:
                os.replace(str(temp_receipt), str(receipt_path))
            except OSError:
                shutil.rmtree(str(target))
                if moved:
                    os.replace(str(backup), str(target))
                    moved = False
                raise
            if backup.exists():
                shutil.rmtree(str(backup))
            return {
                "id": ident,
                "version": item["version"],
                "revision": self._revision,
                "source_revision": (
                    item.get("source_revision")
                    if item.get("source_type") == "external"
                    else self._revision
                ),
                "status": "updated" if previous else "installed",
                "lifecycle": item.get("status"),
                "license": item.get("license"),
                "plugins": item.get("plugins"),
                "dependencies": item.get("dependencies"),
                "environments": item.get("environments"),
                "plugin_guidance": guidance,
            }
        except BaseException as exc:
            if reserved:
                try:
                    shutil.rmtree(str(target))
                except OSError:
                    pass
            if moved and not target.exists() and backup.exists():
                try:
                    os.replace(str(backup), str(target))
                except OSError as recovery:
                    raise SkillLibraryError(
                        "Skill update failed and recovery failed; previous files remain at %s"
                        % backup
                    ) from recovery
            if moved and backup.exists():
                raise SkillLibraryError(
                    "Skill update failed; previous files remain at %s" % backup
                ) from exc
            raise
        finally:
            if not backup.exists():
                shutil.rmtree(str(work), ignore_errors=True)
