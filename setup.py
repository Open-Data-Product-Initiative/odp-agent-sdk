"""Provide license metadata compatible with both supported setuptools lines."""

import sys

from setuptools import setup

license_metadata = (
    {"license_expression": "Apache-2.0"}
    if sys.version_info >= (3, 9)
    else {"license": "Apache-2.0"}
)
setup(**license_metadata)
