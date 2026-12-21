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

The configured entry and logical payload byte quotas apply to active entries and any legacy records previously staged in this development store. Active entries can be evicted to make room; staged records are retained until explicitly purged. If staged records exhaust the quota, writes fail safely. Use `open-data-products storage list-legacy --workspace . --json` to inspect staged fingerprints. To remove one previously staged import, use `open-data-products storage purge-legacy FINGERPRINT --workspace . --confirm`. This permanently removes the staged database copy, not any old file. Database pages, indexes and journals consume additional disk space.
