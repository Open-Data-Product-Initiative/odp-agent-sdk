"""Run the commands printed in the SDK skill cards from installed folder copies."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ASSESS = "assess-dcat-catalog"
DRAFT = "draft-odps-from-dcat"
RESOURCE = "https://fixtures.example.test/datasets/air-quality"


@pytest.fixture
def example(tmp_path):
    """Copy the package, resolve SKILL_DIR and execute its documented example."""
    scratch = tmp_path / "customer workspace"
    scratch.mkdir()

    def run(skill, replace=None, expected=0):
        folder = tmp_path / ".agents" / "skills" / skill
        if not folder.exists():
            shutil.copytree(ROOT / "skills" / skill, folder)
        text = (folder / "SKILL.md").read_text()
        command = (
            text.split("## Example\n", 1)[1].split("```sh\n", 1)[1].split("\n```", 1)[0]
        )
        words = shlex.split(command)
        assert words.pop(0) == "open-data-products"
        args = [word.replace("$SKILL_DIR", str(folder)) for word in words]
        if replace:
            args = replace(args)
        executable = os.environ.get("ODP_SKILL_TEST_CLI")
        env = os.environ.copy()
        if executable:
            env.pop("PYTHONPATH", None)
            prefix = [executable]
            version = subprocess.check_output(
                prefix + ["--version"], cwd=scratch, env=env, text=True
            )
            assert version.strip() == "open-data-products 0.9.0"
        else:
            prefix = [sys.executable, "-m", "open_data_products.cli"]
            env["PYTHONPATH"] = str(ROOT)
        result = subprocess.run(
            prefix + args, cwd=scratch, env=env, capture_output=True, text=True
        )
        assert result.returncode == expected, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    return run, scratch


def test_dcat_collection_handoff(example):
    run, scratch = example
    assert (ROOT / "skills" / ASSESS / "examples/air-quality.ttl").read_bytes() == (
        ROOT / "skills" / DRAFT / "examples/air-quality.ttl"
    ).read_bytes()
    result = run(ASSESS)
    assert [
        r["id"] for r in result["resources"] if r["resource_type"] == "Dataset"
    ] == [RESOURCE]
    assert len(result["resources"]) == 2
    assert any(
        link["kind"] == "catalog-dataset" and link["target"] == RESOURCE
        for link in result["relationships"]
    )
    assert (scratch / "inventory.html").is_file()
    failed = run(
        DRAFT,
        lambda args: [v.replace(RESOURCE, RESOURCE + "-unknown") for v in args],
        expected=1,
    )
    assert failed["error"] and not (scratch / "air-quality.yaml").exists()
    draft = run(DRAFT)["results"][0]
    assert draft["resource_id"] == RESOURCE
    assert draft["validation"]["valid"] and draft["validation"]["version"] == "4.2"
    doc = yaml.safe_load((scratch / "air-quality.yaml").read_text())
    details = doc["product"]["details"]["en"]
    assert (details["status"], details["visibility"]) == ("draft", "private")
    assert "approved product owner" in draft["missing_business_information"]


def test_governance_questions(example):
    run, scratch = example
    assert set(run("find-graph-governance-gaps")["analysis"]["ungovernedAssets"]) == {
        "DP-AVIATION-002",
        "API-AVIATION-001",
        "AGENT-AVIATION-001",
    }
    assert not list(scratch.glob("*.yaml"))


def test_browsable_catalog(example):
    run, scratch = example
    result = run("assemble-odpc-catalog")
    assert (
        result["valid"]
        and result["useCaseCount"] == result["productReferenceCount"] == 1
    )
    assert "Customer Analytics Product" in (scratch / "catalogue.html").read_text()
    assert yaml.safe_load((scratch / "catalogue.yaml").read_text())["catalog"][
        "useCases"
    ]


def test_reduced_evidence(example):
    run, _ = example
    result = run("inspect-portfolio-intake")
    assert result["llmCallCount"] == 0 and result["sourceCounts"]["objectives"] == 1
    assert result["sourceBudget"]["omittedChunkCount"] > 0


def test_recipe_planning_and_missing_input(example):
    run, scratch = example
    skill = "preview-odpr-recipe"
    result = run(skill)
    assert result["canRun"] and result["dryRun"] == {
        "writes": False,
        "providerCalls": False,
    }
    assert result["steps"][0]["classification"] == "deterministic"
    assert result["plannedReads"][0]["exists"]
    installed = scratch.parent / ".agents/skills" / skill
    (installed / "examples/workspace/odpc/catalog.yaml").unlink()
    second = run(skill)
    assert second["plannedReads"][0]["exists"] is False
    assert second["dryRun"] == result["dryRun"]
