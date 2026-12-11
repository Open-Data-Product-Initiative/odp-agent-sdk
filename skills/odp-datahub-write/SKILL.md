---
name: odp-datahub-write
description: Review DataHub product creation, updates or deletion through the open SDK integration; no commercial license is required.
---

# Datahub Write

Inspect `open-data-products datahub products --help` and the exact operation. Show target URN or domain, proposed source and changes, warnings, side effects and deletion consequences. Require explicit user decision and the matching review digest; deletion has an additional permanent confirmation. DataHub writes are not atomic and aspect-version checks may reject stale changes. Report partial or uncertain results and inspect the destination before retrying.

## Setup and diagnostics

Read the bundled [product setup skill](../odp-datahub/SKILL.md) for the selected environment, compatible SDK and extension versions, secure configuration, offline diagnosis, and applicable activation or purchase/pilot guidance. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed product's documented setup; do not invent a package or version.
