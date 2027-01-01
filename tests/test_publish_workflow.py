"""Tests for packaging publication workflows."""

import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTPYPI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-testpypi.yml"
PYPI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish-pypi.yml"
PYPROJECT = REPO_ROOT / "pyproject.toml"
MANIFEST = REPO_ROOT / "MANIFEST.in"
DOCS_DIR = REPO_ROOT / "docs"
DEVELOPMENT_DOC = DOCS_DIR / "development" / "README.md"
README = REPO_ROOT / "README.md"


def test_testpypi_workflow_uses_manual_trusted_publishing() -> None:
    content = TESTPYPI_WORKFLOW.read_text(encoding="utf-8")

    for expected in (
        "name: Publish to TestPyPI",
        "workflow_dispatch:",
        "id-token: write",
        "python -m build --quiet",
        "actions/upload-artifact@v4",
        "pypa/gh-action-pypi-publish@release/v1",
        "repository-url: https://test.pypi.org/legacy/",
    ):
        assert expected in content


def test_pypi_workflow_uses_release_trusted_publishing_with_version_guard() -> None:
    content = PYPI_WORKFLOW.read_text(encoding="utf-8")

    for expected in (
        "name: Publish to PyPI",
        "workflow_dispatch:",
        "release:",
        "types: [published]",
        "id-token: write",
        "python -m build --quiet",
        "actions/upload-artifact@v4",
        "pypa/gh-action-pypi-publish@release/v1",
        "Verify package version matches release",
        "DISPATCH_VERSION",
        "open_data_products/__init__.py",
        'for package in ("jira", "databricks", "aws", "openmetadata")',
    ):
        assert expected in content

    assert "repository-url: https://test.pypi.org/legacy/" not in content


def test_release_version_guard_accepts_only_matching_version(tmp_path) -> None:
    import os
    import shutil
    import subprocess
    import sys
    import yaml

    workflow = yaml.safe_load(PYPI_WORKFLOW.read_text(encoding="utf-8"))
    step = next(
        step
        for step in workflow["jobs"]["publish"]["steps"]
        if step.get("name") == "Verify package version matches release or manual input"
    )
    script = step["run"].split("\n", 1)[1].rsplit("\nPYCODE", 1)[0]
    from open_data_products import __version__

    for version, expected_success in ((__version__, True), ("999.0.0", False)):
        env = dict(os.environ, DISPATCH_VERSION=version, RELEASE_TAG="")
        result = subprocess.run([sys.executable, "-c", script], cwd=REPO_ROOT, env=env)
        assert (result.returncode == 0) == expected_success

    for filename in (
        "open_data_products/__init__.py",
        *(
            f"packages/{name}/pyproject.toml"
            for name in ("jira", "databricks", "aws", "openmetadata")
        ),
    ):
        target = tmp_path / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / filename, target)

    jira = tmp_path / "packages/jira/pyproject.toml"
    jira.write_text(
        re.sub(
            r'^version = ".+?"',
            'version = "999.0.0"',
            jira.read_text(),
            count=1,
            flags=re.MULTILINE,
        ),
        encoding="utf-8",
    )
    env = dict(os.environ, DISPATCH_VERSION=__version__, RELEASE_TAG="")
    result = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, env=env)
    assert result.returncode != 0


def test_manual_pypi_dispatch_keeps_attestations_enabled_by_default() -> None:
    content = PYPI_WORKFLOW.read_text(encoding="utf-8")

    assert (
        "attestations:\n"
        '        description: "Generate PyPI provenance attestations"\n'
        "        required: false\n"
        "        type: boolean\n"
        "        default: true"
    ) in content
    assert (
        "attestations: ${{ github.event_name != 'workflow_dispatch' || "
        "inputs.attestations }}"
    ) in content


def test_readme_uses_the_dynamic_pypi_version_badge() -> None:
    content = README.read_text(encoding="utf-8")

    assert (
        "[![PyPI version](https://img.shields.io/pypi/v/open-data-products.svg)]"
        "(https://pypi.org/project/open-data-products/)"
    ) in content
    assert "badge.fury.io/py/open-data-products" not in content


def test_readme_describes_dcat_and_dprod_interoperability_boundaries() -> None:
    """The release overview keeps catalog conversion claims evidence-bounded."""
    content = README.read_text(encoding="utf-8")

    assert "Catalog interoperability stays deliberately conservative" in content
    assert "Neither workflow approves a product" in content
    documentation = content.split("## Documentation", maxsplit=1)[1]
    assert "[DPROD interoperability]" in documentation


def test_pypi_readme_links_match_the_sdk_documentation() -> None:
    """Every package-page link resolves independently of the PyPI page URL."""
    from urllib.parse import unquote, urlsplit

    from packaging.version import Version

    from open_data_products import __version__

    ref = "main" if Version(__version__).is_devrelease else f"v{__version__}"
    repo = "/Open-Data-Product-Initiative/odp-agent-sdk"
    targets = re.findall(r"\]\(([^)]+)\)", README.read_text(encoding="utf-8"))
    assert targets
    for target in targets:
        url = urlsplit(target)
        assert url.scheme == "https" and url.netloc, target
        if url.hostname != "github.com":
            continue
        assert "/Open-Data-Product-Initiative/odps-python" not in url.path
        if url.path.startswith((repo + "/blob/", repo + "/tree/")):
            _, revision, path = url.path[len(repo) + 1 :].split("/", 2)
            assert revision == ref, target
            assert (REPO_ROOT / unquote(path)).exists(), target


def test_package_metadata_includes_mcp_package() -> None:
    content = PYPROJECT.read_text(encoding="utf-8")

    assert '"open_data_products.mcp",' in content


def test_package_metadata_includes_interoperability_helpers() -> None:
    """DCAT and DPROD package imports require the internal interop package."""
    content = PYPROJECT.read_text(encoding="utf-8")

    assert '"open_data_products._interop",' in content


def test_explicit_package_data_does_not_trigger_implicit_discovery() -> None:
    """Data-only directories remain package data, not namespace packages."""
    metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))

    assert metadata["tool"]["setuptools"]["include-package-data"] is False


def test_package_metadata_includes_portfolio_icon_assets() -> None:
    content = PYPROJECT.read_text(encoding="utf-8")

    assert '"data/portfolio/*.png"' in content


def test_console_scripts_preserve_unified_and_legacy_entry_points() -> None:
    metadata = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))

    assert metadata["project"]["scripts"] == {
        "open-data-products": "open_data_products.cli:main",
        "open-data-products-odpg-generate": (
            "open_data_products.odpg.cli:generate_main"
        ),
    }


def test_development_notes_document_refactor_compatibility_posture() -> None:
    content = DEVELOPMENT_DOC.read_text(encoding="utf-8")

    assert "Refactor Compatibility Posture" in content
    assert "open-data-products" in content
    assert "open-data-products-odpg-generate" in content
    assert "Do not remove compatibility wrappers" in content


def test_docs_are_grouped_with_readme_at_top() -> None:
    top_level_markdown = sorted(path.name for path in DOCS_DIR.glob("*.md"))

    assert top_level_markdown == ["README.md"]
    for dirname in ("user", "development", "planning", "reports"):
        assert (DOCS_DIR / dirname).is_dir()


def test_markdown_links_point_to_existing_repo_files() -> None:
    markdown_link = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    missing = []

    for path in [README, *DOCS_DIR.rglob("*.md")]:
        for match in markdown_link.finditer(path.read_text(encoding="utf-8")):
            target = match.group(1).split("#", 1)[0]
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            target_path = (path.parent / target).resolve()
            if not target_path.exists():
                missing.append(f"{path.relative_to(REPO_ROOT)} -> {target}")

    assert missing == []


def test_source_distribution_uses_positive_artifact_includes() -> None:
    content = MANIFEST.read_text(encoding="utf-8")

    for expected in (
        "include README.md",
        "include pyproject.toml",
        "include llms.txt",
        "recursive-include docs *.md",
        "recursive-include examples *.py *.json *.yaml *.html *.md *.graphml",
        "recursive-include images *.png",
        "recursive-include skills */SKILL.md",
        "recursive-exclude tests *",
    ):
        assert expected in content

    for excluded in ("prune .github", "prune scripts", "prune tests"):
        assert excluded not in content
