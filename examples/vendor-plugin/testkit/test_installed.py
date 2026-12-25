"""Shared check for a normally installed wheel using the public SDK contract."""

from importlib import metadata
import json
import os
from pathlib import Path
import platform
import sysconfig

from open_data_products import discover_plugins
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name


def test_installed_contract(record_testsuite_property):
    name = os.environ["VENDOR_TEST_DISTRIBUTION"]
    dist = metadata.distribution(name)
    declared = [
        p
        for p in discover_plugins()
        if canonicalize_name(p["distribution"]) == canonicalize_name(name)
    ]
    assert len(declared) == 1, "Register one packaged plugin and console command."
    plugin = declared[0]
    assert (
        plugin["status"] == "declared"
    ), "Check descriptor, entry point and ID collisions."
    sdk = metadata.distribution("open-data-products")
    assert sdk.version in SpecifierSet(plugin["sdk_requirement"])
    assert dist.metadata["Requires-Python"]
    assert platform.python_version() in SpecifierSet(dist.metadata["Requires-Python"])
    command = Path(sysconfig.get_path("scripts")) / plugin["root_command"]
    if os.name == "nt":
        command = command.with_suffix(command.suffix + ".exe")
    assert (
        command.is_file()
    ), "The selected environment must contain the plugin command."
    source = json.loads(sdk.read_text("direct_url.json") or "{}")
    for key, value in {
        "plugin_id": plugin["id"],
        "distribution": name,
        "version": dist.version,
        "sdk": sdk.version,
        "sdk_revision": source.get("vcs_info", {}).get("commit_id", ""),
        "python": platform.python_version(),
        "os": platform.system(),
        "architecture": platform.machine(),
        "license_kind": plugin["licensing"]["kind"],
        "capabilities": json.dumps(plugin["capabilities"], sort_keys=True),
        "wheel_sha256": os.environ["VENDOR_WHEEL_SHA256"],
    }.items():
        record_testsuite_property(key, value)
