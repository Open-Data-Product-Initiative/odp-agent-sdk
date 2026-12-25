"""Buyer acceptance must distinguish sandbox configuration from fulfilled orders."""

from pathlib import Path
import runpy

import pytest

kit = runpy.run_path(
    str(
        Path(__file__).resolve().parents[1]
        / "examples/vendor-plugin/testkit/purchase.py"
    )
)


def test_preflight_requires_sandbox_and_issuance():
    product = {"slug": "sample", "sandbox_checkout": True, "license_fulfillment": False}
    store = {
        "checkout_environment": "sandbox",
        "identity_available": True,
        "products": [product],
    }
    with pytest.raises(ValueError, match="license delivery"):
        kit["sandbox_offer"](store, "sample")
    product["license_fulfillment"] = True
    kit["sandbox_offer"](store, "sample")
    store["checkout_environment"] = "live"
    with pytest.raises(ValueError, match="sandbox"):
        kit["sandbox_offer"](store, "sample")


def test_a_previous_license_cannot_satisfy_a_new_checkout():
    order = {"transaction_id": "current", "plugin_slug": "sample", "total_minor": "500"}
    old = {"intent_id": "old", "plugin_slug": "sample", "access_status": "active"}

    def result(licenses):
        return kit["settled"]("sample", "current", {"old"}, [order], licenses)

    assert result([old]) is None
    assert result([old, dict(old, intent_id="new", plugin_slug="other")]) is None
    assert result([dict(old, intent_id="new", access_status="inactive")]) is None
    assert result([old, dict(old, intent_id="new")]) == order
    with pytest.raises(ValueError, match="Multiple"):
        result([dict(old, intent_id="a"), dict(old, intent_id="b")])
    order["total_minor"] = 0
    with pytest.raises(ValueError, match="priced"):
        result([dict(old, intent_id="new")])
