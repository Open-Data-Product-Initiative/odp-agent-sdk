"""Check what a customer gets from the published Open Semantics package."""

import json
import subprocess
import sys


def test_wheat_example(tmp_path):
    output = subprocess.check_output(
        [sys.executable, "-m", "open_data_products_semantics.example", "wheat"],
        cwd=tmp_path,
        text=True,
    )
    assert json.loads(output) == {
        "field": "/wheat",
        "candidate_uris": ["https://example.org/crops/wheat"],
    }
