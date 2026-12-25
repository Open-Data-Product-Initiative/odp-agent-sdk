"""Observe a normal buyer rehearsal on a configured Paddle sandbox store."""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree


def sandbox_offer(store, slug):
    if store.get("checkout_environment") != "sandbox":
        raise ValueError("This origin does not report sandbox checkout.")
    if not store.get("identity_available"):
        raise ValueError("Buyer sign-in is unavailable on this store.")
    products = [item for item in store["products"] if item["slug"] == slug]
    if len(products) != 1 or not all(
        products[0].get(key) is True
        for key in ("sandbox_checkout", "license_fulfillment")
    ):
        raise ValueError(
            f"Sandbox checkout and license delivery must both be enabled for {slug}."
        )


def settled(slug, transaction, old_ids, orders, licenses):
    matching = [row for row in orders if row["transaction_id"] == transaction]
    if not matching:
        return None
    if len(matching) != 1 or matching[0]["plugin_slug"] != slug:
        raise ValueError("The new order does not match the selected product.")
    if int(matching[0]["total_minor"] or 0) <= 0:
        raise ValueError("Use a priced sandbox offer to exercise payment.")
    grants = [
        row
        for row in licenses
        if row["intent_id"] not in old_ids and row["plugin_slug"] == slug
    ]
    if len(grants) > 1:
        raise ValueError(
            "Multiple new product licenses appeared in this test organization."
        )
    if grants and grants[0]["access_status"] == "active":
        return matching[0]
    return None


def observe(args, report):
    from playwright.sync_api import sync_playwright

    origin = args.store.rstrip("/")
    url = urlsplit(origin)
    if (
        (
            url.scheme != "https"
            and not (
                url.scheme == "http"
                and url.hostname in ("localhost", "127.0.0.1", "::1")
            )
        )
        or not url.hostname
        or url.username
        or url.password
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("Use the store HTTPS origin or a loopback HTTP origin.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.slug):
        raise ValueError("Supply the catalog slug.")
    with sync_playwright() as playwright:
        api = playwright.request.new_context(base_url=origin)

        def get(path):
            response = api.get(path, max_redirects=0)
            if not response.ok:
                raise ValueError(f"Store returned HTTP {response.status} for {path}.")
            return response.json()

        sandbox_offer(get("/api/store"), args.slug)
        api.dispose()
        report["sandbox_offer"] = "ready"
        if args.preflight:
            return
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context(base_url=origin)
        api = context.request
        page = context.new_page()
        page.goto(origin + "/account/")
        input(
            "Sign in and select a dedicated buyer organization. Then press Enter here. "
        )
        org = get("/api/session").get("organization") or {}
        if org.get("role") not in ("owner", "admin"):
            raise ValueError("Select an organization where you can buy this product.")
        old_ids = {row["intent_id"] for row in get("/api/licenses")["licenses"]}
        old_orders = {row["transaction_id"] for row in get("/api/orders")["orders"]}
        page.goto(origin + "/plugins/" + args.slug + "/")
        print(
            "Use the ordinary buy button in this browser. Complete only a Test Mode checkout "
            "with a Paddle test card.",
            flush=True,
        )
        reply = page.wait_for_event(
            "response",
            predicate=lambda r: r.url == origin + "/api/checkout"
            and r.request.method == "POST",
            timeout=300_000,
        )
        if not reply.ok or reply.request.post_data_json.get("plugin") != args.slug:
            raise ValueError("Checkout did not start for the selected product.")
        checkout = reply.json()
        transaction = checkout.get("transaction_id", "")
        if (
            checkout.get("environment") != "sandbox"
            or not str(checkout.get("client_token", "")).startswith("test_")
            or not re.fullmatch(r"txn_[a-z0-9]{26}", transaction)
            or transaction in old_orders
        ):
            raise ValueError(
                "Expected a new sandbox transaction and test client token."
            )
        report["transaction_suffix"] = transaction[-8:]
        input("Finish the test-card checkout. Press Enter here after confirmation. ")
        deadline = time.monotonic() + args.timeout
        while True:
            session = get("/api/session")
            if (session.get("organization") or {}).get("id") != org["id"]:
                raise ValueError("Buyer organization changed during checkout.")
            order = settled(
                args.slug,
                transaction,
                old_ids,
                get("/api/orders")["orders"],
                get("/api/licenses")["licenses"],
            )
            if order:
                break
            if time.monotonic() >= deadline:
                raise ValueError(
                    "No matching order and new active license before timeout."
                )
            time.sleep(2)
        response = api.post(
            f"/api/orders/{transaction}/order.pdf",
            headers={"X-CSRF-Token": session["csrf"]},
            max_redirects=0,
        )
        if not response.ok or not response.body().startswith(b"%PDF-"):
            raise ValueError("Order confirmation PDF is unavailable.")
        report["buyer_checks"] = [
            "priced sandbox order",
            "new active product license",
            "organization order confirmation PDF",
        ]
        print(
            "Open the order and license in the account. Use its activation key in the "
            "installed plugin's normal secure prompt in a separate terminal."
        )
        input("Press Enter when activation is complete and the paid workflow can run. ")
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True)
    parser.add_argument("--slug", required=True)
    parser.add_argument(
        "--preflight", action="store_true", help="Read store status only."
    )
    parser.add_argument("--wheel", type=Path, help="Installed candidate wheel.")
    parser.add_argument(
        "--probe", type=Path, help="Vendor's real paid-operation pytest file."
    )
    parser.add_argument(
        "--timeout", type=int, default=180, help="Fulfillment wait in seconds."
    )
    parser.add_argument(
        "--out", type=Path, help="Write a redacted JSON record to a new file."
    )
    args = parser.parse_args()
    if not args.preflight and not (args.wheel and args.probe and args.out):
        parser.error("A full run requires --wheel, --probe and --out.")
    report = {
        "mode": "sandbox-preflight" if args.preflight else "sandbox-buyer",
        "product": args.slug,
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "status": "incomplete",
    }
    output = args.out.open("x", encoding="utf-8") if args.out else None
    try:
        if not args.preflight:
            from packaging.utils import parse_wheel_filename

            name, version, _, _ = parse_wheel_filename(args.wheel.name)
            dist = metadata.distribution(name)
            with args.wheel.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            provenance = json.loads(dist.read_text("direct_url.json") or "{}")
            installed = (
                provenance.get("archive_info", {}).get("hashes", {}).get("sha256")
            )
            if str(version) != dist.version or installed != digest:
                raise ValueError(
                    "Install this exact wheel by file path in the active environment."
                )
            if not args.probe.is_file():
                raise ValueError("Supply an end-to-end paid operation test file.")
            report.update(distribution=name, version=str(version), wheel_sha256=digest)
        observe(args, report)
        if not args.preflight:
            with tempfile.TemporaryDirectory() as temp:
                xml = Path(temp) / "paid.xml"
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-q",
                        "--import-mode=importlib",
                        f"--junitxml={xml}",
                        str(args.probe.resolve()),
                    ],
                    cwd=temp,
                    check=True,
                )
                cases = ElementTree.parse(xml).findall(".//testcase")
                if not cases or any(case.find("skipped") is not None for case in cases):
                    raise ValueError(
                        "Every selected paid-operation test must run and pass."
                    )
                report["paid_tests"] = [case.get("name") for case in cases]
        report["status"] = "ready" if args.preflight else "passed"
    finally:
        result = json.dumps(report, indent=2)
        if output:
            with output:
                output.write(result + "\n")
        print(result)


if __name__ == "__main__":
    main()
