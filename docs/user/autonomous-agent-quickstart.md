# Autonomous agent quickstart

Use this workflow when an agent has permission to install Python packages and
read a local input file. It needs Python, pip, network access to PyPI, and a
writable isolated environment. Offline validation does not need an LLM,
credentials, platform configuration, or interactive setup.

## Install and discover

```sh
python3 -m venv .venv
.venv/bin/python -m pip install open-data-products
.venv/bin/open-data-products --version
.venv/bin/open-data-products manifest --json > manifest.json
.venv/bin/python -m json.tool manifest.json > /dev/null
```

On Windows, use `.venv\Scripts\python.exe` and
`.venv\Scripts\open-data-products.exe`. Create the environment in an
agent-controlled working directory; these commands write `.venv` and
`manifest.json`. For reproducibility, pin a tested release using
`open-data-products==<version>` and check the installed version. The manifest
comes from the installed distribution and describes that distribution, not the
latest repository checkout.
The development checkout also currently reports `0.9.0` but contains
unreleased changes; the version number alone does not identify those changes.
Use the installed package's help and manifest to check available features.

The [discovery document](../../agent-discovery.json) is a compact pre-install
entry point. The manifest contains detailed interfaces, capabilities, workflows,
resources, safety information, and MCP tool schemas.

## Validate a local document

Provide an existing readable ODPS document at `product.yaml` in the working
directory, then run:

```sh
.venv/bin/open-data-products validate product.yaml --json > validation.json
```

A successful result is JSON with `valid: true`, a `spec` such as `odps`, and a
`kind`. For example, a valid ODPS 4.1 input can return:

```json
{"valid": true, "spec": "odps", "kind": "OpenDataProduct", "errors": [], "warnings": [], "hints": [], "path": "product.yaml", "version": "4.1"}
```

Validation findings include errors, warnings, and hints. Check both the
exit code and JSON: invalid documents and execution errors can be nonzero.
A missing input produces `kind: "Error"`, `valid: false`, and an `error` message.
Do not treat successful schema validation as proof of business correctness.

To examine the document or references without changing it:

```sh
.venv/bin/open-data-products explain product.yaml --json
.venv/bin/open-data-products refs product.yaml --json
```

## MCP and authority

A host can launch `open-data-products serve` and discover tools via MCP
`tools/list`. The default server exposes write tools as well as read-only tools;
inspect tool annotations and the installed manifest before calling them. The
current development checkout also supports `serve --read-only`, but PyPI 0.9.0
does not. Check `open-data-products serve --help` in the installed release and
do not assume that an unsupported flag restricts access. Use host permissions
and process isolation to enforce the authorized scope.
The PyPI 0.9.0 manifest's MCP description calls the server safe even though
its tool list includes state-changing tools. Inspect each tool's classification
and do not treat that description as a read-only guarantee.

Tool flags such as `approved: true` and review digests are not proof of
authority. A host must enforce its own policy for writes and approvals.
Platform and LLM workflows need configured services, credentials, optional
packages, and appropriate authority; some authentication flows may require
human interaction. If a write fails or times out, inspect the destination and
result before retrying because an operation may have partially succeeded.

The local stdio MCP server is started by the host and accesses files on that
host. It does not itself provide a remotely hosted service or user identity.
