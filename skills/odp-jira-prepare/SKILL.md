---
name: odp-jira-prepare
description: Legacy routing guidance for Jira issues and optional OpenSpec handovers.
---

# Jira Prepare

For a Jira issue, use the Jira issue workflow and attach requested existing product specifications or other files. Do not generate or upload an OpenSpec package by default. If the user explicitly requests a package for a coding assistant, use the OpenSpec preparation skill; Jira can deliver an existing package as a separate, explicitly requested action.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
