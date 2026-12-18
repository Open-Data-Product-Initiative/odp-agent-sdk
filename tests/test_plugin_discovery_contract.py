"""Installed plugin descriptor discovery is metadata-only and isolated."""

import json
from types import SimpleNamespace

from open_data_products import plugin_contract


class FakeDistribution:
    version = "1.2.3"
    metadata = {"Name": "example-plugin"}
    files = ["example_plugin/plugin.json"]

    def __init__(
        self, root, name="example-plugin", target="example_plugin:PLUGIN_DESCRIPTOR"
    ):
        self.root = root
        self.entry_points = [
            SimpleNamespace(
                group="open_data_products.plugins.v1", name=name, value=target
            ),
            SimpleNamespace(
                group="console_scripts", name=name, value="example_plugin:main"
            ),
        ]

    def locate_file(self, name):
        return self.root / name


def test_discovery_reads_descriptors_without_imports(tmp_path, monkeypatch):
    path = tmp_path / "example_plugin"
    path.mkdir()
    (path / "plugin.json").write_text(
        json.dumps(
            {
                "id": "example-plugin",
                "contract": "1.0",
                "root_command": "example-plugin",
                "setup_command": ["example-plugin", "setup"],
                "licensing": {"kind": "open"},
                "sdk_requirement": ">=0.9,<2",
                "capabilities": [
                    {
                        "id": "example.search",
                        "description": "Search examples",
                        "access": "open",
                        "interfaces": ["python", "cli"],
                    }
                ],
            }
        )
    )
    monkeypatch.setattr(
        plugin_contract.metadata, "distributions", lambda: [FakeDistribution(tmp_path)]
    )
    import sys

    before = sys.modules.get("example_plugin")
    found = plugin_contract.discover_plugins()
    assert found[0]["status"] == "declared"
    assert found[0]["capabilities"][0]["id"] == "example.search"
    assert found[0]["distribution"] == "example-plugin"
    assert sys.modules.get("example_plugin") is before


def test_malformed_or_duplicate_plugins_do_not_break_discovery(tmp_path, monkeypatch):
    path = tmp_path / "example_plugin"
    path.mkdir()
    (path / "plugin.json").write_text("{}")
    monkeypatch.setattr(
        plugin_contract.metadata,
        "distributions",
        lambda: [FakeDistribution(tmp_path), FakeDistribution(tmp_path)],
    )
    found = plugin_contract.discover_plugins()
    assert len(found) == 2
    assert all(item["status"] == "invalid" for item in found)
    assert all(not item.get("capabilities") for item in found)


def test_capabilities_are_never_granted_by_metadata(tmp_path, monkeypatch):
    path = tmp_path / "example_plugin"
    path.mkdir()
    (path / "plugin.json").write_text(
        json.dumps(
            {
                "id": "example-plugin",
                "contract": "1.0",
                "root_command": "example-plugin",
                "setup_command": ["example-plugin", "setup"],
                "licensing": {
                    "kind": "commercial",
                    "endpoint_env": "EXAMPLE_LICENSE_URL",
                },
                "sdk_requirement": ">=0.9",
                "capabilities": [
                    {
                        "id": "example.write",
                        "description": "Write an example",
                        "access": "commercial",
                        "interfaces": ["cli"],
                    }
                ],
            }
        )
    )
    monkeypatch.setattr(
        plugin_contract.metadata, "distributions", lambda: [FakeDistribution(tmp_path)]
    )
    item = plugin_contract.discover_plugins()[0]
    assert item["status"] == "declared"
    assert "authorized" not in item
    assert "license_status" not in item


def test_extension_report_and_agent_manifest_include_metadata(monkeypatch, capsys):
    from open_data_products import _optional_extensions
    from open_data_products.mcp import manifest

    declarations = [
        {
            "id": "example",
            "distribution": "example",
            "version": "1",
            "status": "declared",
            "sdk_requirement": ">=0.9",
            "capabilities": [],
        }
    ]
    monkeypatch.setattr(plugin_contract, "discover_plugins", lambda: declarations)
    _optional_extensions.print_extensions(as_json=True)
    assert json.loads(capsys.readouterr().out)["plugins"] == declarations
    assert manifest.generate_agent_manifest()["installed_plugins"] == declarations


def test_public_plugin_discovery_api_is_exported():
    from open_data_products import discover_plugins

    assert discover_plugins is plugin_contract.discover_plugins


def test_setup_command_and_licensing_follow_the_plugin_id(tmp_path, monkeypatch):
    path = tmp_path / "example_plugin"
    path.mkdir()
    descriptor = {
        "id": "example-plugin",
        "contract": "1.0",
        "sdk_requirement": ">=0.9",
        "root_command": "unrelated-command",
        "setup_command": ["unrelated-command", "setup"],
        "licensing": {"kind": "open"},
        "capabilities": [
            {
                "id": "example.write",
                "description": "Write",
                "access": "commercial",
                "interfaces": ["cli"],
            }
        ],
    }
    (path / "plugin.json").write_text(json.dumps(descriptor))
    monkeypatch.setattr(
        plugin_contract.metadata, "distributions", lambda: [FakeDistribution(tmp_path)]
    )
    assert plugin_contract.discover_plugins()[0]["status"] == "invalid"
    descriptor["root_command"] = "example-plugin"
    descriptor["setup_command"] = ["example-plugin", "setup"]
    (path / "plugin.json").write_text(json.dumps(descriptor))
    assert plugin_contract.discover_plugins()[0]["status"] == "invalid"
