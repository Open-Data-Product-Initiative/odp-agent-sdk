"""Discover plugin capability declarations without importing plugin code."""

from importlib import metadata
from pathlib import Path
import json
import re

_GROUP = "open_data_products.plugins.v1"
_ID = re.compile(r"^[a-z0-9][a-z0-9.-]{0,79}$")
_MODULE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:PLUGIN_DESCRIPTOR$")
_INTERFACES = frozenset(("python", "cli", "mcp", "skill"))
_MAX_DESCRIPTOR_BYTES = 65536


def _descriptor(dist, entry):
    if not isinstance(entry.value, str) or not _MODULE.fullmatch(entry.value):
        raise ValueError("invalid target")
    module = entry.value.split(":", 1)[0]
    relative = module.replace(".", "/") + "/plugin.json"
    if relative not in {str(path).replace("\\", "/") for path in (dist.files or ())}:
        raise ValueError("descriptor absent from distribution")
    root = Path(dist.locate_file("")).resolve()
    path = Path(dist.locate_file(relative)).resolve()
    if root not in path.parents:
        raise ValueError("descriptor outside distribution")
    with path.open("rb") as file:
        content = file.read(_MAX_DESCRIPTOR_BYTES + 1)
    if len(content) > _MAX_DESCRIPTOR_BYTES:
        raise ValueError("descriptor too large")
    data = json.loads(content.decode("utf-8"))
    if not isinstance(data, dict) or set(data) != {
        "id",
        "contract",
        "sdk_requirement",
        "root_command",
        "setup_command",
        "licensing",
        "capabilities",
    }:
        raise ValueError("invalid descriptor fields")
    if data["id"] != entry.name or data["contract"] != "1.0":
        raise ValueError("invalid descriptor identity or contract")
    if data["root_command"] != entry.name or data["setup_command"] != [
        entry.name,
        "setup",
    ]:
        raise ValueError("invalid plugin commands")
    if (
        sum(
            item.group == "console_scripts" and item.name == entry.name
            for item in dist.entry_points
        )
        != 1
    ):
        raise ValueError("plugin root command is not registered")
    licensing = data["licensing"]
    if not isinstance(licensing, dict) or licensing.get("kind") not in (
        "open",
        "commercial",
    ):
        raise ValueError("invalid licensing")
    if licensing["kind"] == "open":
        if set(licensing) != {"kind"}:
            raise ValueError("invalid open licensing")
    elif (
        set(licensing) != {"kind", "endpoint_env"}
        or not isinstance(licensing["endpoint_env"], str)
        or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,100}", licensing["endpoint_env"])
    ):
        raise ValueError("invalid licensing endpoint configuration")
    requirement = data["sdk_requirement"]
    if not isinstance(requirement, str) or not re.fullmatch(
        r"[A-Za-z0-9.,<>!=~*+ _-]{1,120}", requirement
    ):
        raise ValueError("invalid SDK requirement")
    caps = data["capabilities"]
    if not isinstance(caps, list) or not 1 <= len(caps) <= 100:
        raise ValueError("invalid capabilities")
    seen = set()
    for cap in caps:
        if not isinstance(cap, dict) or set(cap) != {
            "id",
            "description",
            "access",
            "interfaces",
        }:
            raise ValueError("invalid capability")
        ident, description = cap["id"], cap["description"]
        if not isinstance(ident, str) or not _ID.fullmatch(ident) or ident in seen:
            raise ValueError("invalid capability identity")
        if (
            not isinstance(description, str)
            or not 1 <= len(description) <= 300
            or any(ord(c) < 32 or ord(c) == 127 for c in description)
        ):
            raise ValueError("invalid description")
        interfaces = cap["interfaces"]
        if (
            cap["access"] not in ("open", "commercial")
            or not isinstance(interfaces, list)
            or not interfaces
            or any(not isinstance(i, str) or i not in _INTERFACES for i in interfaces)
            or len(set(interfaces)) != len(interfaces)
        ):
            raise ValueError("invalid access or interfaces")
        if cap["access"] == "commercial" and licensing["kind"] != "commercial":
            raise ValueError("commercial capability missing license configuration")
        seen.add(ident)
    return data


def discover_plugins():
    """List declared installed capabilities; do not import plugins or check licenses."""
    found = []
    for dist in metadata.distributions():
        try:
            name, version = dist.metadata.get("Name", ""), dist.version
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", name)
                or not isinstance(version, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+!-]{0,79}", version)
            ):
                continue
            entries = tuple(dist.entry_points)
        except Exception:
            continue
        for entry in entries:
            if (
                entry.group != _GROUP
                or not isinstance(entry.name, str)
                or not _ID.fullmatch(entry.name)
            ):
                continue
            item = {
                "id": entry.name,
                "distribution": name,
                "version": version,
                "status": "invalid",
            }
            try:
                data = _descriptor(dist, entry)
                item.update(
                    status="declared",
                    sdk_requirement=data["sdk_requirement"],
                    root_command=data["root_command"],
                    setup_command=data["setup_command"],
                    licensing=data["licensing"],
                    capabilities=data["capabilities"],
                )
            except (OSError, ValueError, TypeError, UnicodeError, AttributeError):
                pass
            found.append(item)
    counts = {}
    for item in found:
        counts[item["id"]] = counts.get(item["id"], 0) + 1
    for item in found:
        if counts[item["id"]] > 1:
            item.pop("capabilities", None)
            item.pop("sdk_requirement", None)
            item["status"] = "invalid"
    return sorted(
        found, key=lambda item: (item["id"], item["distribution"], item["version"])
    )
