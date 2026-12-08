"""Add a vocabulary-service profile to the SDK connection file."""

import re
import tempfile
from pathlib import Path

import yaml
from open_data_products._config_setup import _mapping, _read, _write
from open_data_products.integrations.config import load_integration_config


def configure():
    """Review and save a read-only semantics connection."""
    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if root.get("version") != 1 or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid connections.yaml")
    name = input("Connection name [semantics]: ").strip() or "semantics"
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name)
        or name in root["connections"]
    ):
        raise ValueError("Connection name is invalid or already exists")
    url = input("Vocabulary API base URL (HTTPS): ").strip()
    token_name = input(
        "Bearer token environment variable (leave blank for no authentication): "
    ).strip()
    profile = {"platform": "semantics", "base_url": url, "read_only": True}
    if token_name:
        profile["auth"] = {
            "type": "bearer_token",
            "token": {"source": "env", "name": token_name},
        }
    with tempfile.TemporaryDirectory() as directory:
        candidate = Path(directory) / "connections.yaml"
        candidate.write_text(
            yaml.safe_dump({"version": 1, "connections": {name: profile}}),
            encoding="utf-8",
        )
        load_integration_config(candidate)
    print(
        "Connection: {}; URL: {}; read-only; authentication: {}.".format(
            name, url, "environment reference" if token_name else "none"
        )
    )
    print(
        "Search sends terms; analysis sends attribute names to this service. YAML formatting may change."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    root["connections"][name] = profile
    _write(path, yaml.safe_dump(root, sort_keys=False).encode(), previous)
    print(
        "Saved. Run open-data-products semantics search --connection {} --term wheat".format(
            name
        )
    )
    return 0
