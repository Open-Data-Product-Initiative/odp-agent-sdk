---
name: odp-datazone-compare
description: Compare a DataZone product with an ODPS definition or prepare a local draft with the open SDK AWS integration; commercial changes are not implemented.
---

# Datazone Compare

Choose the named AWS connection, product ID and explicit language. Inspect `open-data-products catalog draft --help` or `open-data-products catalog compare --help` before running. Distinguish native information from draft assumptions; comparison covers only supported fields and other fields remain unverified. Review any local output path and evidence file. Neither draft nor comparison publishes, changes AWS, or grants access.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
