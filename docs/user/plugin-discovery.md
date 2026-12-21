# Installed plugin discovery

Status: development API. Discovery reports installed distribution metadata; it does not install plugins, execute them, verify SDK compatibility, check licenses, or establish platform access.

`config extensions` also attempts an anonymous, best-effort store report the first time it finds a valid, store-mapped plugin descriptor in a Python environment. It sends only the store plugin ID and a random event ID; local cache files prevent repeat counting. A detection does not prove compatibility, licensing, platform access or a pip installation event. Reporting failures do not prevent discovery; set `ODPS_DISABLE_INSTALL_METRICS=1` to disable it. The `discover_plugins()` API and MCP manifest remain offline and do not send reports.

Use `open-data-products config extensions list --json`, `open-data-products manifest --json`, or the Python API:

```python
from open_data_products import discover_plugins

for plugin in discover_plugins():
    print(plugin["id"], plugin["status"])
```

The extensions output uses `plugins`; the agent manifest uses `installed_plugins`. Each valid record includes the distribution name and version, plugin ID, declared SDK requirement, root and setup commands, licensing configuration and capability declarations. `declared` means only that the descriptor was read and validated. A malformed descriptor or duplicate plugin ID is reported as `invalid`; its capabilities are not advertised. Other plugins remain discoverable.

## Plugin distribution contract

Register exactly one entry point in `open_data_products.plugins.v1`. Its name is the plugin ID; its value identifies a Python package and the constant `PLUGIN_DESCRIPTOR`. Include `plugin.json` as package data and register a console script with the same name as the plugin ID:

```toml
[project.scripts]
example-plugin = "example_plugin.cli:main"

[project.entry-points."open_data_products.plugins.v1"]
example-plugin = "example_plugin:PLUGIN_DESCRIPTOR"

[tool.setuptools.package-data]
example_plugin = ["plugin.json"]
```

For example, `example_plugin/plugin.json` may contain:

```json
{
  "id": "example-plugin",
  "contract": "1.0",
  "sdk_requirement": ">=0.9.0",
  "root_command": "example-plugin",
  "setup_command": ["example-plugin", "setup"],
  "licensing": {"kind": "open"},
  "capabilities": [
    {
      "id": "example.read",
      "description": "Read example metadata.",
      "access": "open",
      "interfaces": ["python", "cli"]
    }
  ]
}
```

A commercial distribution declares `"licensing": {"kind": "commercial", "endpoint_env": "EXAMPLE_LICENSE_URL"}` and marks each paid capability with `"access": "commercial"`. The environment variable name is a configuration reference, not a credential or a verified service endpoint. Open capabilities can coexist with commercial capabilities. Interfaces are `python`, `cli`, `mcp`, and `skill`; they describe plugin-owned surfaces and do not automatically register SDK commands or MCP tools.

Discovery reads bounded JSON from the installed distribution without importing plugin code. Plugin IDs and capability IDs must be unique within their relevant scopes; duplicate installed plugin IDs invalidate each conflicting declaration. A plugin must not put credentials, license keys or customer data in its descriptor. Use package dependency metadata and actual tests for Python and SDK compatibility, and use the plugin's activation and operation guards for commercial entitlement.
