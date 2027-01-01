"""Marketplace discovery through Python, the CLI and read-only MCP."""

import json

import pytest

from open_data_products import SkillLibrary, SkillLibraryError
from open_data_products.cli import main
from open_data_products.mcp.server import handle

ORIGIN = "http://127.0.0.1:18272"
REVISION = "a" * 40


@pytest.fixture
def marketplace(monkeypatch):
    skill = {
        "id": "draft",
        "name": "Draft a product",
        "kind": "skill",
        "status": "published",
        "purpose": "Draft a product definition",
        "collection_plugins": ["platform"],
        "plugins": [],
    }
    products, listings = [], []
    for slug in ("platform", "other"):
        products.append(
            {
                "slug": slug,
                "skills": [
                    {
                        "name": "review",
                        "description": "Review a contract",
                        "source": "Professional plugin",
                    },
                    {
                        "name": "odp-validate",
                        "description": "Check an ODPS definition",
                        "source": "Open SDK",
                    },
                ],
            }
        )
        listings.append(
            {
                "id": slug,
                "name": slug.title(),
                "provider": {"id": "provider", "name": "Provider"},
                "license_class": "commercial",
                "details_url": ORIGIN + "/plugins/" + slug + "/",
                "sdk_plugin_id": "professional-" + slug,
            }
        )
    endpoints = {
        "/api/skills": {
            "revision": REVISION,
            "schema_version": "1.0",
            "skills": [skill],
        },
        "/api/skills/draft": {
            "revision": REVISION,
            "skill": dict(
                skill,
                content="---\nmetadata:\n  odps-environments: '{}'\n---\nPrivate skill body",
            ),
        },
        "/api/catalog": {"products": products, "source": [], "pypi": []},
        "/api/plugin-index": {"plugins": listings, "schema_version": "1.0"},
    }

    def fetch(url):
        assert url.startswith(ORIGIN + "/api/")
        return json.dumps(endpoints[url[len(ORIGIN) :]]).encode()

    monkeypatch.setenv("ODPS_MARKETPLACE_URL", ORIGIN)
    monkeypatch.setattr("open_data_products.skill_library._read_url", fetch)
    return endpoints


def test_skill_ownership_and_name_collisions(marketplace):
    lib = SkillLibrary()
    assert {s["id"] for s in lib.search(plugin="platform")} == {
        "plugin:platform:review",
        "odp-validate",
        "draft",
    }
    assert [
        s["id"] for s in lib.search("contract", plugin="professional-platform")
    ] == ["plugin:platform:review"]
    sdk = lib.inspect("odp-validate")["skill"]
    assert sdk["delivery"] == "sdk-repository"
    assert len(sdk["product_listings"]) == 2
    bundle = lib.inspect("plugin:platform:review")
    assert bundle["skill"]["delivery"] == "plugin-bundle"
    assert bundle["requirements"]["plugins"][0]["entitlement"] == "unknown"
    assert (
        bundle["requirements"]["plugins"][0]["details_url"]
        == ORIGIN + "/plugins/platform/"
    )
    with pytest.raises(SkillLibraryError, match="Ambiguous"):
        lib.inspect("review")
    assert "draft" not in {s["id"] for s in lib.search("draft", assistant="codex")}
    assert lib.refresh() == REVISION


def test_configured_catalog_preserves_setup_link_and_free_license_uncertainty(
    marketplace,
):
    listing = marketplace["/api/plugin-index"]["plugins"][0]
    listing["license_class"] = "free"
    listing["codex_info_url"] = ORIGIN + "/plugins/platform/info/"
    plugin = SkillLibrary().inspect("plugin:platform:review")["requirements"][
        "plugins"
    ][0]
    assert plugin["license_class"] == "unknown"
    assert plugin["codex_info_url"] == listing["codex_info_url"]

    listing["codex_info_url"] = "https://example.test/plugins/platform/info/"
    plugin = SkillLibrary().inspect("plugin:platform:review")["requirements"][
        "plugins"
    ][0]
    assert plugin["store_status"] == "invalid"
    assert plugin["codex_info_url"] is None


def test_marketplace_discovery_cli_and_read_only_mcp(marketplace, capsys):
    assert main(["skills", "search", "--plugin", "platform", "--json"]) == 0
    ids = [s["id"] for s in json.loads(capsys.readouterr().out)["skills"]]

    def call(name, **args):
        response = handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            },
            read_only=True,
        )
        result = response["result"]
        assert not result.get("isError")
        return json.loads(result["content"][0]["text"])

    first = call("search_skills", plugin="platform", limit=1)
    rest = call("search_skills", plugin="platform", offset=first["next_offset"])
    assert first["total"] == len(ids)
    assert rest["next_offset"] is None
    assert [s["id"] for s in first["skills"] + rest["skills"]] == ids
    assert "Private skill body" not in json.dumps(call("inspect_skill", id="draft"))
    assert (
        call("inspect_skill", id="plugin:platform:review")["skill"]["delivery"]
        == "plugin-bundle"
    )


def test_marketplace_failure_is_distinct_from_no_matches(marketplace):
    marketplace["/api/catalog"]["products"] = None
    with pytest.raises(SkillLibraryError, match="Invalid marketplace"):
        SkillLibrary().search("contract")


def test_marketplace_detects_revision_change(marketplace):
    marketplace["/api/skills/draft"]["revision"] = "f" * 40
    with pytest.raises(SkillLibraryError, match="snapshot changed"):
        SkillLibrary().inspect("draft")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://a:b@example.org",
        "http://localhost/data",
        "file:///tmp",
    ],
)
def test_marketplace_requires_a_configured_origin(url):
    with pytest.raises(SkillLibraryError, match="origin"):
        SkillLibrary(marketplace_url=url)
