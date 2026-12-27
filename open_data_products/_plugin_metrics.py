"""Report first locally confirmed plugin discovery without sending environment data."""

import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import sys
import uuid
from urllib.request import HTTPSHandler, Request, build_opener

import certifi

from .skill_library import _install_reporting_enabled, _NoRedirect, SkillLibraryError

_ORIGIN = "https://plugins.maysano.com"
_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DESCRIPTOR = re.compile(r"^[a-z0-9][a-z0-9.-]{0,79}$")


def _fetch_index():
    opener = build_opener(
        _NoRedirect(),
        HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
    )
    request = Request(
        _ORIGIN + "/api/plugin-index", headers={"User-Agent": "open-data-products-sdk"}
    )
    with opener.open(request, timeout=2) as response:
        data = response.read(2097153)
    if len(data) > 2097152:
        raise ValueError("Plugin index too large")
    return json.loads(data)


def _post(slug, event_id):
    request = Request(
        _ORIGIN + "/api/metrics/plugin/" + slug + "/install",
        data=json.dumps({"event_id": event_id}).encode(),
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
        return 200 <= response.status < 300


def report_detected_plugins(
    declarations, cache_root=None, prefix=None, fetch_index=None, post=None
):
    """Report each verified descriptor once per local Python environment, if possible."""
    if not _install_reporting_enabled():
        return
    candidates = {
        x.get("id")
        for x in declarations
        if x.get("status") == "declared"
        and isinstance(x.get("id"), str)
        and _DESCRIPTOR.fullmatch(x["id"])
    }
    if not candidates:
        return
    try:
        index = (fetch_index or _fetch_index)()
        records = (
            index.get("plugins")
            if isinstance(index, dict) and index.get("schema_version") == "1.0"
            else None
        )
        if not isinstance(records, list) or len(records) > 10000:
            return
        mappings = {}
        duplicates = set()
        for record in records:
            if not isinstance(record, dict):
                continue
            name, slug = record.get("sdk_plugin_id"), record.get("id")
            if (
                isinstance(name, str)
                and _DESCRIPTOR.fullmatch(name)
                and isinstance(slug, str)
                and len(slug) <= 64
                and _ID.fullmatch(slug)
            ):
                if name in mappings:
                    duplicates.add(name)
                mappings[name] = slug
        root = (
            Path(cache_root)
            if cache_root
            else Path.home() / ".cache" / "open-data-products" / "plugin-detections"
        )
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink():
            return
        for ident in sorted(candidates & mappings.keys() - duplicates):
            key = hashlib.sha256(
                ((prefix or sys.prefix) + "\0" + ident).encode()
            ).hexdigest()
            path = root / (key + ".json")
            try:
                fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "w") as stream:
                    json.dump({"event_id": uuid.uuid4().hex, "sent": False}, stream)
            if path.is_symlink():
                continue
            data = json.loads(path.read_text())
            if (
                not isinstance(data, dict)
                or data.get("sent") is True
                or not re.fullmatch(r"[0-9a-f]{32}", str(data.get("event_id", "")))
            ):
                continue
            if (post or _post)(mappings[ident], data["event_id"]):
                data["sent"] = True
                temp = root / (key + "." + uuid.uuid4().hex + ".tmp")
                try:
                    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w") as stream:
                        json.dump(data, stream)
                    os.replace(str(temp), str(path))
                finally:
                    if temp.exists():
                        temp.unlink()
    except (OSError, ValueError, TypeError, KeyError, SkillLibraryError):
        return
