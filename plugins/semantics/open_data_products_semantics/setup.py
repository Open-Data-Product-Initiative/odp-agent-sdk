"""Add or edit vocabulary-service profiles in the SDK connection file."""

import re
import tempfile
from pathlib import Path

import yaml

try:
    from open_data_products.configuration import (
        parse_configuration_mapping as _mapping,
        read_configuration_file as _read,
        write_configuration_file as _write,
    )
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products.configuration":
        raise
    # SDK 0.9 installations predate the public configuration interface.
    from open_data_products._config_setup import _mapping, _read, _write
from open_data_products.integrations.config import load_integration_config


def configure(connection_name=None):
    """Review and save a read-only semantics connection and optional SPARQL endpoint."""
    path = Path("connections.yaml")
    previous = _read(path)
    root = _mapping(previous, "connection configuration") or {
        "version": 1,
        "connections": {},
    }
    if root.get("version") != 1 or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid connections.yaml")
    name = (
        connection_name or input("Connection name [semantics]: ").strip() or "semantics"
    )
    entries = root["connections"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError("Invalid connection name")
    if not connection_name and name in entries:
        raise ValueError("Connection name already exists")
    existing = entries.get(name, {})
    if connection_name and (
        not isinstance(existing, dict) or existing.get("platform") != "semantics"
    ):
        raise ValueError("Semantics connection not found")
    profile = (
        dict(existing) if existing else {"platform": "semantics", "read_only": True}
    )
    url = input(
        "Vocabulary API URL [{}]: ".format(profile.get("base_url", ""))
    ).strip() or profile.get("base_url", "")
    existing_auth = profile.get("auth")
    token_name = input(
        "API token environment variable [SEMANTICS_API_TOKEN] (blank keeps existing or uses default): "
    ).strip()
    profile["base_url"] = url
    if token_name or not existing_auth:
        profile["auth"] = {
            "type": "bearer_token",
            "required": False,
            "token": {"source": "env", "name": token_name or "SEMANTICS_API_TOKEN"},
        }
    sparql_url = input(
        "SPARQL endpoint URL (optional) [{}]: ".format(profile.get("sparql_url", ""))
    ).strip() or profile.get("sparql_url", "")
    if sparql_url:
        profile["sparql_url"] = sparql_url
        sparql_token = input(
            "SPARQL bearer token environment variable (blank keeps existing or none): "
        ).strip()
        if sparql_token:
            profile["sparql_auth"] = {
                "type": "bearer_token",
                "token": {"source": "env", "name": sparql_token},
            }
    profiles = {name: profile}
    with tempfile.TemporaryDirectory() as directory:
        candidate = Path(directory) / "connections.yaml"
        candidate.write_text(
            yaml.safe_dump({"version": 1, "connections": profiles}), encoding="utf-8"
        )
        load_integration_config(candidate)
    print(
        "Connection: {}; URL: {}; read-only; credentials are stored as references.".format(
            name, url
        )
    )
    if sparql_url:
        print("Exact lookup: {}.".format(sparql_url))
    print(
        "Search sends terms; analysis sends attribute names. YAML formatting may change."
    )
    if input("Save these settings? [y/N]: ").strip().lower() not in ("y", "yes"):
        print("No files changed.")
        return 0
    entries.update(profiles)
    root.setdefault("default_connection", name)
    _write(path, yaml.safe_dump(root, sort_keys=False).encode(), previous)
    print(
        "Saved. Run open-data-products semantics search --connection {} --term wheat".format(
            name
        )
    )
    return 0
