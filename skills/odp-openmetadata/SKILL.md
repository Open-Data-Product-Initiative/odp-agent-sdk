---
name: odp-openmetadata
description: Discover, compare and review OpenMetadata data product changes using the Open Data Products SDK and its OpenMetadata integration. This open workflow does not require a commercial plugin or license. Includes guided setup and local diagnostics.
---

# OpenMetadata product workflows

This is the open integration setup skill. Use it when a capability skill needs installation, compatibility checks or configuration. See also [SDK setup](../odp-sdk-setup/SKILL.md).

Use `open-data-products openmetadata --help` and the installed integration guide to discover the supported operations. The open integration supports product discovery, comparison and reviewed creation, updates and deletion. Select the named OpenMetadata connection and inspect the relevant subcommand help before acting. For agent writes, preserve the operation's reviewed digest and explicit deletion confirmation; follow the documented guided confirmation when using interactive commands. Do not treat a read connection test as proof of write permission.

## Setup and offline diagnosis

Use the same Python environment as the SDK command. Inspect Python and installed package versions locally with `python -m pip show open-data-products open-data-products-openmetadata` and `python -m pip check`; use `open-data-products --version` and command `--help` when present. Report missing distributions, interpreter mismatch and dependency conflicts. Compare versions with the product's actual published compatibility information; if unavailable, report compatibility as unknown. Installing this skill installs neither Python packages nor an MCP server. If the SDK or integration is missing, identify the selected environment and trusted package source, then run the documented install when authorized or provide the exact command. Explain that installation uses the network. Avoid assuming a development build is published.

For the open SDK integration, the documented installation route is `python -m pip install "open-data-products[openmetadata]"` in the selected environment, when compatible distributions are available. Installation accesses the configured package source.

Inspect the named connection's non-secret configuration, required settings, read-only mode and credential *references* without revealing values. A local check cannot establish platform access. Do not ask for credentials in chat or put them in commands, logs or repository files. Preview configuration changes and obtain approval before writing. Network connection tests are optional and require the user's permission.

If MCP is desired, check whether the actual installed version offers the required tool and guide explicit host configuration; show the server command and permissions for review. Do not assume the skill installed or configured MCP. Use a supported CLI or Python interface when MCP is unavailable. For optional online assistance or support, show the destination and redacted data first and obtain consent; never upload diagnostics automatically.

## Review and execution

Before changing an external system, show the target, exact proposed change, inputs, attachments, warnings, permissions and any destructive effects. Obtain the user's explicit execution decision and use the installed operation's review, freshness and confirmation guards. If the outcome is partial or uncertain, report it and inspect the destination before retrying. Do not bypass a read-only profile or represent configuration, installation or a license as platform authorization. For local writes, identify the output and overwrite behavior before approval.
