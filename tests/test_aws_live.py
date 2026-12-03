"""Opt-in read-only AWS checks using explicitly designated test resources."""

import json
import os
import subprocess
import sys
from uuid import uuid4

import pytest

from open_data_products import AWSDiscovery, AWSDiscoveryError
from open_data_products.mcp.server import handle


@pytest.fixture
def live():
    if os.environ.get("ODPS_AWS_LIVE_READ") != "1":
        pytest.skip("Set ODPS_AWS_LIVE_READ=1 for designated AWS read tests")
    config = os.environ.get("ODPS_AWS_LIVE_CONFIG")
    product_id = os.environ.get("ODPS_AWS_LIVE_PRODUCT_ID")
    if not config or not product_id:
        pytest.fail(
            "Live AWS read requires ODPS_AWS_LIVE_CONFIG and ODPS_AWS_LIVE_PRODUCT_ID"
        )
    connection = os.environ.get("ODPS_AWS_LIVE_CONNECTION")
    service = AWSDiscovery.from_connection(config, connection)
    yield service, config, connection, product_id
    service.close()


def test_live_read_product_and_inventory(live):
    service, _, _, product_id = live
    result = service.get_product(product_id=product_id)
    assert result["product"].get("id") == product_id
    if not service.project:
        pytest.fail("Inventory verification requires a configured AWS project")
    inventory = service.search_products(scope="inventory", max_pages=100)
    assert any(item.get("id") == product_id for item in inventory["items"])


def test_live_product_revisions(live):
    service, _, _, product_id = live
    product = service.get_product(product_id=product_id)["product"]
    revisions = service.list_revisions(product_id=product_id, max_pages=100)
    assert any(
        item.get("revision") == product.get("revision") for item in revisions["items"]
    )
    selected = service.get_product(product_id=product_id, revision=product["revision"])
    assert selected["product"]["id"] == product_id
    assert selected["product"]["revision"] == product["revision"]


def test_live_published_listing_search(live):
    service, _, _, _ = live
    listing = service.search_products(scope="listings", max_pages=1)
    assert isinstance(listing["items"], list)


def test_live_designated_published_listing(live):
    listing_id = os.environ.get("ODPS_AWS_LIVE_LISTING_ID")
    if not listing_id:
        pytest.skip("No designated published test listing")
    service, _, _, _ = live
    listing = service.search_products(scope="listings", max_pages=100)
    assert any(item.get("listingId") == listing_id for item in listing["items"])


def test_live_published_listing_continuation(live):
    listing = os.environ.get("ODPS_AWS_LIVE_LISTING_ID")
    other = os.environ.get("ODPS_AWS_LIVE_SECOND_LISTING_ID")
    if not listing or not other or listing == other:
        pytest.skip("Two distinct designated published listings are required")
    service, config, connection, _ = live
    first = service.search_products(scope="listings", page_size=1, max_pages=1)
    assert not first["complete"] and first["next_cursor"]
    rest = service.search_products(
        scope="listings", page_size=1, cursor=first["next_cursor"], max_pages=100
    )
    assert rest["complete"]
    ids = {item["listingId"] for item in first["items"] + rest["items"]}
    assert {listing, other} <= ids

    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "list",
        "--config",
        config,
        "--scope",
        "listings",
        "--limit",
        "1",
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    cli_ids = set()
    cursor = None
    for page in range(100):
        args = command + (["--cursor", cursor] if cursor else [])
        run = subprocess.run(
            args,
            env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(run.stdout)
        cli_ids.update(item["listing_id"] for item in data["items"])
        cursor = data["next_cursor"]
        if page == 0:
            assert cursor and not data["complete"]
        if not cursor:
            assert data["complete"]
            break
    else:
        pytest.fail("Published listing CLI did not complete within 100 pages")
    assert {listing, other} <= cli_ids


def test_live_mcp_product(live):
    _, config, connection, product_id = live
    arguments = {"config": config, "product_id": product_id}
    if connection:
        arguments["connection"] = connection
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "aws_get_product",
                "arguments": arguments,
            },
        },
        read_only=True,
    )
    assert not result["result"].get("isError")
    payload = json.loads(result["result"]["content"][0]["text"])
    assert payload["product"]["id"] == product_id
    assert "formsOutput" not in payload["product"]


def test_live_populated_product_form(live):
    form_product = os.environ.get("ODPS_AWS_LIVE_FORM_PRODUCT_ID")
    expected = os.environ.get("ODPS_AWS_LIVE_FORM_CONTENT")
    if not form_product or not expected:
        pytest.skip("No designated product with expected populated metadata form")
    service, config, connection, _ = live
    expected_content = json.loads(expected)
    product = service.get_product(product_id=form_product)["product"]
    assert any(
        json.loads(form["content"]) == expected_content
        for form in product["formsOutput"]
    )
    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "get",
        "--config",
        config,
        "--id",
        form_product,
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    run = subprocess.run(
        command,
        env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
        capture_output=True,
        text=True,
        check=True,
    )
    assert any(
        json.loads(form["content"]) == expected_content
        for form in json.loads(run.stdout)["metadata_forms"]
    )
    args = {"config": config, "product_id": form_product}
    if connection:
        args["connection"] = connection
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "aws_get_product", "arguments": args},
        },
        read_only=True,
    )
    assert not result["result"].get("isError")
    text = result["result"]["content"][0]["text"]
    assert "formsOutput" not in json.loads(text)["product"]
    sentinel = os.environ.get("ODPS_AWS_LIVE_FORM_REDACTION_SENTINEL")
    if sentinel:
        assert sentinel in json.dumps(expected_content)
        assert sentinel not in text


def test_live_inventory_continuation(live):
    other = os.environ.get("ODPS_AWS_LIVE_SECOND_PRODUCT_ID")
    if not other:
        pytest.skip("No second designated product for live pagination")
    service, _, _, product_id = live
    first = service.search_products(scope="inventory", page_size=1, max_pages=1)
    assert not first["complete"] and first["next_cursor"]
    rest = service.search_products(
        scope="inventory", page_size=1, cursor=first["next_cursor"], max_pages=100
    )
    assert rest["complete"]
    ids = {item["id"] for item in first["items"] + rest["items"]}
    assert {product_id, other} <= ids


def test_live_mcp_inventory_search(live):
    _, config, connection, product_id = live
    arguments = {"config": config, "scope": "inventory"}
    if connection:
        arguments["connection"] = connection
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "aws_search_products",
                "arguments": arguments,
            },
        },
        read_only=True,
    )
    assert not result["result"].get("isError")
    payload = json.loads(result["result"]["content"][0]["text"])
    assert any(item.get("id") == product_id for item in payload["items"])
    assert all("description" not in item for item in payload["items"])


def test_live_modern_mcp_aws_reads(live):
    if os.environ.get("ODPS_AWS_LIVE_MODERN_MCP") != "1":
        pytest.skip("Set ODPS_AWS_LIVE_MODERN_MCP=1 for modern transport")
    import asyncio
    from importlib import metadata

    try:
        version = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        pytest.fail("Modern MCP live verification requires MCP SDK 2")
    if int(version.split(".")[0]) < 2:
        pytest.fail("Modern MCP live verification requires MCP SDK 2")
    from mcp import Client, StdioServerParameters

    _, config, connection, product_id = live
    product_id = os.environ.get("ODPS_AWS_LIVE_FORM_PRODUCT_ID", product_id)
    expected_form = os.environ.get("ODPS_AWS_LIVE_FORM_CONTENT")
    args = {"config": config}
    if connection:
        args["connection"] = connection

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "open_data_products.cli", "serve", "--modern", "--read-only"],
            env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
        )
        async with Client(params, mode="auto") as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools.tools}
            assert {"aws_get_product", "aws_search_products"} <= names
            assert "catalog_delete" not in names
            product = await client.call_tool(
                "aws_get_product", dict(args, product_id=product_id)
            )
            assert not product.is_error
            payload = json.loads(product.content[0].text)
            assert payload["product"]["id"] == product_id
            assert "formsOutput" not in payload["product"]
            sentinel = os.environ.get("ODPS_AWS_LIVE_FORM_REDACTION_SENTINEL")
            if expected_form and sentinel:
                assert sentinel in json.dumps(json.loads(expected_form))
                assert sentinel not in product.content[0].text
            inventory = await client.call_tool(
                "aws_search_products", dict(args, scope="inventory")
            )
            assert not inventory.is_error
            payload = json.loads(inventory.content[0].text)
            assert any(item.get("id") == product_id for item in payload["items"])
            assert (await client.call_tool("catalog_delete", {})).is_error

    asyncio.run(run())


def test_live_cli_inventory_and_product(live):
    _, config, connection, product_id = live
    common = ["--config", config, "--json"]
    if connection:
        common += ["--connection", connection]
    env = dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0")
    for args in (["list", "--scope", "inventory"], ["get", "--id", product_id]):
        run = subprocess.run(
            [sys.executable, "-m", "open_data_products.cli", "catalog"] + args + common,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        response = json.loads(run.stdout)
        if args[0] == "list":
            assert isinstance(response["items"], list)
        else:
            assert response["product"]["id"] == product_id


def test_live_cli_activity_logging(live, tmp_path):
    service, config, connection, product_id = live
    product = service.get_product(product_id=product_id)["product"]
    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "get",
        "--config",
        config,
        "--id",
        product_id,
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    log = tmp_path / "activity.log"
    env = dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG_PATH=str(log))
    env.pop("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", None)
    subprocess.run(command, env=env, capture_output=True, text=True, check=True)
    contents = log.read_text()
    assert product_id not in contents
    assert product["name"] not in contents
    log.unlink()
    env["OPEN_DATA_PRODUCTS_ACTIVITY_LOG"] = "0"
    subprocess.run(command, env=env, capture_output=True, text=True, check=True)
    assert not log.exists()


def test_live_missing_resource_errors(live):
    service, _, _, _ = live
    missing = "odps_missing_" + uuid4().hex[:12]
    for read in (
        lambda: service.get_product(product_id=missing),
        lambda: service.get_asset(asset_id=missing),
        lambda: service.get_glue_table(database=missing, table=missing),
    ):
        with pytest.raises(AWSDiscoveryError) as error:
            read()
        assert error.value.category == "not_found"
        assert missing not in str(error.value)


def test_live_asset(live):
    asset_id = os.environ.get("ODPS_AWS_LIVE_ASSET_ID")
    if not asset_id:
        pytest.skip("No designated test asset")
    service, config, connection, product_id = live
    assert service.get_asset(asset_id=asset_id)["asset"]["id"] == asset_id
    product = service.get_product(product_id=product_id)
    assert any(
        asset.get("identifier") == asset_id for asset in product["product"]["items"]
    )
    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "asset",
        "--config",
        config,
        "--id",
        asset_id,
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    run = subprocess.run(
        command,
        env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(run.stdout)["asset"]["id"] == asset_id


def test_live_populated_asset_form(live):
    asset_id = os.environ.get("ODPS_AWS_LIVE_FORM_ASSET_ID")
    expected = os.environ.get("ODPS_AWS_LIVE_ASSET_FORM_CONTENT")
    if not asset_id or not expected:
        pytest.skip("No designated asset with expected populated metadata form")
    service, config, connection, _ = live
    expected_content = json.loads(expected)
    asset = service.get_asset(asset_id=asset_id)["asset"]
    assert asset["id"] == asset_id
    assert any(
        json.loads(form["content"]) == expected_content for form in asset["formsOutput"]
    )
    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "asset",
        "--config",
        config,
        "--id",
        asset_id,
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    run = subprocess.run(
        command,
        env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
        capture_output=True,
        text=True,
        check=True,
    )
    assert any(
        json.loads(form["content"]) == expected_content
        for form in json.loads(run.stdout)["asset"]["formsOutput"]
    )


def test_live_glue_schema(live):
    database = os.environ.get("ODPS_AWS_LIVE_GLUE_DATABASE")
    table = os.environ.get("ODPS_AWS_LIVE_GLUE_TABLE")
    if not database or not table:
        pytest.skip("No designated test Glue table")
    service, config, connection, _ = live
    schema = service.get_glue_table(database=database, table=table)
    assert schema["database"] == database and schema["table"] == table
    assert isinstance(schema["columns"], list)
    expected = os.environ.get("ODPS_AWS_LIVE_GLUE_EXPECTED_SCHEMA")
    if expected:
        expected_schema = json.loads(expected)
        assert schema["columns"] == expected_schema["columns"]
        assert schema["partition_keys"] == expected_schema["partition_keys"]
    command = [
        sys.executable,
        "-m",
        "open_data_products.cli",
        "catalog",
        "schema",
        "--config",
        config,
        "--database",
        database,
        "--table",
        table,
        "--json",
    ]
    if connection:
        command += ["--connection", connection]
    run = subprocess.run(
        command,
        env=dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0"),
        capture_output=True,
        text=True,
        check=True,
    )
    cli_schema = json.loads(run.stdout)
    assert cli_schema["columns"] == schema["columns"]
    assert cli_schema["partition_keys"] == schema["partition_keys"]


def test_live_aws_odps_draft_and_comparison(live, tmp_path):
    service, config, connection, product_id = live
    draft = service.draft_product(product_id=product_id, language="en")
    assert draft["provenance"]["product_id"] == product_id
    assert draft["draft"]["product"]["details"]["en"].get("name")
    assert not draft["validation"]["valid"]
    assert any(item["source"] == "/name" for item in draft["mapping"])
    comparison = service.compare_product(
        draft["draft"], product_id=product_id, language="en"
    )
    assert comparison["fields"][0]["status"] == "match"
    assert not comparison["source_validation"]["valid"]
    source = tmp_path / "source.json"
    source.write_text(json.dumps(draft["draft"]), encoding="utf-8")
    common = ["--id", product_id, "--language", "en", "--config", config, "--json"]
    if connection:
        common += ["--connection", connection]
    env = dict(os.environ, OPEN_DATA_PRODUCTS_ACTIVITY_LOG="0")
    run = subprocess.run(
        [sys.executable, "-m", "open_data_products.cli", "catalog", "draft"] + common,
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert (
        json.loads(run.stdout)["draft"]["product"]["details"]["en"]["name"]
        == draft["draft"]["product"]["details"]["en"]["name"]
    )
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "open_data_products.cli",
            "catalog",
            "compare",
            "--source",
            str(source),
        ]
        + common,
        capture_output=True,
        text=True,
        env=env,
    )
    assert run.returncode == 1
    assert json.loads(run.stdout)["fields"][0]["status"] == "match"
    arguments = {
        "config": config,
        "input": str(source),
        "product_id": product_id,
        "language": "en",
    }
    if connection:
        arguments["connection"] = connection
    result = handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "catalog_compare", "arguments": arguments},
        },
        read_only=True,
    )["result"]
    # An incomplete draft is reported as invalid while retaining its comparison.
    assert result.get("isError")
    payload = json.loads(result["content"][0]["text"])
    assert payload["fields"][0]["status"] == "match"
    assert "source_value" not in payload["fields"][0]
    if os.environ.get("ODPS_AWS_LIVE_MODERN_MCP") == "1":
        import asyncio
        from mcp import Client, StdioServerParameters

        async def compare_over_stdio():
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-m",
                    "open_data_products.cli",
                    "serve",
                    "--modern",
                    "--read-only",
                ],
                env=env,
            )
            async with Client(params, mode="auto") as client:
                return await client.call_tool("catalog_compare", arguments)

        modern = asyncio.run(compare_over_stdio())
        assert modern.is_error
        report = json.loads(modern.content[0].text)
        assert report["fields"][0]["status"] == "match"
        assert "source_value" not in report["fields"][0]
