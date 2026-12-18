---
name: odp-datahub
description: Discover, compare and review DataHub product changes with the Open Data Products SDK DataHub integration. This open workflow does not require a commercial plugin or license. Includes guided setup and local diagnostics.
---

# DataHub product workflows

This is the open integration setup skill. Use it when a capability skill needs installation, compatibility checks or configuration. See also [SDK setup](../odp-sdk-setup/SKILL.md).

Inspect `open-data-products datahub --help` and the installed DataHub guide. The open integration provides reads, comparison and reviewed product operations and ODCS ingestion; live compatibility depends on the deployment and is not established by local tests. Select the named connection and inspect operation help, including the review digest and deletion confirmation. ODCS ingestion can create datasets and assertions: review side effects before execution. Never blindly retry an uncertain write.

## Setup and offline diagnosis

Use the same Python environment as the SDK command. Inspect Python and installed package versions locally with `python -m pip show open-data-products` and `python -m pip check`; use `open-data-products --version` and command `--help` when present. Report missing distributions, interpreter mismatch and dependency conflicts. Compare versions with the product's actual published compatibility information; if unavailable, report compatibility as unknown. Installing this skill installs neither Python packages nor an MCP server. If the SDK or integration is missing, identify the selected environment and trusted package source, then run the documented install when authorized or provide the exact command. Explain that installation uses the network. Avoid assuming a development build is published.

Inspect the named connection's non-secret configuration, required settings, read-only mode and credential *references* without revealing values. A local check cannot establish platform access. Do not ask for credentials in chat or put them in commands, logs or repository files. Preview configuration changes and obtain approval before writing. Network connection tests are optional and require the user's permission.

If MCP is desired, check whether the actual installed version offers the required tool and guide explicit host configuration; show the server command and permissions for review. Do not assume the skill installed or configured MCP. Use a supported CLI or Python interface when MCP is unavailable. For optional online assistance or support, show the destination and redacted data first and obtain consent; never upload diagnostics automatically.

## Review and execution

Before changing an external system, show the target, exact proposed change, inputs, attachments, warnings, permissions and any destructive effects. Obtain the user's explicit execution decision and use the installed operation's review, freshness and confirmation guards. If the outcome is partial or uncertain, report it and inspect the destination before retrying. Do not bypass a read-only profile or represent configuration, installation or a license as platform authorization. For local writes, identify the output and overwrite behavior before approval.
