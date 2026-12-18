"""Connection credentials and configuration work without OS-specific commands."""

import json
import os
import sys
from types import SimpleNamespace

import pytest
from open_data_products import configuration
from open_data_products.integrations.config import ConnectionProfile, ConfigurationError


def test_environment_credentials_are_portable_and_lazy(monkeypatch):
    profile = ConnectionProfile(
        "profile", "datahub", "https://example.test", "TEST_PORTABLE_TOKEN"
    )
    monkeypatch.setenv("TEST_PORTABLE_TOKEN", "sandbox-secret")
    assert profile.token() == "sandbox-secret"
    monkeypatch.delenv("TEST_PORTABLE_TOKEN")
    with pytest.raises(ConfigurationError):
        profile.token()


def test_keyring_is_optional_and_returns_no_secret_in_errors(monkeypatch):
    profile = ConnectionProfile(
        "profile",
        "datahub",
        "https://example.test",
        "",
        token_source="keyring",
        keychain_service="svc",
        keychain_account="account",
    )
    monkeypatch.setitem(
        sys.modules,
        "keyring",
        SimpleNamespace(get_password=lambda service, account: "portable-secret"),
    )
    assert profile.token() == "portable-secret"

    def fail(*args):
        raise OSError("sensitive detail")

    monkeypatch.setitem(sys.modules, "keyring", SimpleNamespace(get_password=fail))
    with pytest.raises(ConfigurationError) as exc:
        profile.token()
    assert "sensitive detail" not in str(exc.value)


def test_atomic_configuration_write_without_unix_fchmod(monkeypatch, tmp_path):
    target = tmp_path / "native directory" / "settings.yaml"
    target.parent.mkdir()
    monkeypatch.delattr(configuration.os, "fchmod", raising=False)
    configuration.write_configuration_file(target, b"hello: world\n", b"")
    assert target.read_bytes() == b"hello: world\n"
    assert list(target.parent.iterdir()) == [target]


def test_native_workspace_path_handles_spaces_and_unicode(tmp_path):
    from open_data_products.plugins import open_workspace

    path = tmp_path / "Tést workspace"
    path.mkdir()
    workspace = open_workspace(path)
    data = workspace.plugin_data("example-plugin")
    assert (
        data.root
        == path.resolve() / ".open-data-products" / "plugins" / "example-plugin"
    )


def test_plugin_workspace_resolves_explicit_keyring_reference_lazily(
    tmp_path, monkeypatch
):
    from open_data_products.plugins import open_workspace

    (tmp_path / "connections.yaml").write_text(
        """version: 1
default_connection: portable
connections:
  portable:
    platform: datahub
    base_url: https://example.test
    auth:
      type: bearer_token
      token: {source: keyring, service: sample-service, account: sample-user}
""",
        encoding="utf-8",
    )
    calls = []

    def get_password(service, account):
        calls.append((service, account))
        return "private-value"

    monkeypatch.setitem(
        sys.modules, "keyring", SimpleNamespace(get_password=get_password)
    )
    workspace = open_workspace(tmp_path)
    connection = workspace.connections.select("portable")
    handle = workspace.connections.credentials(connection)
    assert not calls
    assert handle.token() == "private-value"
    assert calls == [("sample-service", "sample-user")]
    assert "private-value" not in repr(handle)
