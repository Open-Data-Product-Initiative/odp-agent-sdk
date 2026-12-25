"""Verify the installed open extension and its exact PyPI version."""

from importlib import metadata
import os

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def test_installed_pypi():
    dist = metadata.distribution(os.environ["VENDOR_TEST_DISTRIBUTION"])
    assert dist.version == os.environ["VENDOR_TEST_VERSION"]
    requirements = [Requirement(value) for value in dist.requires or []]
    assert any(
        canonicalize_name(req.name) == "open-data-products"
        and metadata.version("open-data-products") in req.specifier
        for req in requirements
    ), "Declare the SDK dependency and test against a compatible SDK."
