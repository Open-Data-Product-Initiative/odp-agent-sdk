---
name: odp-openspec-validate
description: Validate an SDK-generated OpenSpec handover with the separately installed OpenSpec CLI; commercial repository gates remain proposed.
---

# Openspec Validate

Inspect `open-data-products handover validate --help` and the separately installed `openspec` version. Run the SDK's supported validation against the chosen generated workspace, then report exact structural findings and the tested CLI version. A passing structural check does not verify the target repository's schema, business facts or implementation. Do not imply that a commercial PR gate is available.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
