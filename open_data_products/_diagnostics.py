"""Offline, read-only SDK diagnostics."""

from importlib import metadata
from pathlib import Path
import sys
import textwrap

from . import __version__
from .cli_core import color_status


def _check(identifier, status, summary, *, details=None, reason=None, command=None):
    return {
        "id": identifier,
        "category": identifier.split(".")[0],
        "status": status,
        "summary": summary,
        "details": details or {},
        "suggested_action": {"reason": reason, "command": command} if reason else None,
    }


def _requirements():
    """Inspect installed direct requirements without importing them."""
    try:
        from packaging.requirements import Requirement
        from packaging.specifiers import SpecifierSet
        from packaging.version import Version

        distribution = metadata.distribution("open-data-products")
        required_python = distribution.metadata.get("Requires-Python")
        requirements = distribution.requires
        if not required_python or requirements is None:
            raise ValueError("Missing distribution metadata")
        python_ok = Version(".".join(map(str, sys.version_info[:3]))) in SpecifierSet(
            required_python
        )
        missing = incompatible = 0
        for raw in requirements:
            requirement = Requirement(raw)
            if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
                continue
            try:
                version = metadata.version(requirement.name)
            except metadata.PackageNotFoundError:
                missing += 1
                continue
            if requirement.specifier and Version(version) not in requirement.specifier:
                incompatible += 1
        return python_ok, missing, incompatible
    except Exception:
        return None


def _configuration(path, validator):
    if not path.exists() and not path.is_symlink():
        return "skipped"
    try:
        validator(path)
        return "passed"
    except Exception:
        return "failed"


def _generation(path):
    from .generation import resolve_generation_settings

    resolve_generation_settings(config_path=str(path))


def _connections(path):
    import yaml

    from .integrations.config import _UniqueLoader, load_integration_config
    from .integrations.jira import load_jira_connection

    with path.open(encoding="utf-8") as source:
        root = yaml.load(source, Loader=_UniqueLoader)
    if not isinstance(root, dict) or not isinstance(root.get("connections"), dict):
        raise ValueError("Invalid configuration")
    entries = root["connections"]
    if not entries or root.get("version") != 1:
        raise ValueError("Invalid configuration")
    if any(not isinstance(value, dict) for value in entries.values()):
        raise ValueError("Invalid configuration")
    jira = [
        name for name, value in entries.items() if value.get("platform") == "jira_cloud"
    ]
    if len(jira) != len(entries):
        load_integration_config(path)
    else:
        if set(root) - {
            "version",
            "default_connection",
            "connections",
            "storage",
        }:
            raise ValueError("Invalid configuration")
        if (
            root.get("default_connection") is not None
            and root["default_connection"] not in entries
        ):
            raise ValueError("Invalid configuration")
    for name in jira:
        load_jira_connection(path, name)


def _optional_detail(item):
    """Return a safe extension status and applicable setup guidance."""
    detail = {"name": item["name"], "status": item["status"]}
    if (
        item["name"] == "contracts"
        and item["status"] == "not supported by this Python version"
    ):
        if sys.platform == "win32":
            command = (
                "py -3.12 -m venv .venv-contracts\n"
                '.venv-contracts\\Scripts\\python -m pip install "open-data-products[contracts]"'
            )
        else:
            command = (
                "python3.12 -m venv .venv-contracts\n"
                ".venv-contracts/bin/python -m pip install 'open-data-products[contracts]'"
            )
        detail["suggested_action"] = {
            "reason": "The contracts extra installs its validator only on Python below 3.13. Install Python 3.12 if needed and use a new separate environment. Run the SDK there, or add that environment’s executable directory to PATH for the current SDK.",
            "command": command,
        }
    return detail


def run_diagnostics():
    """Return sanitized local checks without contacting a service."""
    checks = [
        _check(
            "sdk.version",
            "passed",
            "SDK version detected.",
            details={"version": __version__},
        ),
    ]
    requirements = _requirements()
    version = ".".join(map(str, sys.version_info[:3]))
    if requirements is None:
        checks.append(
            _check(
                "runtime.python",
                "skipped",
                "Python compatibility could not be verified.",
                details={"version": version},
                reason="Installed package metadata or version checking is unavailable.",
            )
        )
        checks.append(
            _check(
                "dependencies.required",
                "skipped",
                "Required dependency versions could not be verified.",
                reason="Installed package metadata or version checking is unavailable.",
            )
        )
    else:
        python_ok, missing, incompatible = requirements
        checks.append(
            _check(
                "runtime.python",
                "passed" if python_ok else "failed",
                (
                    "Python version is supported."
                    if python_ok
                    else "Python version is outside the installed SDK requirements."
                ),
                details={"version": version},
                reason=(
                    None
                    if python_ok
                    else "Use a Python version supported by the installed SDK."
                ),
            )
        )
        checks.append(
            _check(
                "dependencies.required",
                "failed" if missing or incompatible else "passed",
                "Required distribution metadata was checked.",
                details={"missing": missing, "incompatible": incompatible},
                reason=(
                    "Reinstalling the SDK can restore its required dependencies."
                    if missing or incompatible
                    else None
                ),
                command=(
                    "python -m pip install --upgrade open-data-products"
                    if missing or incompatible
                    else None
                ),
            )
        )
    from ._optional_extensions import extension_status

    optional = extension_status()
    counts = {
        status: sum(item["status"] == status for item in optional)
        for status in (
            "detected",
            "not detected",
            "not supported by this Python version",
            "not verifiable",
        )
    }
    counts["extensions"] = [_optional_detail(item) for item in optional]
    checks.append(
        _check(
            "dependencies.optional",
            "passed",
            "Optional extensions were inspected; detection does not establish compatibility.",
            details=counts,
        )
    )
    for identifier, path, validator, label in (
        (
            "config.generation",
            Path("generation.config.yaml"),
            _generation,
            "Generation",
        ),
        ("config.integrations", Path("connections.yaml"), _connections, "Integration"),
    ):
        status = _configuration(path, validator)
        summary = {
            "passed": label + " configuration resolved locally.",
            "skipped": label + " configuration is not present.",
            "failed": label + " configuration could not be resolved.",
        }[status]
        checks.append(
            _check(
                identifier,
                status,
                summary,
                reason=(
                    "Reviewing configuration can correct invalid settings."
                    if status == "failed"
                    else None
                ),
                command=(
                    "open-data-products config setup" if status == "failed" else None
                ),
            )
        )
    checks.append(
        _check(
            "network.connectivity",
            "skipped",
            "Service connectivity was not tested.",
            reason="Diagnostics runs offline; configured services remain unverified.",
        )
    )
    return {
        "schema_version": 1,
        "checks": checks,
        "summary": {
            status: sum(c["status"] == status for c in checks)
            for status in ("passed", "warning", "failed", "skipped")
        },
    }


def print_diagnostics(result):
    """Print a readable offline diagnostics report."""
    labels = {"passed": "PASS", "warning": "WARN", "failed": "FAIL", "skipped": "SKIP"}

    def explain(text, indent="      "):
        print(
            textwrap.fill(
                text, width=88, initial_indent=indent, subsequent_indent=indent
            )
        )

    print("SDK diagnostics  |  offline")
    print("=" * 28)
    for check in result["checks"]:
        print(
            "\n{} {}".format(
                color_status("[{}]".format(labels[check["status"]]), check["status"]),
                check["summary"],
            )
        )
        if check["id"] == "dependencies.optional":
            for extension in check["details"]["extensions"]:
                extension_status = (
                    "passed" if extension["status"] == "detected" else "warning"
                )
                print(
                    "      {:<15} {}".format(
                        extension["name"],
                        color_status(extension["status"], extension_status),
                    )
                )
                guidance = extension.get("suggested_action")
                if guidance:
                    explain("Why: " + guidance["reason"], "        ")
                    print("        Run:")
                    for command in guidance["command"].splitlines():
                        print("          " + command)
        elif check["details"]:
            for key, value in check["details"].items():
                print("      {}: {}".format(key, value))
        action = check["suggested_action"]
        if action:
            explain("Why: " + action["reason"])
            if action["command"]:
                print("      Run: " + action["command"])
    summary = result["summary"]
    print(
        "\nChecks: {passed} passed, {warning} warnings, {failed} failed, {skipped} skipped".format(
            **summary
        )
    )
