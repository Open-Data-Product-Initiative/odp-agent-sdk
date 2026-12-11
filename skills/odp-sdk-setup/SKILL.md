---
name: odp-sdk-setup
description: Install, configure and diagnose the open Open Data Products SDK and its open integrations for coding-assistant workflows; no commercial license is required.
---

# Open Data Products SDK setup

Use this skill when an open SDK skill needs installation, a compatible Python
environment, configuration or diagnostics. Installing a skill does not install
the SDK, its optional integration packages or configure an MCP server.

## Install and check locally

Identify the Python environment the user intends to run. Inspect `python --version`,
`python -m pip show open-data-products`, `python -m pip check`, and
`open-data-products --version` if available; check the command and Python
interpreter resolve to the same environment. Report missing or incompatible
packages and unknown versions distinctly. Consult the actual distribution's
compatibility requirements; a source checkout is not a published release.

For a missing SDK, select a trusted package source and environment with the user,
then run `python -m pip install open-data-products` when authorized or provide the
command. Installing dependencies accesses the network unless using a local source.
For an open integration use the documented extra in that same environment:
`open-data-products[databricks]`, `[jira]`, `[openmetadata]`, or `[aws]`.
The open Semantics extension is a separate distribution; use its actual release
or source installation instructions rather than assuming publication. DataHub is
part of the SDK. Check the requested workflow's `--help` after installation.
A commercial plugin is not required for these open workflows.

## Configuration and diagnostics

Inspect named connection profiles and non-secret settings locally; use SDK
configuration help and the relevant integration guide. Verify required fields,
credential references and read-only mode without exposing tokens or asking for
secrets in chat. Local checks cannot establish credential validity, remote
permissions or service availability. Preview configuration changes for user
review. Explain a connection or provider check before accessing a network, and
run optional checks only with the user's permission. Do not automatically upload
diagnostics; show and obtain consent for any redacted information shared.

MCP configuration is optional and separate. Only configure a server at the
user's request, showing the actual command and permissions first; use supported
CLI or Python interfaces without MCP. For external writes, use the relevant
open integration's preview, review and explicit execution guards; do not assume
that installing the SDK grants platform permissions.
