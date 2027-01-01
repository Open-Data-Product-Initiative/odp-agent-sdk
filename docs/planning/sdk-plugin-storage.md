# SDK-wide plugin storage

**Status:** design proposal. The [storage guide](../user/storage.md#sqlite-schema) documents the implemented schema. Today a workspace storage session exposes a cache repository. Plugin-owned durable tables and the shared event history below are proposals.

## What the cache needs

A vocabulary lookup needs one stored value per workspace, namespace and key, with an expiry time. Two additional requirements explain the other active cache tables.

| Table | Reason to keep it | Simplification to evaluate |
| --- | --- | --- |
| `cache_entries` | Holds the JSON response, its size and its expiry. | Treat the other tables as implementation details for cache callers. |
| `cache_leases` | Two processes can miss the same key before a value exists. A time-limited claim lets one fetch while the other waits and lets a later caller recover if the first exits. | Keep leases for coordinated fetches. Plain reads need no lease. |
| `cache_usage` | Three SQLite triggers maintain per-workspace counts and bytes for quota checks. | Compare a direct count and byte sum inside the write transaction with the current counters at the configured limit and with concurrent writers. Remove the counters only if eviction stays correct and write latency is acceptable. |

Store identity, workspace registration and migration history are reusable SDK infrastructure.

## A contract shared by plugins

The original shared-memory plan gives the SDK responsibility for database connections, workspace scope, transactions, migrations and the event envelope. Plugins own the meaning and lifecycle of their records. Expose those responsibilities through the workspace context. A plugin that only reads external data can continue to operate without declaring storage.

| A plugin needs to… | Proposed contract | Example |
| --- | --- | --- |
| Fetch the same external value again cheaply | Existing disposable cache with expiry | Semantics vocabulary response |
| Resume its own work | Declare an owned, versioned schema and use a scoped repository | A connector's last successful sync cursor for a particular source instance |
| Share a record another plugin can interpret | Register a versioned record type, permitted readers, provenance and revision rules | A resource reference with a stable ID, source instance and external object ID |
| Report what happened | Append a typed event to the common `evt_events` table | A connector completed a sync and advanced its cursor |

Each plugin descriptor would optionally declare its schema owner, schema version, private tables and migrations. The SDK would derive the owner from the registered plugin, enforce same-workspace references, and apply each owner's migrations transactionally through the existing migration ledger. A plugin-private table could use the plan's `p_<registered_slug>__<table>` convention. A consumer needing another plugin's data would read a published record type through the SDK. This lets plugin authors evolve private schemas independently.

## What belongs in events

Use one append-oriented `evt_events` table across plugins. Its common fields should answer which workspace, which producer, what happened, when, with what outcome, and which operation or run it belongs to. Give each event a stable ID, a registered event type and payload version. Store safe references to affected records. Define retention independently of cache expiry. Keep high-volume cache hits out of the durable history by default.

For a connector, advancing the local cursor and recording completion should commit together. Retrying the same logical completion should produce one transition. If a process crashes after a remote write and before the local commit, recovery must reconcile the remote result before repeating the action. A local event alone cannot establish what the remote system did. The existing guided Jira handoff already checks previous delivery attempts and provides a concrete recovery case.

## First implementation decision

Prove the contract with the reference plugin before introducing a broad schema. Have it declare one private table, such as the original plan's `p_reference__mapping_notes`, migrate it from v1 to v2 with existing rows, and update one row and its event atomically. Verify that a retry preserves one transition, a failed event rolls back the update, two workspaces stay isolated, and removing the plugin preserves its durable rows. Exercise the same operations through the plugin's Python and CLI entry points.

Add shared resource, reviewed-memory or workflow tables when a named producer and consumer need them. The first cross-plugin test should demonstrate that a consumer can read a published type through the SDK while its producer changes a private table. Before treating plugin records as durable, verify backup and restore across plugin schema versions. A cache-only workload can recover by fetching again. A lost review decision or sync cursor has different recovery requirements.
