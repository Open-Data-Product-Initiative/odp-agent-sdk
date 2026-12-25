"""Verify the installed open extension and its exact PyPI version."""

from importlib import metadata
import os

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def test_installed_pypi():
    dist = metadata.distribution(os.environ["VENDOR_TEST_DISTRIBUTION"])
    assert dist.version == os.environ["VENDOR_TEST_VERSION"]
    requirements = [Requirement(value) for value in dist.requires or []]
    extra = os.environ.get("VENDOR_TEST_EXTRA")
    if extra:
        assert extra in dist.metadata.get_all("Provides-Extra", [])
        for req in requirements:
            if req.marker and req.marker.evaluate({"extra": extra}):
                assert metadata.version(req.name) in req.specifier
    if extra and canonicalize_name(dist.metadata["Name"]) == "open-data-products":
        return
    assert any(
        canonicalize_name(req.name) == "open-data-products"
        and metadata.version("open-data-products") in req.specifier
        for req in requirements
    ), "Declare the SDK dependency and test against a compatible SDK."
