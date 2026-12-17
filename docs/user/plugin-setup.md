# Plugin configuration setup

For the decoupled architecture and development API, see the [SDK plugin boundary and public API](sdk-plugin-api-boundary.md). The setup hook below is distinct from the generic connection-provider registration.

An installed Python distribution can add a configuration option to the SDK's
interactive `open-data-products config setup` menu. The SDK discovers setup
options from distribution metadata in the same Python environment. It does not
scan directories for uninstalled wheel files or install packages.

Run `open-data-products config extensions list` (or add `--json`) to see
registered setup options. The output reports local metadata only; it does not
verify that a plugin loads, is compatible, is activated, or can connect to a
service. Re-run setup after installing or removing a plugin to refresh the
menu. Plugins without the entry point below do not appear in the setup menu.

## Register a setup option

In the plugin distribution's `pyproject.toml`, declare an entry point in this
group:

```toml
[project.entry-points."open_data_products.config_setup"]
example-plugin = "example_plugin.setup:configure"
```

The entry point name is the menu label and must contain only ASCII letters,
numbers, dots, underscores or hyphens, starting with a letter or number (up to
80 characters). Its value points to a callable in the installed plugin. The
callable takes no arguments and returns `None` or an integer exit status (`0`
for success, nonzero for failure):

```python
def configure():
    # Implement the plugin's interactive setup here.
    return 0
```

Setup and `extensions list` inspect metadata without importing plugin code.
When the user selects an installed plugin's menu option, the SDK imports and
runs that plugin's callable. For an existing platform integration, plugins should reuse the SDK connection profile and its authentication and read-only settings. They do not need a separate connection setup option or connection file. A plugin that requires genuinely new configuration can provide its own setup option. It should review changes before writing, handle credentials securely, and document any network access and license activation it requires. Install and
run plugins only from sources you trust. A failed setup entry point is reported
without printing the exception's message; see the plugin's documentation for
troubleshooting.

The SDK provides `read_configuration_file`, `parse_configuration_mapping`,
and `write_configuration_file` for plugins that share its reviewed configuration
workflow. Read the original bytes before presenting a change, parse and validate
the proposed configuration, then pass those original bytes to the write function
after the user confirms. The write checks whether the file has changed since the
read, rejects symbolic-link paths, and replaces the file using a temporary file.
This check is not a lock or an atomic compare-and-swap for concurrent writers.
These helpers do not prompt for approval, validate plugin-specific fields, or
resolve credentials. Plugins supporting older SDK versions must handle the
absence of this interface explicitly.

This hook adds **configuration** options only. It does not automatically
register CLI commands, platform adapters, MCP tools, or plugin functionality;
those integration contracts must be provided separately. The SDK's built-in
setup options continue to work without plugins.
