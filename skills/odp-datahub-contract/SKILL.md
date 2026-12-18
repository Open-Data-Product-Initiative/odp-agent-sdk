---
name: odp-datahub-contract
description: Review ODCS ingestion into DataHub through the open SDK integration; no commercial license is required, but additional ingestion dependencies are needed.
---

# Datahub Contract

Inspect `open-data-products datahub products contract-import --help` and the installed integration documentation. Verify required ODCS ingestion dependencies and select the product URN and contract. Present the reviewed contract mapping and possible persistent datasets and assertions before execution using the matching digest. Readback is SDK-preserved source, not a native ODCS export. Do not promise automatic rollback; inspect DataHub before retrying an uncertain or partial ingestion.

## Setup and diagnostics

Read the bundled [product setup skill](../odp-datahub/SKILL.md) for the selected environment, compatible SDK and extension versions, secure configuration, offline diagnosis, and applicable activation or purchase/pilot guidance. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed product's documented setup; do not invent a package or version.
