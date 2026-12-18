---
name: odp-databricks-compare
description: Compare an ODPS product definition with Databricks Ontos metadata using the open SDK Databricks integration; no commercial license is required.
---

# Databricks Compare

Validate the supplied product first and identify the Ontos product ID and named connection. Inspect `open-data-products databricks ontos products compare --help`, then run the supported comparison. Report differences, missing or unmapped fields, version assumptions and validation errors without claiming data contents or contract execution were inspected. Comparison does not modify Ontos.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
