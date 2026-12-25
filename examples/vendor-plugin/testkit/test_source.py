"""Verify the installed open extension and its pinned source provenance."""

from importlib import metadata
import json
import os

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def test_installed_source():
    dist = metadata.distribution(os.environ["VENDOR_TEST_DISTRIBUTION"])
    provenance = json.loads(dist.read_text("direct_url.json"))
    assert provenance["url"] == os.environ["VENDOR_SOURCE_URL"]
    assert provenance["vcs_info"]["commit_id"] == os.environ["VENDOR_SOURCE_COMMIT"]
    requirements = [Requirement(value) for value in dist.requires or []]
    assert any(
        canonicalize_name(req.name) == "open-data-products"
        and metadata.version("open-data-products") in req.specifier
        for req in requirements
    ), "Declare the SDK dependency and test against a compatible SDK."
