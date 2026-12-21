"""Plugin-owned vocabulary profiles and legacy migration."""

import copy

import pytest
import yaml

from open_data_products.integrations.config import ConfigurationError
from open_data_products.plugins import open_workspace
from open_data_products_semantics.connections import (
    migrate_legacy_profile,
    plugin_settings,
    select_profile,
    validate_profile,
)


def write_plugin(root, profiles, default="primary", extra=None):
    path = root / ".open-data-products" / "plugins" / "semantics" / "config.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = dict(extra or {})
    settings["connections"] = {"default_connection": default, "profiles": profiles}
    path.write_text(
        yaml.safe_dump({"version": 1, "plugin_id": "semantics", "settings": settings})
    )
    return path


def legacy(path):
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "default_connection": "vocab",
                "connections": {
                    "vocab": {
                        "platform": "semantics",
                        "base_url": "https://rest.example.test/",
                        "sparql_url": "https://sparql.example.test/query",
                        "auth": {
                            "type": "bearer_token",
                            "required": False,
                            "token": {"source": "env", "name": "REST_TOKEN"},
                        },
                        "sparql_auth": {
                            "type": "bearer_token",
                            "token": {"source": "env", "name": "SPARQL_TOKEN"},
                        },
                        "http": {"timeout_seconds": 90, "retry_delay_seconds": 2},
                        "search_time_limit_seconds": 120,
                    }
                },
                "storage": {"journal_mode": "delete"},
            },
            sort_keys=False,
        )
    )


def test_migrate_preserves_source_and_settings_and_credentials_are_lazy(
    tmp_path, monkeypatch
):
    source = tmp_path / "connections.yaml"
    legacy(source)
    before = source.read_bytes()
    write_plugin(
        tmp_path,
        {"temporary": {"base_url": "https://example.test"}},
        default="temporary",
    )
    path = tmp_path / ".open-data-products/plugins/semantics/config.yaml"
    root = yaml.safe_load(path.read_text())
    root["settings"].pop("connections")
    root["settings"]["cache"] = {"ttl_seconds": 10, "empty_ttl_seconds": 1}
    path.write_text(yaml.safe_dump(root))
    monkeypatch.delenv("REST_TOKEN", raising=False)
    monkeypatch.delenv("SPARQL_TOKEN", raising=False)
    workspace = open_workspace(tmp_path)
    assert migrate_legacy_profile(workspace, source) == "vocab"
    assert source.read_bytes() == before
    profile = select_profile(workspace, source)
    assert (profile.base_url, profile.sparql_url) == (
        "https://rest.example.test",
        "https://sparql.example.test/query",
    )
    assert profile.token_env == "REST_TOKEN" and profile.token_required is False
    assert profile.sparql_token_env == "SPARQL_TOKEN"
    assert (
        profile.timeout_seconds,
        profile.retry_delay_seconds,
        profile.search_time_limit_seconds,
    ) == (90, 2, 120)
    assert plugin_settings(workspace)["cache"]["ttl_seconds"] == 10
    snapshot = path.read_bytes()
    with pytest.raises(ValueError, match="already exist"):
        migrate_legacy_profile(workspace, source)
    assert path.read_bytes() == snapshot


def test_plugin_owned_profiles_take_precedence_and_unknown_name_fails(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    write_plugin(
        tmp_path,
        {
            "primary": {
                "base_url": "https://local.example.test",
                "sparql_url": "https://local.example.test/sparql",
            },
            "other": {"base_url": "https://other.example.test"},
        },
    )
    workspace = open_workspace(tmp_path)
    assert select_profile(workspace, source).base_url == "https://local.example.test"
    assert (
        select_profile(workspace, source, "other").base_url
        == "https://other.example.test"
    )
    with pytest.raises(ConfigurationError, match="missing"):
        select_profile(workspace, source, "vocab")


def test_legacy_fallback_does_not_modify_shared_config(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    before = source.read_bytes()
    assert select_profile(
        open_workspace(tmp_path), source, "vocab"
    ).sparql_url.endswith("/query")
    assert source.read_bytes() == before
    assert not (tmp_path / ".open-data-products/plugins/semantics/config.yaml").exists()


@pytest.mark.parametrize(
    "changes",
    [
        {"base_url": "http://example.test"},
        {"base_url": "https://user:pass@example.test"},
        {"sparql_url": "https://example.test/query?token=secret"},
        {
            "auth": {
                "type": "bearer_token",
                "token": {"source": "literal", "value": "secret"},
            }
        },
        {"read_only": False},
        {"unexpected": "value"},
    ],
)
def test_plugin_rejects_unsafe_profiles(changes):
    raw = {"base_url": "https://example.test"}
    raw.update(copy.deepcopy(changes))
    with pytest.raises(ConfigurationError):
        validate_profile("primary", raw)


def test_duplicate_keys_and_aliases_are_rejected(tmp_path):
    path = tmp_path / ".open-data-products/plugins/semantics/config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("version: 1\nplugin_id: semantics\nsettings: &a {}\nother: *a\n")
    with pytest.raises(ValueError, match="configuration"):
        plugin_settings(open_workspace(tmp_path))


def test_setup_decline_does_not_create_plugin_config(tmp_path, monkeypatch):
    from open_data_products_semantics.setup import configure

    answers = iter(["semantics", "https://example.test", "", "", "", "", "", "no"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert configure(workspace_path=tmp_path) == 0
    assert not (tmp_path / ".open-data-products/plugins/semantics/config.yaml").exists()


def test_cli_migrate_and_search_use_plugin_profile(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    source = tmp_path / "connections.yaml"
    legacy(source)
    monkeypatch.setenv("REST_TOKEN", "example-test-token")
    assert (
        main(
            [
                "semantics",
                "config",
                "migrate",
                "--config",
                str(source),
                "--cache-workspace",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert "source unchanged" in capsys.readouterr().out
    seen = []

    def search(term, endpoint, **kwargs):
        seen.append((term, endpoint, kwargs["profile"].token_source))
        return {"candidates": []}

    monkeypatch.setattr(cli, "search_concepts", search)
    assert (
        main(
            [
                "semantics",
                "search",
                "--term",
                "wind",
                "--no-cache",
                "--config",
                str(source),
                "--cache-workspace",
                str(tmp_path),
                "--json",
            ]
        )
        == 0
    )
    assert seen == [("wind", "https://rest.example.test", "env")]
    assert '"candidates"' in capsys.readouterr().out


@pytest.mark.skipif(__import__("os").name != "posix", reason="SQLite ACLs not verified")
def test_mcp_reads_plugin_connection_and_requires_sparql_credential(
    tmp_path, monkeypatch
):
    import sys
    from open_data_products_semantics import mcp

    source = tmp_path / "connections.yaml"
    source.write_text(
        "version: 1\nstorage:\n  path: "
        + str(tmp_path / "private" / "cache.sqlite3")
        + "\n  journal_mode: delete\n"
    )
    write_plugin(
        tmp_path,
        {
            "primary": {
                "base_url": "https://rest.example.test",
                "sparql_url": "https://sparql.example.test/query",
                "auth": {
                    "type": "bearer_token",
                    "required": False,
                    "token": {"source": "env", "name": "REST_TOKEN"},
                },
                "sparql_auth": {
                    "type": "bearer_token",
                    "token": {"source": "env", "name": "SPARQL_TOKEN"},
                },
            }
        },
    )
    open_workspace(tmp_path, connections_file=source).storage.initialize()
    seen = []
    monkeypatch.setattr(
        mcp, "serve", lambda profile, cache: seen.append((profile, cache)) or 0
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["mcp", "--config", str(source), "--cache-workspace", str(tmp_path)],
    )
    assert mcp.main() == 0
    profile = seen[0][0]
    assert profile.base_url == "https://rest.example.test"
    assert mcp._exact_profile(profile).token_required is True
    assert mcp._exact_profile(profile).token_env == "SPARQL_TOKEN"


def test_editing_legacy_profile_copies_to_plugin_only_after_confirmation(
    tmp_path, monkeypatch
):
    from open_data_products_semantics.setup import configure

    source = tmp_path / "connections.yaml"
    legacy(source)
    before = source.read_bytes()
    monkeypatch.chdir(tmp_path)
    answers = iter(["", "", "", "", "", "", "", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert configure("vocab") == 0
    assert source.read_bytes() == before
    profile = select_profile(open_workspace(tmp_path), source, "vocab")
    assert profile.base_url == "https://rest.example.test"
    assert profile.sparql_token_env == "SPARQL_TOKEN"


def test_legacy_default_selection_works_for_mcp_style_call(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    assert select_profile(open_workspace(tmp_path), source).name == "vocab"


def test_migrate_selects_semantics_when_shared_default_is_other_platform(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    data = yaml.safe_load(source.read_text())
    data["connections"]["catalog"] = {
        "platform": "openmetadata",
        "base_url": "https://catalog.example.test",
    }
    data["default_connection"] = "catalog"
    source.write_text(yaml.safe_dump(data))
    assert migrate_legacy_profile(open_workspace(tmp_path), source) == "vocab"


def test_generic_edit_deduplicates_same_owner_and_rejects_distinct_owners(
    tmp_path, monkeypatch, capsys
):
    from open_data_products.cli import main
    from open_data_products import _optional_extensions
    import sys

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    calls = []

    def owner(name):
        calls.append(name)
        return 0

    owner.owns_connection = lambda name: name == "vocab"

    class Entry:
        def __init__(self, setup):
            self.setup = setup

        def load(self):
            return self.setup

    def discovered(*setups):
        return [("plugin", "example", "1", Entry(setup)) for setup in setups]

    monkeypatch.setattr(
        _optional_extensions, "discover_setup_plugins", lambda: discovered(owner, owner)
    )
    assert main(["config", "connections", "edit", "--name", "vocab"]) == 0
    assert calls == ["vocab"]

    def other(name):
        return 0

    other.owns_connection = lambda name: name == "vocab"
    monkeypatch.setattr(
        _optional_extensions, "discover_setup_plugins", lambda: discovered(owner, other)
    )
    assert main(["config", "connections", "edit", "--name", "vocab"]) == 1
    assert "multiple plugins" in capsys.readouterr().err


def test_connection_test_uses_separate_profiles_and_reports_partial_failure(
    tmp_path, monkeypatch, capsys
):
    import json
    from open_data_products.cli import main
    from open_data_products_semantics import cli, sparql

    write_plugin(
        tmp_path,
        {
            "primary": {
                "base_url": "https://rest.example.test",
                "sparql_url": "https://sparql.example.test/query",
                "auth": {
                    "type": "bearer_token",
                    "required": False,
                    "token": {"source": "env", "name": "REST_TOKEN"},
                },
                "sparql_auth": {
                    "type": "bearer_token",
                    "token": {"source": "env", "name": "SPARQL_TOKEN"},
                },
            }
        },
    )
    monkeypatch.setenv("REST_TOKEN", "test-rest-secret")
    monkeypatch.setenv("SPARQL_TOKEN", "test-sparql-secret")
    seen = []

    def broad(term, endpoint, profile):
        seen.append((term, endpoint, profile.token()))
        return {"candidates": []}

    def exact(term, profile, language):
        seen.append((term, profile.base_url, profile.token()))
        raise ValueError("service error containing test-sparql-secret")

    monkeypatch.setattr(cli, "search_concepts", broad)
    monkeypatch.setattr(sparql, "search_exact", exact)
    assert (
        main(
            [
                "semantics",
                "config",
                "test",
                "--cache-workspace",
                str(tmp_path),
                "--term",
                "tree",
                "--json",
            ]
        )
        == 1
    )
    output = capsys.readouterr().out
    assert json.loads(output) == {"rest": "ok", "sparql": "failed"}
    assert "secret" not in output
    assert seen == [
        ("tree", "https://rest.example.test", "test-rest-secret"),
        ("tree", "https://sparql.example.test/query", "test-sparql-secret"),
    ]


def test_connection_test_reports_missing_optional_sparql(tmp_path, monkeypatch, capsys):
    import json
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    write_plugin(tmp_path, {"primary": {"base_url": "https://rest.example.test"}})
    monkeypatch.setattr(cli, "search_concepts", lambda *a, **kw: {"candidates": []})
    assert (
        main(
            [
                "semantics",
                "config",
                "test",
                "--cache-workspace",
                str(tmp_path),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {
        "rest": "ok",
        "sparql": "not_configured",
    }


def test_show_lists_connection_status_without_resolving_credentials(
    tmp_path, monkeypatch, capsys
):
    import json
    from open_data_products.cli import main

    write_plugin(
        tmp_path,
        {
            "primary": {
                "base_url": "https://rest.example.test",
                "sparql_url": "https://sparql.example.test/query",
                "auth": {
                    "type": "bearer_token",
                    "required": False,
                    "token": {"source": "env", "name": "REST_TOKEN"},
                },
                "sparql_auth": {
                    "type": "bearer_token",
                    "token": {"source": "env", "name": "SPARQL_TOKEN"},
                },
            }
        },
    )
    monkeypatch.setenv("REST_TOKEN", "secret-not-for-output")
    assert (
        main(
            [
                "semantics",
                "config",
                "show",
                "--cache-workspace",
                str(tmp_path),
                "--json",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "secret-not-for-output" not in output
    assert json.loads(output) == {
        "source": "plugin",
        "default_connection": "primary",
        "profiles": [
            {
                "name": "primary",
                "rest_configured": True,
                "sparql_configured": True,
                "rest_auth": "optional",
                "sparql_auth": "required",
            }
        ],
    }


def test_connection_test_loads_dotenv_as_search_does(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main
    from open_data_products_semantics import cli

    write_plugin(
        tmp_path,
        {
            "primary": {
                "base_url": "https://rest.example.test",
                "auth": {
                    "type": "bearer_token",
                    "token": {"source": "env", "name": "TEST_VOCAB_TOKEN"},
                },
            }
        },
    )
    (tmp_path / ".env").write_text("TEST_VOCAB_TOKEN=example-secret\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TEST_VOCAB_TOKEN", raising=False)
    observed = []

    def search(term, endpoint, profile):
        observed.append(profile.token())
        return {"candidates": []}

    monkeypatch.setattr(cli, "search_concepts", search)
    assert (
        main(
            [
                "semantics",
                "config",
                "test",
                "--cache-workspace",
                str(tmp_path),
                "--json",
            ]
        )
        == 0
    )
    assert observed == ["example-secret"]
    assert "example-secret" not in capsys.readouterr().out


def test_legacy_semantics_selection_ignores_unrelated_plugin_profile(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    root = yaml.safe_load(source.read_text())
    root["connections"]["other_plugin"] = {
        "platform": "other",
        "plugin_specific": "opaque",
    }
    source.write_text(yaml.safe_dump(root))
    assert (
        select_profile(open_workspace(tmp_path), source, "vocab").base_url
        == "https://rest.example.test"
    )


def test_migration_adds_a_distinct_profile_without_replacing_default(tmp_path):
    source = tmp_path / "connections.yaml"
    legacy(source)
    path = write_plugin(
        tmp_path,
        {"primary": {"base_url": "https://existing.example.test"}},
        extra={"search": {"rest_workers": 2}},
    )
    before = source.read_bytes()
    workspace = open_workspace(tmp_path)
    assert migrate_legacy_profile(workspace, source, "vocab") == "vocab"
    assert source.read_bytes() == before
    settings = yaml.safe_load(path.read_text())["settings"]
    assert settings["search"]["rest_workers"] == 2
    assert settings["connections"]["default_connection"] == "primary"
    assert set(settings["connections"]["profiles"]) == {"primary", "vocab"}
    assert select_profile(workspace, source).base_url == "https://existing.example.test"
    assert (
        select_profile(workspace, source, "vocab").base_url
        == "https://rest.example.test"
    )


def test_migration_does_not_overwrite_concurrent_plugin_edits(tmp_path, monkeypatch):
    from open_data_products_semantics import connections

    source = tmp_path / "connections.yaml"
    legacy(source)
    path = write_plugin(
        tmp_path, {"primary": {"base_url": "https://existing.example.test"}}
    )
    original_loader = connections.plugin_settings
    changed = (
        "version: 1\nplugin_id: semantics\nsettings:\n  search:\n    rest_workers: 3\n"
    )

    def interleaved(workspace):
        result = original_loader(workspace)
        path.write_text(changed)
        return result

    monkeypatch.setattr(connections, "plugin_settings", interleaved)
    with pytest.raises(ValueError, match="changed during migration"):
        migrate_legacy_profile(open_workspace(tmp_path), source, "vocab")
    assert path.read_text() == changed


def test_setup_rejects_invalid_existing_default_before_prompt(tmp_path, monkeypatch):
    from open_data_products_semantics.setup import configure

    path = tmp_path / ".open-data-products/plugins/semantics/config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "plugin_id": "semantics",
                "settings": {
                    "connections": {"default_connection": "missing", "profiles": {}}
                },
            }
        )
    )
    before = path.read_bytes()
    monkeypatch.setattr(
        "builtins.input", lambda prompt: pytest.fail("must validate before prompting")
    )
    with pytest.raises(ValueError, match="Default Semantics connection"):
        configure(workspace_path=tmp_path)
    assert path.read_bytes() == before
