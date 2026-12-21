"""Pytest configuration and fixtures for ODPS tests."""

import pytest
import json
import yaml
from pathlib import Path

from open_data_products.odps import OpenDataProduct
from open_data_products.odps.models import ProductDetails


@pytest.fixture(autouse=True)
def disable_activity_logging_by_default(monkeypatch):
    """Keep unrelated CLI tests from writing workspace activity logs."""
    monkeypatch.setenv("OPEN_DATA_PRODUCTS_ACTIVITY_LOG", "0")
    monkeypatch.setenv("ODPS_DISABLE_INSTALL_METRICS", "1")


@pytest.fixture
def sample_product_details():
    """Provide a basic ProductDetails instance for testing."""
    return ProductDetails(
        name="Test Product",
        product_id="test-001",
        visibility="public",
        status="draft",
        type="dataset",
    )


@pytest.fixture
def sample_odps_product(sample_product_details):
    """Provide a basic OpenDataProduct instance for testing."""
    return OpenDataProduct(sample_product_details)


@pytest.fixture
def demo_product_json_path():
    """Path to demo product JSON file."""
    return Path(__file__).parent.parent / "examples" / "demo_product.json"


@pytest.fixture
def demo_product_yaml_path():
    """Path to demo product YAML file."""
    return Path(__file__).parent.parent / "examples" / "demo_product.yaml"


@pytest.fixture
def demo_product_json_data(demo_product_json_path):
    """Load demo product JSON data."""
    with open(demo_product_json_path, "r") as f:
        return json.load(f)


@pytest.fixture
def demo_product_yaml_data(demo_product_yaml_path):
    """Load demo product YAML data."""
    with open(demo_product_yaml_path, "r") as f:
        return yaml.safe_load(f)


@pytest.fixture
def minimal_valid_odps_data():
    """Minimal valid ODPS document data."""
    return {
        "schema": "https://opendataproducts.org/v4.0/schema/odps.json",
        "version": "4.0",
        "product": {
            "name": "Test Dataset",
            "productID": "test-001",
            "visibility": "public",
            "status": "draft",
            "type": "dataset",
        },
    }


@pytest.fixture
def invalid_odps_data():
    """Invalid ODPS document data for testing validation."""
    return {
        "schema": "https://opendataproducts.org/v4.0/schema/odps.json",
        "version": "4.0",
        "product": {
            "name": "",  # Invalid: empty name
            "productID": "",  # Invalid: empty product ID
            "visibility": "invalid",  # Invalid: not in allowed values
            "status": "unknown",  # Invalid: not in allowed values
            "type": "invalid",  # Invalid: not in allowed values
        },
    }


@pytest.fixture
def isolated_cli_generation_configuration(tmp_path, monkeypatch):
    """Give legacy CLI tests a deterministic config instead of a developer's files."""
    from open_data_products import _config_setup

    config = tmp_path / "fixture-generation-settings.yaml"
    config.write_text("provider: ollama\n", encoding="utf-8")
    env = tmp_path / "fixture-empty.env"
    env.write_text("", encoding="utf-8")
    original = _config_setup.require_llm_configuration
    repo = Path(__file__).resolve().parents[1]

    def resolve(config_path=None, env_file=None, **kwargs):
        if config_path is None and Path.cwd().resolve() == repo:
            config_path = str(config)
            if env_file is None:
                env_file = str(env)
        return original(config_path, env_file, **kwargs)

    monkeypatch.setattr(_config_setup, "require_llm_configuration", resolve)


@pytest.fixture
def professional_semantics(monkeypatch):
    """Exercise optional commercial integration when its package is available."""
    plugin = pytest.importorskip("professional_semantics")
    plugin.clear_authorization()
    monkeypatch.setattr(plugin.licensing, "require_entitlement", lambda: None)
    yield plugin
    plugin.clear_authorization()
@pytest.fixture(autouse=True)
def semantics_storage_for_cli_tests(request, tmp_path, monkeypatch):
    """Give CLI integration tests explicit, isolated initialized storage."""
    if request.node.module.__name__.split(".")[-1] not in {
        "test_semantics_plugin",
        "test_semantics_batch_workflow",
        "test_semantics_assessment",
        "test_semantics_expansion",
    }:
        return
    from open_data_products_semantics import cli

    original = cli._vocabulary_cache
    initialized = [False]
    fixture_config = tmp_path / "fixture-storage-connections.yaml"

    def cache_for_test(args, mode="normal"):
        if not initialized[0]:
            import os

            if os.name != "posix":
                pytest.skip("Private SQLite storage is not verified on this platform")
            from open_data_products.plugins import open_workspace

            db = tmp_path / "private" / "cache.sqlite3"
            fixture_config.write_text(
                "version: 1\nstorage:\n  path: "
                + str(db)
                + "\n  journal_mode: delete\n"
            )
            open_workspace(
                tmp_path, connections_file=fixture_config
            ).storage.initialize()
            initialized[0] = True
        previous_workspace = getattr(args, "cache_workspace", None)
        previous_config = getattr(args, "config", None)
        args.cache_workspace, args.config = str(tmp_path), str(fixture_config)
        try:
            return original(args, mode)
        finally:
            args.cache_workspace, args.config = previous_workspace, previous_config

    monkeypatch.setattr(cli, "_vocabulary_cache", cache_for_test)
