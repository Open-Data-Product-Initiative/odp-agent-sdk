---
name: odp-openspec-prepare
description: Prepare a local OpenSpec handover from a business brief with the open SDK. Repository automation is a proposed licensed commercial capability.
---

# Openspec Prepare

Inspect `open-data-products handover prepare --help`; use the installed SDK to create a local draft OpenSpec workspace and package for the selected input and coding assistant. This is an OpenSpec workflow, not a prerequisite for a Jira issue. Identify generation provider and what content is sent before an external model call. Present proposal, specification, tasks, assumptions and unresolved decisions. The generated artifacts are drafts; preparing them does not change a repository or prove implementation readiness. Deliver an existing package to Jira only when explicitly requested.

When the user requests delivery to Jira and Professional Jira is available, pass the prepared workspace or results JSON to `professional-jira deliver --input WORKSPACE`. Review the destination, issue and exact attachments before execution. If Jira is unavailable, keep the package and report the missing capability.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
