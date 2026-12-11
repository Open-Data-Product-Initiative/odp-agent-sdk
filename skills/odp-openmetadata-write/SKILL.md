---
name: odp-openmetadata-write
description: Review OpenMetadata product creation, updates or deletion with the open SDK OpenMetadata integration; no commercial license is required.
---

# Openmetadata Write

Inspect `open-data-products openmetadata products --help` and the specific operation help. Present destination, domain, product, exact proposed changes, source and warnings; require a write-enabled profile and explicit user decision. Use the existing interactive review or supported agent review digest, and any additional permanent-delete confirmation. For a batch, present individual outcomes. Inspect OpenMetadata before retrying a failed or unknown write; do not assume rollback.

## Setup and diagnostics

Read the bundled [product setup skill](../odp-openmetadata/SKILL.md) for the selected environment, compatible SDK and extension versions, secure configuration, offline diagnosis, and applicable activation or purchase/pilot guidance. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed product's documented setup; do not invent a package or version.
