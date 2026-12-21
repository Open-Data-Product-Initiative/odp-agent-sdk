# SDK and plugin configuration

SDK connection profiles and shared storage settings live in the selected `connections.yaml`. Each plugin owns a separate versioned YAML file in its workspace namespace. The SDK workspace is selected separately from the connection file: it scopes records and plugin data; it is not an authentication boundary.

## Shared connections and storage

Keep endpoints and credential references in the existing connection file. Add `storage` at its top level; do not put storage settings under an individual connection:

```yaml
version: 1
default_connection: semantics
connections:
  semantics:
    platform: semantics
    base_url: https://vocabulary.example.org
    sparql_url: https://vocabulary.example.org/sparql
storage:
  journal_mode: delete
  workspace: my-stable-workspace
  max_cache_entries: 100000
  max_cache_bytes: 104857600
```

This is an example, not a replacement for existing profiles. The optional `path` is an absolute local SQLite file path; without it, the SDK uses its user-data location. `workspace` is an optional stable identifier; otherwise the SDK derives one from the workspace path. Entry and byte quotas cover disposable active cache records and previously staged records. SQLite pages, indexes and journals use additional disk space. The database is not encrypted.

Initialize explicitly using the same selected connection file:

```sh
open-data-products storage init --workspace . --config connections.yaml
open-data-products storage status --workspace . --config connections.yaml --json
```

The default WAL mode requires an approved SQLite runtime. Select `delete` as above for the tested rollback-journal mode. Windows storage remains unavailable until ACL validation is completed. Opening a workspace, reading configuration or listing plugins does not initialize a database.

## Plugin-owned YAML

The plugin ID selects an isolated path:

```text
<workspace>/.open-data-products/plugins/<plugin-id>/config.yaml
```

The reference plugin uses a versioned envelope with `version`, `plugin_id` and `settings`. Semantics uses the same envelope and validates its own settings. For Semantics:

```yaml
version: 1
plugin_id: semantics
settings:
  cache:
    ttl_seconds: 604800
    empty_ttl_seconds: 3600
  search:
    rest_workers: 1
```

Place this example in `.open-data-products/plugins/semantics/config.yaml` in the selected workspace. The file is optional: missing values use these defaults. `rest_workers` accepts 1–8; choose a higher value only if the vocabulary service can sustain it. CLI `--cache-ttl` and `--cache-empty-ttl` override the plugin file for that invocation. `--cache-workspace` selects the plugin namespace and `--config` selects the connection file. Semantics' CLI and independent MCP server use the same plugin settings and shared database.

The reference plugin uses a different namespace and owns different settings:

```yaml
version: 1
plugin_id: reference-plugin
settings:
  greeting: Hello
  connection: my-sdk-connection
```

`reference-plugin config init --workspace .` explicitly creates its default plugin file; `config show` reads it. Its CLI and MCP greeting example use the `greeting` setting. Its `connection` setting names a profile in the SDK connection file, rather than duplicating endpoints or credentials. Plugins should validate their own settings and never place secrets or license keys in their YAML.

Earlier development versions placed `storage` and `semantics` sections in `.open-data-products/workspace.yaml`. Move the storage section to the selected `connections.yaml`, translate Semantics TTL/worker settings to the plugin envelope above, and then remove those old sections. The SDK reports `MIGRATION_REQUIRED` while either old section remains, rather than silently opening a different database. Preserve any other workspace marker settings.
