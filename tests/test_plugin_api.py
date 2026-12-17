"""Public plugin workspace, connection, and generation services."""

import pytest
import yaml

from open_data_products.plugins import (
    PluginError,
    WorkspaceNotFoundError,
    ConfigurationError,
    ReadOnlyConnectionError,
    open_workspace,
)


def test_open_workspace_is_lazy_and_requires_existing_directory(tmp_path):
    workspace = open_workspace(tmp_path)
    assert not list(tmp_path.iterdir())
    assert (
        workspace.plugin_data("sample-plugin").path("review.json").name == "review.json"
    )
    assert not list(tmp_path.iterdir())
    with pytest.raises(WorkspaceNotFoundError):
        open_workspace(tmp_path / "missing")
    with pytest.raises(ConfigurationError):
        workspace.connections.select("missing")


@pytest.mark.parametrize("name", ["../other", "", ".", "a/b"])
def test_plugin_namespace_rejects_invalid_identifiers(tmp_path, name):
    with pytest.raises(PluginError):
        open_workspace(tmp_path).plugin_data(name)


def test_plugin_path_rejects_escape_and_symlink(tmp_path):
    data = open_workspace(tmp_path).plugin_data("sample")
    with pytest.raises(PluginError):
        data.path("..", "other")
    with pytest.raises(PluginError):
        data.path(str(tmp_path / "other"))
    namespace = tmp_path / ".open-data-products" / "plugins" / "sample"
    namespace.mkdir(parents=True)
    (namespace / "link").symlink_to(tmp_path)
    with pytest.raises(PluginError):
        data.path("link", "outside")


def test_shared_connection_default_is_immutable_readonly_and_lazy(
    tmp_path, monkeypatch
):
    profile = {
        "platform": "databricks",
        "service": "ontos",
        "base_url": "https://app.example.test",
        "workspace_url": "https://workspace.example.test",
        "auth": {"type": "oauth_browser"},
    }
    (tmp_path / "connections.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "ontos",
                "connections": {"ontos": profile},
            }
        )
    )
    from open_data_products.integrations.config import ConnectionProfile

    monkeypatch.setattr(
        ConnectionProfile, "token", lambda _: pytest.fail("resolved secret")
    )
    ws = open_workspace(tmp_path)
    connection = ws.connections.select(expected_platform="databricks")
    assert connection.name == "ontos" and connection.read_only
    assert connection.settings["workspace_url"] == "https://workspace.example.test"
    with pytest.raises(TypeError):
        connection.settings["workspace_url"] = "changed"
    with pytest.raises(ReadOnlyConnectionError):
        connection.require_write_access()
    assert "secret" not in repr(ws.connections.credentials(connection)).lower()


def test_llm_selection_is_lazy_and_override_is_transient(tmp_path, monkeypatch):
    (tmp_path / "generation.config.yaml").write_text(
        yaml.safe_dump(
            {
                "provider": "ollama",
                "providers": {"ollama": {"type": "ollama", "model": "configured"}},
            }
        )
    )
    import open_data_products.generation as generation

    monkeypatch.setattr(
        generation,
        "create_generation_client",
        lambda settings: lambda prompt, model: "generated:" + model,
    )
    ws = open_workspace(tmp_path)
    llm = ws.llm.select(model="temporary", require=("text_generation",))
    result = llm.generate(prompt="text", purpose="test", allow_external=False)
    assert result.text == "generated:temporary"
    assert ws.llm.select().model == "configured"
    with pytest.raises(PluginError):
        ws.llm.select(require=("not-supported",))


def test_plugin_path_rejects_symlink_in_workspace_parent(tmp_path):
    (tmp_path / ".open-data-products").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(PluginError):
        open_workspace(tmp_path).plugin_data("sample").path("review.json")


def test_explicit_config_and_profile_enforce_platform(tmp_path):
    from open_data_products.plugins import ConnectionTypeError

    config = tmp_path / "custom.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "connections": {
                    "db": {
                        "platform": "databricks",
                        "service": "ontos",
                        "base_url": "https://app.example.test",
                        "workspace_url": "https://workspace.example.test",
                        "read_only": False,
                        "auth": {"type": "oauth_browser"},
                    }
                },
            }
        )
    )
    workspace = open_workspace(tmp_path, connections_file="custom.yaml")
    with pytest.raises(ConnectionTypeError):
        workspace.connections.select("db", expected_platform="aws")
    connection = workspace.connections.select("db", expected_platform="databricks")
    connection.require_write_access()
    assert not connection.read_only
    assert config.read_text().find("read_only: false") >= 0


def test_external_llm_access_requires_explicit_permission(tmp_path, monkeypatch):
    from open_data_products.plugins import ProviderError

    config = {
        "provider": "openai-chat",
        "providers": {
            "openai-chat": {
                "type": "openai-chat",
                "model": "example",
                "baseUrl": "https://llm.example.test",
            }
        },
    }
    (tmp_path / "generation.config.yaml").write_text(yaml.safe_dump(config))
    import open_data_products.generation as generation

    calls = []
    monkeypatch.setattr(
        generation,
        "create_generation_client",
        lambda settings: lambda prompt, model: calls.append(prompt) or "answer",
    )
    llm = open_workspace(tmp_path).llm.select()
    with pytest.raises(ProviderError, match="allow_external"):
        llm.generate(prompt="sensitive", purpose="test")
    assert not calls
    assert (
        llm.generate(prompt="sensitive", purpose="test", allow_external=True).text
        == "answer"
    )


def test_generic_connection_provider_is_loaded_only_for_selected_platform(
    tmp_path, monkeypatch
):
    from open_data_products import plugins

    events = []

    class Provider:
        platform = "example-platform"

        def validate(self, settings):
            events.append("validated")
            return {"endpoint": settings["endpoint"]}

    class Entry:
        group = "open_data_products.connection_providers"
        name = "example-platform"

        def load(self):
            events.append("loaded")
            return Provider

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    profile = {
        "platform": "example-platform",
        "read_only": False,
        "settings": {"endpoint": "https://example.test"},
    }
    (tmp_path / "connections.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "example",
                "connections": {"example": profile},
            }
        )
    )
    assert plugins.list_connection_providers() == ("example-platform",)
    assert events == []
    connection = open_workspace(tmp_path).connections.select(
        expected_platform="example-platform"
    )
    assert connection.settings["endpoint"] == "https://example.test"
    assert not connection.read_only
    assert events == ["loaded", "validated"]


def test_generic_connection_provider_conflicts_are_explicit(monkeypatch):
    from open_data_products import plugins

    class Entry:
        group = "open_data_products.connection_providers"
        name = "duplicate"

        def load(self):
            pytest.fail("ambiguous provider must not be imported")

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry(), Entry()]},
    )
    with pytest.raises(ConfigurationError, match="multiple"):
        plugins.load_connection_provider("duplicate")


def test_generic_provider_credentials_resolve_lazily(tmp_path, monkeypatch):
    from open_data_products import plugins

    class Provider:
        platform = "example-platform"

        def validate(self, settings):
            return settings

    class Entry:
        name = "example-platform"

        def load(self):
            return Provider

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    monkeypatch.setenv("TEST_PLUGIN_TOKEN", "very-secret-test-value")
    profile = {
        "platform": "example-platform",
        "settings": {},
        "auth": {
            "type": "bearer_token",
            "token": {"source": "env", "name": "TEST_PLUGIN_TOKEN"},
        },
    }
    (tmp_path / "connections.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "example",
                "connections": {"example": profile},
            }
        )
    )
    workspace = open_workspace(tmp_path)
    connection = workspace.connections.select()
    handle = workspace.connections.credentials(connection)
    assert "very-secret" not in repr(handle)
    assert handle.token() == "very-secret-test-value"
    assert "very-secret" not in repr(connection)


def test_generic_provider_rejects_credential_literals_before_loading_validation(
    tmp_path, monkeypatch
):
    from open_data_products import plugins

    class Provider:
        platform = "example-platform"

        def validate(self, settings):
            pytest.fail("literal credentials must be rejected before validation")

    class Entry:
        name = "example-platform"

        def load(self):
            return Provider

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    (tmp_path / "connections.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "example",
                "connections": {
                    "example": {
                        "platform": "example-platform",
                        "settings": {"api_key": "literal"},
                    }
                },
            }
        )
    )
    with pytest.raises(ConfigurationError, match="credentials"):
        open_workspace(tmp_path).connections.select()


def test_generic_provider_rejects_credentials_in_endpoint(tmp_path, monkeypatch):
    from open_data_products import plugins

    class Provider:
        platform = "example-platform"

        def validate(self, settings):
            pytest.fail("credential-bearing URLs must not be passed to a provider")

    class Entry:
        name = "example-platform"

        def load(self):
            return Provider

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    profile = {
        "platform": "example-platform",
        "settings": {"endpoint": "https://user:password@example.test"},
    }
    (tmp_path / "connections.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "example",
                "connections": {"example": profile},
            }
        )
    )
    with pytest.raises(ConfigurationError, match="credentials"):
        open_workspace(tmp_path).connections.select()


def test_shared_setup_adds_generic_provider_connection(tmp_path, monkeypatch):
    from open_data_products import _config_setup, plugins

    class Provider:
        platform = "example-platform"

        def validate(self, settings):
            assert settings == {"endpoint": "https://example.test"}
            return settings

        def setup(self, current):
            assert current == {}
            return {"endpoint": "https://example.test"}

    class Entry:
        name = "example-platform"

        def load(self):
            return Provider

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    monkeypatch.chdir(tmp_path)
    answers = iter(["example", "read-only", "none"])
    monkeypatch.setattr(_config_setup, "_prompt", lambda *args: next(answers))
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert _config_setup._setup_plugin_connection("example-platform") == 0
    connection = open_workspace(tmp_path).connections.select("example")
    assert connection.platform == "example-platform"
    assert connection.read_only
    assert connection.settings["endpoint"] == "https://example.test"


def test_shared_setup_menu_discovers_provider_without_importing(monkeypatch):
    from open_data_products import _config_setup, plugins

    class Entry:
        name = "example-platform"

        def load(self):
            pytest.fail("metadata listing must not import provider code")

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda: {"open_data_products.connection_providers": [Entry()]},
    )
    monkeypatch.setattr(_config_setup.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(_config_setup.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(_config_setup, "_prompt", lambda *args: "9")
    seen = []
    monkeypatch.setattr(
        _config_setup, "_setup_plugin_connection", lambda name: seen.append(name) or 0
    )
    assert _config_setup.run_setup(connection_action="add") == 0
    assert seen == ["example-platform"]


def test_workspace_version_is_checked_without_writing(tmp_path):
    from open_data_products.plugins import WorkspaceFormatError

    metadata = tmp_path / ".open-data-products"
    metadata.mkdir()
    marker = metadata / "workspace.yaml"
    marker.write_text("version: 2\n")
    with pytest.raises(WorkspaceFormatError):
        open_workspace(tmp_path)
    assert marker.read_text() == "version: 2\n"
    marker.write_text("version: 1\n")
    assert open_workspace(tmp_path).root == tmp_path.resolve()


def test_public_plugin_runtime_helpers_sanitize_errors(tmp_path, monkeypatch):
    from open_data_products.plugins import (
        default_environment_file,
        guard_mcp_handler,
        load_environment_file,
        mcp_json_envelope,
        safe_terminal_text,
    )

    env_file = tmp_path / "plugin.env"
    env_file.write_text("SDK_PLUGIN_TEST_VALUE=from-file\n")
    monkeypatch.delenv("SDK_PLUGIN_TEST_VALUE", raising=False)
    assert default_environment_file(str(env_file)) == str(env_file)
    load_environment_file(env_file)
    import os

    assert os.environ["SDK_PLUGIN_TEST_VALUE"] == "from-file"
    assert "\\u001b" in safe_terminal_text("untrusted\x1btext")
    assert mcp_json_envelope({"ok": True})["content"][0]["type"] == "text"

    secret = "testing-secret-value"
    monkeypatch.setenv("SDK_PLUGIN_TEST_TOKEN", secret)

    def fail(args):
        raise ValueError("%s %s" % (args["input"], secret))

    result = guard_mcp_handler(fail)({"input": str(env_file)})
    text = result["content"][0]["text"]
    assert result["isError"] is True
    assert secret not in text
    assert str(env_file) not in text
