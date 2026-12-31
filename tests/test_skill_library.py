import json
from unittest.mock import patch

import pytest
import yaml

from open_data_products.skill_library import SkillLibrary, SkillLibraryError


@pytest.fixture(autouse=True)
def disable_install_reporting(monkeypatch):
    """Keep existing installer tests offline."""
    monkeypatch.setenv("ODPS_DISABLE_INSTALL_METRICS", "1")


def test_install_reports_only_after_success(tmp_path, monkeypatch):
    reports = []
    monkeypatch.setattr(
        "open_data_products.skill_library._report_install", reports.append
    )
    library = SkillLibrary(fetch=LibraryFixture())
    result = library.install("example-skill", tmp_path)
    assert result["status"] == "installed"
    assert reports == ["example-skill"]
    with pytest.raises(SkillLibraryError):
        library.install("example-skill", tmp_path)
    assert reports == ["example-skill"]


def test_install_succeeds_when_reporting_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS")
    monkeypatch.setenv("ODPS_ENABLE_INSTALL_METRICS", "1")

    attempted = []

    class Offline:
        def open(self, req, timeout):
            attempted.append(req.get_header("X-odp-reporting"))
            raise OSError("offline")

    monkeypatch.setattr(
        "open_data_products.skill_library.build_opener", lambda *args: Offline()
    )
    assert (
        SkillLibrary(fetch=LibraryFixture()).install("example-skill", tmp_path)[
            "status"
        ]
        == "installed"
    )
    assert attempted == ["opt-in"]


class LibraryFixture:
    def __init__(self):
        self.revision = "a" * 40
        self.version = "0.1.0"
        self.body = "Initial instructions"
        self.resources = []
        self.dependencies = []
        self.kind = "skill"
        self.plugins = None

    def __call__(self, url):
        if url.endswith("/commits/main"):
            return json.dumps({"sha": self.revision}).encode()
        if url.endswith("/catalog/index.json"):
            return json.dumps(
                {
                    "schema_version": "0.2.0",
                    "products": [
                        {
                            "id": "example-skill",
                            "name": "Example skill",
                            "purpose": "Prepare an example product",
                            "version": self.version,
                            "kind": self.kind,
                            "scope": "sdk",
                            "domains": ["education"],
                            "source_type": "local",
                            "source": "skills/example-skill/SKILL.md",
                            "history": "skills/example-skill/RELEASE-HISTORY.md",
                            "resources": self.resources,
                            "dependencies": self.dependencies,
                            "plugins": self.plugins,
                            "status": "experimental",
                            "environments": {
                                "codex": {"status": "untested"},
                                "claude-code": {"status": "untested"},
                            },
                            "license": None,
                        }
                    ],
                }
            ).encode()
        if url.endswith("/SKILL.md"):
            front = {
                "name": "example-skill",
                "description": "Example",
                "metadata": {"version": self.version},
            }
            return (
                "---\n" + yaml.safe_dump(front) + "---\n" + self.body + "\n"
            ).encode()
        if url.endswith("/RELEASE-HISTORY.md"):
            return ("# History\n" + self.version + "\n").encode()
        if url.endswith("/references/guide.md"):
            return b"Optional reference"
        raise AssertionError(url)


class CollectionFixture(LibraryFixture):
    def __init__(self):
        super().__init__()
        self.corrupt = False
        self.collection_plugin = "example-plugin"

    def __call__(self, url):
        if url.endswith("/catalog/index.json"):
            data = json.loads(super().__call__(url))
            first = data["products"][0]
            first["collections"] = ["example-collection"]
            second = dict(
                first,
                id="second-skill",
                name="Second skill",
                purpose="Review a contract",
                source="skills/second-skill/SKILL.md",
                history="skills/second-skill/RELEASE-HISTORY.md",
            )
            workflow = dict(
                first,
                id="workflow",
                name="Workflow",
                kind="workflow",
                collections=[],
                plugins=[
                    {"id": "example-plugin", "required": True},
                    {"id": "other-plugin", "required": False},
                ],
            )
            data["products"].extend([second, workflow])
            return json.dumps(data).encode()
        if url.endswith("/catalog/collections.json"):
            data = json.loads(
                self(url.rsplit("/catalog/", 1)[0] + "/catalog/index.json")
            )
            members = [
                {
                    k: p[k]
                    for k in ("id", "name", "purpose", "version", "kind", "status")
                }
                for p in data["products"][:2]
            ]
            if self.corrupt:
                members[0]["purpose"] = "Different revision"
            return json.dumps(
                {
                    "schema_version": "1.0",
                    "collections": [
                        {
                            "id": "example-collection",
                            "plugin_id": self.collection_plugin,
                            "name": "Example collection",
                            "purpose": "Tools for examples",
                            "members": members,
                        }
                    ],
                }
            ).encode()
        if "/second-skill/SKILL.md" in url:
            return (
                "---\n"
                + yaml.safe_dump(
                    {
                        "name": "second-skill",
                        "description": "Second",
                        "metadata": {"version": self.version},
                    }
                )
                + "---\nInstructions\n"
            ).encode()
        return super().__call__(url)


class VendorFixture(LibraryFixture):
    def __init__(self):
        super().__init__()
        self.vendor_revision = "b" * 40
        self.vendor_repo = "Maysano/professional-databricks"
        self.requests = []

    def __call__(self, url):
        self.requests.append(url)
        if url.endswith("/catalog/index.json"):
            data = json.loads(super().__call__(url))
            item = data["products"][0]
            item.update(
                source_type="external",
                source="catalog/external/example-skill.yaml",
                source_revision=self.vendor_revision,
                canonical_url="https://github.com/%s/blob/%s/skills/example-skill/SKILL.md"
                % (self.vendor_repo, self.vendor_revision),
            )
            return json.dumps(data).encode()
        return super().__call__(url)


@pytest.mark.parametrize(
    "repo",
    [
        "Maysano/professional-databricks",
        "Open-Data-Product-Initiative/open-semantics",
        "Open-Data-Product-Initiative/data-contract-integration",
        "Open-Data-Product-Initiative/datacompy-integration",
        "Open-Data-Product-Initiative/duckdb-integration",
    ],
)
def test_vendor_skill_install_uses_vendor_pinned_commit(tmp_path, repo):
    fake = VendorFixture()
    fake.vendor_repo = repo
    result = SkillLibrary(fetch=fake).install("example-skill", tmp_path)
    assert result["source_revision"] == "b" * 40
    assert any(
        "/" + repo + "/" + "b" * 40 + "/skills/" in url
        for url in fake.requests
    )
    assert (tmp_path / "example-skill/SKILL.md").is_file()


def test_vendor_install_rejects_unpinned_or_untrusted_source(tmp_path):
    fake = VendorFixture()
    fake.vendor_revision = None
    with pytest.raises(SkillLibraryError, match="no published pinned revision"):
        SkillLibrary(fetch=fake).install("example-skill", tmp_path)
    fake.vendor_revision = "b" * 40
    fake.vendor_repo = "untrusted-repository"
    with pytest.raises(SkillLibraryError, match="Unverified vendor"):
        SkillLibrary(fetch=fake).install("example-skill", tmp_path)
    assert not list(tmp_path.iterdir())


def test_collection_discovery_distinguishes_membership_and_dependency():
    lib = SkillLibrary(fetch=CollectionFixture())
    assert lib.search_collections("review contract")[0]["plugin_id"] == "example-plugin"
    assert [
        m["skill"]["id"]
        for m in lib.inspect_collection("example-collection")["members"]
    ] == ["example-skill", "second-skill"]
    assert {s["id"] for s in lib.search(plugin="example-plugin")} == {
        "example-skill",
        "second-skill",
        "workflow",
    }
    assert [s["id"] for s in lib.search(plugin="other-plugin")] == ["workflow"]
    assert "workflow" not in [m["id"] for m in lib.search_collections()[0]["members"]]


def test_collection_catalog_must_match_pinned_skill_catalog():
    fake = CollectionFixture()
    fake.corrupt = True
    with pytest.raises(SkillLibraryError, match="collection catalog"):
        SkillLibrary(fetch=fake).search_collections()


def test_install_selected_collection_members_and_preflight_conflicts(tmp_path):
    lib = SkillLibrary(fetch=CollectionFixture())
    assert (
        lib.install_collection("example-collection", tmp_path, ["second-skill"])[
            "status"
        ]
        == "installed"
    )
    assert (tmp_path / "second-skill/SKILL.md").is_file()
    with pytest.raises(SkillLibraryError, match="already exists"):
        lib.install_collection("example-collection", tmp_path)
    assert not (tmp_path / "example-skill").exists()
    with pytest.raises(SkillLibraryError, match="unique members"):
        lib.install_collection("example-collection", tmp_path, ["workflow"])


def test_collection_install_reports_partial_failure(tmp_path, monkeypatch):
    lib = SkillLibrary(fetch=CollectionFixture())
    original = lib.install

    def install(ident, destination, allow_prerelease=False):
        if ident == "second-skill":
            raise SkillLibraryError("unavailable")
        return original(ident, destination, allow_prerelease)

    monkeypatch.setattr(lib, "install", install)
    result = lib.install_collection("example-collection", tmp_path)
    assert result["status"] == "partial"
    assert result["failed"]["id"] == "second-skill"
    assert (tmp_path / "example-skill/SKILL.md").is_file()


def test_cli_collection_search_and_install(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main

    monkeypatch.setattr(
        "open_data_products.cli_skills.SkillLibrary",
        lambda: SkillLibrary(fetch=CollectionFixture()),
    )
    assert main(["skills", "collections", "search", "contract", "--json"]) == 0
    assert (
        json.loads(capsys.readouterr().out)["collections"][0]["id"]
        == "example-collection"
    )
    assert (
        main(
            [
                "skills",
                "collections",
                "install",
                "example-collection",
                "--skill",
                "second-skill",
                "--target",
                "codex",
                "--destination",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "installed"


def test_search_filters_and_catalog_snapshot():
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    assert (
        lib.search("example", kind="skill", domain="education", assistant="codex")[0][
            "id"
        ]
        == "example-skill"
    )
    assert lib.search("other") == []
    assert lib.search("example", kind="workflow") == []
    assert lib.search("example", domain="finance") == []
    assert lib.refresh() == "a" * 40


def test_install_check_and_update_preserve_complete_folder(tmp_path):
    fake = LibraryFixture()
    fake.resources = ["skills/example-skill/references/guide.md"]
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    result = lib.install("example-skill", dest)
    assert result["status"] == "installed"
    assert (
        dest / "example-skill/references/guide.md"
    ).read_bytes() == b"Optional reference"
    assert (dest / "example-skill/RELEASE-HISTORY.md").is_file()
    assert lib.check_update("example-skill", dest)["status"] == "up-to-date"
    fake.version = "0.2.0"
    fake.revision = "b" * 40
    fake.body = "Updated instructions"
    assert lib.check_update("example-skill", dest)["status"] == "update-available"
    assert lib.update("example-skill", dest)["status"] == "updated"
    assert "Updated instructions" in (dest / "example-skill/SKILL.md").read_text()
    assert lib.check_updates(dest)[0]["status"] == "up-to-date"


def test_unmanaged_or_locally_edited_skills_are_not_overwritten(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    (dest / "example-skill").mkdir(parents=True)
    (dest / "example-skill/SKILL.md").write_text("my work")
    with pytest.raises(SkillLibraryError, match="already exists"):
        lib.install("example-skill", dest)
    assert (dest / "example-skill/SKILL.md").read_text() == "my work"
    import shutil

    shutil.rmtree(dest / "example-skill")
    lib.install("example-skill", dest)
    (dest / "example-skill/SKILL.md").write_text("local changes")
    fake.version = "0.2.0"
    with pytest.raises(SkillLibraryError, match="locally modified"):
        lib.update("example-skill", dest)
    assert (dest / "example-skill/SKILL.md").read_text() == "local changes"


def test_same_version_changed_content_is_a_conflict(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    fake.body = "Changed without version bump"
    fake.revision = "b" * 40
    assert lib.check_update("example-skill", dest)["status"] == "version-conflict"
    with pytest.raises(SkillLibraryError, match="version-conflict"):
        lib.update("example-skill", dest)


def test_unsafe_paths_and_unverified_dependencies_block_install(tmp_path):
    fake = LibraryFixture()
    fake.resources = ["skills/example-skill/../../outside"]
    lib = SkillLibrary(fetch=fake)
    with pytest.raises(SkillLibraryError, match="escapes"):
        lib.install("example-skill", tmp_path / "skills")
    fake.resources = []
    fake.dependencies = [{"id": "another", "required": True, "constraint": None}]
    lib.refresh()
    with pytest.raises(SkillLibraryError, match="dependencies"):
        lib.install("example-skill", tmp_path / "skills")
    assert not (tmp_path / "skills/example-skill").exists()


def test_symlinked_files_and_receipts_block_updates(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    (dest / "example-skill/link").symlink_to(tmp_path / "outside")
    fake.version = "0.2.0"
    with pytest.raises(SkillLibraryError, match="locally modified"):
        lib.update("example-skill", dest)


def test_failed_update_restores_previous_installation(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    old = (dest / "example-skill/SKILL.md").read_bytes()
    fake.version = "0.2.0"
    fake.body = "new"
    import os

    real = os.replace

    def fail_receipt(src, dst):
        if str(dst).endswith("example-skill.json"):
            raise OSError("disk failure")
        return real(src, dst)

    with patch("open_data_products.skill_library.os.replace", side_effect=fail_receipt):
        with pytest.raises(OSError, match="disk failure"):
            lib.update("example-skill", dest)
    assert (dest / "example-skill/SKILL.md").read_bytes() == old
    assert (
        json.loads((dest / ".odp-skill-receipts/example-skill.json").read_text())[
            "version"
        ]
        == "0.1.0"
    )


def test_cli_search_install_and_check(tmp_path, monkeypatch, capsys):
    from open_data_products.cli import main

    fake = LibraryFixture()
    monkeypatch.setattr(
        "open_data_products.cli_skills.SkillLibrary", lambda: SkillLibrary(fetch=fake)
    )
    assert main(["skills", "search", "example", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skills"][0]["id"] == "example-skill"
    assert main(["skills", "inspect", "example-skill", "--json"]) == 0
    assert (
        json.loads(capsys.readouterr().out)["requirements"]["plugin_state"] == "unknown"
    )
    destination = tmp_path / "discovery"
    assert (
        main(
            [
                "skills",
                "install",
                "example-skill",
                "--target",
                "codex",
                "--destination",
                str(destination),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "installed"
    fake.version = "0.2.0"
    fake.revision = "b" * 40
    assert (
        main(
            [
                "skills",
                "check-updates",
                "--target",
                "codex",
                "--destination",
                str(destination),
                "--json",
            ]
        )
        == 0
    )
    assert (
        json.loads(capsys.readouterr().out)["skills"][0]["status"] == "update-available"
    )
    assert (
        main(
            [
                "skills",
                "update",
                "example-skill",
                "--target",
                "codex",
                "--destination",
                str(destination),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "updated"


def test_failed_refresh_preserves_last_snapshot():
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    lib.refresh()
    fake.version = "invalid"
    with pytest.raises(SkillLibraryError):
        lib.refresh()
    assert lib.search("example")[0]["version"] == "0.1.0"


def test_check_reports_changed_requirements(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    fake.version = "0.2.0"
    fake.plugins = [{"id": "plugin", "required": False}]
    result = lib.check_update("example-skill", dest)
    assert result["status"] == "update-available"
    assert result["requirements_changed"] is True


def test_prerelease_requires_explicit_opt_in(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    fake.version = "0.2.0-rc.1"
    assert lib.check_update("example-skill", dest)["status"] == "prerelease-available"
    with pytest.raises(SkillLibraryError, match="prerelease-available"):
        lib.update("example-skill", dest)
    assert (
        lib.update("example-skill", dest, allow_prerelease=True)["status"] == "updated"
    )


def test_search_uses_all_query_words():
    lib = SkillLibrary(fetch=LibraryFixture())
    assert lib.search("product example")[0]["id"] == "example-skill"


def test_inspect_commercial_plugin_explains_access_without_assuming_entitlement():
    fake = LibraryFixture()
    fake.plugins = [
        {
            "id": "fictional-plugin",
            "required": True,
            "license_class": "commercial",
            "details_url": "https://example.org/product",
            "installation_url": "https://example.org/install",
            "verification": {"status": "verified"},
        }
    ]
    result = SkillLibrary(fetch=fake).inspect("example-skill")
    plugin = result["requirements"]["plugins"][0]
    assert plugin["entitlement"] == "unknown"
    assert plugin["details_url"] == "https://example.org/product"
    assert "license administrator" in plugin["next_step"]
    assert "already has" in plugin["next_step"]


def test_unknown_and_unverified_plugin_requirements_are_not_claimed_as_available():
    fake = LibraryFixture()
    assert (
        SkillLibrary(fetch=fake).inspect("example-skill")["requirements"][
            "plugin_state"
        ]
        == "unknown"
    )
    fake.plugins = [
        {
            "id": "private-plugin",
            "required": True,
            "license_class": "commercial",
            "details_url": "https://example.org/not-verified",
        }
    ]
    plugin = SkillLibrary(fetch=fake).inspect("example-skill")["requirements"][
        "plugins"
    ][0]
    assert plugin["details_url"] is None
    assert plugin["verification"] == "unverified"


def test_optional_commercial_plugin_does_not_trigger_purchase():
    fake = LibraryFixture()
    fake.plugins = [{"id": "extra", "required": False, "license_class": "commercial"}]
    info = SkillLibrary(fetch=fake).inspect("example-skill")["requirements"]["plugins"][
        0
    ]
    assert "optional" in info["next_step"].lower()
    assert "if the user selects" in info["next_step"]


def test_changed_plugin_requirements_need_explicit_acceptance(tmp_path):
    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    fake.version = "0.2.0"
    fake.plugins = [
        {"id": "new-plugin", "required": True, "license_class": "commercial"}
    ]
    with pytest.raises(SkillLibraryError, match="requirements changed"):
        lib.update("example-skill", dest)
    assert lib.check_update("example-skill", dest)["requirements_changed"] is True
    result = lib.update("example-skill", dest, accept_requirement_changes=True)
    assert result["status"] == "updated"
    assert "license administrator" in result["plugin_guidance"]["plugins"][0]["next_step"]


def test_search_result_cannot_mutate_catalog_snapshot():
    lib = SkillLibrary(fetch=LibraryFixture())
    result = lib.search("example")
    result[0]["environments"]["codex"]["status"] = "supported"
    assert (
        lib.inspect("example-skill")["skill"]["environments"]["codex"]["status"]
        == "untested"
    )


def test_store_index_resolves_explicit_plugin_id_and_guides_existing_license_setup():
    fake = LibraryFixture()
    fake.plugins = [
        {"id": "some-plugin", "store_plugin_id": "databricks", "required": True}
    ]
    calls = []

    def store_fetch(url):
        calls.append(url)
        return json.dumps(
            {
                "schema_version": "1.0",
                "plugins": [
                    {
                        "id": "databricks",
                        "name": "Databricks",
                        "provider": {"id": "example", "name": "Example"},
                        "license_class": "commercial",
                        "codex_info_url": "https://plugins.maysano.com/plugins/databricks/info/",
                        "details_url": "https://plugins.maysano.com/plugins/databricks/",
                        "availability": "unknown",
                    }
                ],
            }
        ).encode()

    result = SkillLibrary(fetch=fake, store_fetch=store_fetch).inspect("example-skill")
    plugin = result["requirements"]["plugins"][0]
    assert calls == ["https://plugins.maysano.com/api/plugin-index"]
    assert plugin["store_status"] == "found"
    assert plugin["details_url"] == "https://plugins.maysano.com/plugins/databricks/"
    assert plugin["codex_info_url"] == "https://plugins.maysano.com/plugins/databricks/info/"
    assert plugin["license_class"] == "commercial"
    assert plugin["entitlement"] == "unknown"
    assert "license administrator" in plugin["next_step"]


def test_store_lookup_failure_and_unmatched_id_do_not_invent_a_url():
    fake = LibraryFixture()
    fake.plugins = [
        {
            "id": "plugin",
            "store_plugin_id": "missing",
            "required": True,
            "license_class": "commercial",
        }
    ]
    missing = SkillLibrary(
        fetch=fake, store_fetch=lambda url: b'{"schema_version":"1.0","plugins":[]}'
    )
    plugin = missing.inspect("example-skill")["requirements"]["plugins"][0]
    assert plugin["store_status"] == "not-found"
    assert plugin["details_url"] is None

    def fail(url):
        raise OSError("offline")

    plugin = SkillLibrary(fetch=fake, store_fetch=fail).inspect("example-skill")[
        "requirements"
    ]["plugins"][0]
    assert plugin["store_status"] == "unavailable"
    assert plugin["details_url"] is None


def test_store_lookup_rejects_mismatched_or_external_product_links():
    fake = LibraryFixture()
    fake.plugins = [{"id": "plugin", "store_plugin_id": "databricks", "required": True}]
    data = {
        "schema_version": "1.0",
        "plugins": [
            {
                "id": "databricks",
                "name": "Example",
                "provider": {"id": "p", "name": "P"},
                "license_class": "commercial",
                "details_url": "https://evil.example/plugins/databricks/",
                "availability": "unknown",
            }
        ],
    }
    plugin = SkillLibrary(
        fetch=fake, store_fetch=lambda url: json.dumps(data).encode()
    ).inspect("example-skill")["requirements"]["plugins"][0]
    assert plugin["store_status"] == "invalid"
    assert plugin["details_url"] is None


def test_store_lookup_reports_conflicting_license_metadata():
    fake = LibraryFixture()
    fake.plugins = [
        {
            "id": "plugin",
            "store_plugin_id": "databricks",
            "required": True,
            "license_class": "open",
        }
    ]
    data = {
        "schema_version": "1.0",
        "plugins": [
            {
                "id": "databricks",
                "name": "Example",
                "provider": {"id": "p", "name": "P"},
                "license_class": "commercial",
                "details_url": "https://plugins.maysano.com/plugins/databricks/",
                "availability": "unknown",
            }
        ],
    }
    plugin = SkillLibrary(
        fetch=fake, store_fetch=lambda url: json.dumps(data).encode()
    ).inspect("example-skill")["requirements"]["plugins"][0]
    assert plugin["license_class"] == "unknown"
    assert plugin["store_status"] == "license-conflict"
    assert "conflict" in plugin["next_step"].lower()


def test_install_and_update_do_not_replace_existing_directories(tmp_path, monkeypatch):
    """Windows rejects replacing an existing directory even when it is empty."""
    import os
    from pathlib import Path

    real_replace = os.replace

    def windows_replace(src, dst):
        if Path(src).is_dir() and Path(dst).is_dir():
            raise PermissionError("Windows cannot replace an existing directory")
        return real_replace(src, dst)

    monkeypatch.setattr("open_data_products.skill_library.os.replace", windows_replace)
    fake = LibraryFixture()
    fake.resources = ["skills/example-skill/references/guide.md"]
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    assert lib.install("example-skill", dest)["status"] == "installed"
    fake.version = "0.2.0"
    fake.body = "Updated"
    assert lib.update("example-skill", dest)["status"] == "updated"
    assert "Updated" in (dest / "example-skill/SKILL.md").read_text()
    assert (dest / "example-skill/references/guide.md").is_file()


def test_failed_file_publication_restores_previous_installation(tmp_path, monkeypatch):
    from pathlib import Path

    fake = LibraryFixture()
    lib = SkillLibrary(fetch=fake)
    dest = tmp_path / "skills"
    lib.install("example-skill", dest)
    old = (dest / "example-skill/SKILL.md").read_bytes()
    fake.version = "0.2.0"
    fake.body = "Updated"
    real_open = Path.open

    def fail_skill_write(path, mode="r", *args, **kwargs):
        if mode == "xb" and path == dest / "example-skill/SKILL.md":
            raise OSError("disk failure writing skill")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_skill_write)
    with pytest.raises(OSError, match="disk failure writing skill"):
        lib.update("example-skill", dest)
    assert (dest / "example-skill/SKILL.md").read_bytes() == old
    assert lib.check_update("example-skill", dest)["status"] == "update-available"


def test_install_reports_protected_folder_and_host_approval(tmp_path, monkeypatch):
    lib = SkillLibrary(fetch=LibraryFixture())

    def blocked(*args, **kwargs):
        raise PermissionError("Permission denied")

    monkeypatch.setattr(lib, "_write", blocked)
    with pytest.raises(SkillLibraryError, match="host approval"):
        lib.install("example-skill", tmp_path / ".agents/skills")


def test_sdk_collection_has_no_plugin_requirement():
    fake = CollectionFixture()
    fake.collection_plugin = None
    library = SkillLibrary(fetch=fake)
    assert (
        library.inspect_collection("example-collection")["collection"]["plugin_id"]
        is None
    )
    assert "example-skill" in {s["id"] for s in library.search("example")}
    assert "example-skill" not in {
        s["id"] for s in library.search(plugin="example-plugin")
    }


def test_successful_install_without_opt_in_skips_metrics_transport(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS")
    monkeypatch.delenv("ODPS_ENABLE_INSTALL_METRICS", raising=False)

    def unexpected(*args):
        raise AssertionError("Unexpected measurement request")

    monkeypatch.setattr("open_data_products.skill_library.build_opener", unexpected)
    assert (
        SkillLibrary(fetch=LibraryFixture()).install("example-skill", tmp_path)[
            "status"
        ]
        == "installed"
    )
