# Local storage foundation (development)

This is a development foundation for a future shared memory service. It is **not** a completed plugin persistence contract, workflow recovery, reviewed memory, a backup system, or a production-ready cross-platform storage release. Semantics uses the configured SQLite cache by default. Do not place credentials, sensitive payloads, reviewed decisions or authoritative records in this cache.

Storage is initialized explicitly; importing the SDK, opening a workspace and checking a missing store do not create a database:

```sh
open-data-products storage status --workspace . --json
open-data-products storage init --workspace . --journal-mode delete --json
```

The default is WAL and refuses unverified SQLite runtimes. `delete` selects the separately tested SQLite rollback-journal mode; it does not claim WAL concurrency or performance. Use only a local filesystem. The current implementation verifies POSIX owner-only permissions and fails closed on platforms where those checks are unavailable, including Windows. Python's SQLite database is not encrypted by this feature.

The selected `connections.yaml` can contain these top-level shared storage settings:

```yaml
storage:
  path: /absolute/private/path/store.sqlite3
  journal_mode: delete
  workspace: stable-project-id
  max_cache_entries: 100000
  max_cache_bytes: 104857600
```

The SDK does not create a connection configuration file automatically. When no path is configured, the SDK derives a user-data location. All invocations that share a profile must select the same journal mode. Without an explicit `workspace` key, workspace keys derive from the absolute workspace path; moving the workspace changes its key. An explicit stable key allows a workspace to move. These keys separate storage records but do not authenticate users or sandbox in-process plugins.

The cache has a count limit and a **logical serialized payload byte** limit per workspace, not a hard disk-size limit. Database pages, indexes, journals and backups add storage overhead. Cache writes evict expired records and then oldest-created disposable records, with bounded cleanup. No durable review or workflow records are stored by this foundation. The caller must ensure cache entries are safe to retain; key hashing is not encryption and does not protect low-entropy secrets.

The experimental Python interface uses `open_workspace(path).storage` or `StoreManager(StorageProfile(...))`. `get_or_fetch` coordinates processes with expiring fenced leases, calls the provider outside a transaction and refuses stale publication after invalidation. Its provider has to enforce its own timeout: lease renewal and cancellation of a hung provider are not implemented. Cache expiry, permission isolation, outage recovery, the 16/32/64-process matrix, concurrent initialization, backup and cache migration require additional validation before production use.

## Semantics cache cutover

Semantics starts with a fresh SQLite cache; its own TTL and worker settings live in its plugin configuration, as described in [SDK and plugin configuration](plugin-configuration.md). Its old file cache is no longer read or written and existing files are left untouched. Stop old processes before using the new version. Search, analysis and the Semantics MCP server share the workspace's cache; `--cache-workspace` selects the workspace. Initialize storage before use as shown above.

## SQLite schema

Schema version 3 has six tables. Three implement the cache. `cache_entries` holds the values, `cache_leases` coordinates concurrent lookups, and `cache_usage` tracks entry counts and bytes for workspace quotas. The other three identify the store, register workspaces and record applied migrations.

The proposed SDK-wide plugin storage contract is described in the [storage design note](../planning/sdk-plugin-storage.md).

## Upgrading to schema version 3

Stop all processes using the selected database. The migration applies to every workspace sharing that file. Fresh stores start at version 3. For a version 1 store or a version 2 store with empty legacy import tables, run:

```sh
open-data-products storage migrate --workspace . --quiesced --json
```

If either v2 table contains rows, the command exits with status 1 and leaves the database at version 2. The `LEGACY_IMPORTS_PRESENT` error reports database-wide row counts in `legacy_imports.batches` (rows in `sys_imports`) and `legacy_imports.entries` (rows in `legacy_import_entries`). Even a batch with zero entries requires confirmation.

To retain the staged copies, keep the v2 database or back it up while clients are stopped. To permanently discard all import batch records and their staged JSON responses and complete the upgrade, run:

```sh
open-data-products storage migrate --workspace . --quiesced --discard-legacy-imports --json
```

A successful discard reports both counts under `discarded_legacy_imports`. The upgrade preserves active cache entries, workspace identities and original JSON files. Retrying a completed migration needs only `--quiesced`. Version 3 removes the v2 `storage list-legacy` and `storage purge-legacy` commands.
