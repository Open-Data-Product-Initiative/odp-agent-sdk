"""Exercise installed examples and check their task-specific results."""

import glob
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil

import pytest

from open_data_products.cli import main

SKILLS = Path(__file__).resolve().parents[1] / "skills"
CASES = [
    (
        "fingerprint-product-definition",
        "sha256",
        None,
    ),
    ("explain-product-definition", "product.name", "Confirmed Orders"),
    ("list-catalog-references", "1.ref", "customer_product.yaml"),
    ("summarize-catalog-inventory", "productReferenceCount", 1),
    ("find-catalog-modeling-guidance", "matches.0.id", "Catalog"),
    ("extract-contract-schema", "models.0.fields.0.name", "order_id"),
    ("locate-product-contracts", "references.0.format", "ODCS"),
    ("draft-product-from-contract", "valid", True),
    ("audit-product-definition", "passed", False),
    ("report-product-contract", "passed", False),
    ("check-product-contract-alignment", "passed", False),
    ("validate-dprod-exchange", "conforms", True),
    ("draft-product-from-dprod", "validation.valid", True),
    ("trace-graph-neighborhood", "start", "UC-AVIATION-001"),
    ("prepare-graph-context", "focusNode.id", "UC-AVIATION-001"),
    ("convert-graphml-to-odpg", "edges", 1),
    ("summarize-vocabulary", "valid", True),
    ("search-vocabulary-terms", "matches.0.id", "Policy"),
    ("resolve-vocabulary-alias", "match.id", "DataProduct"),
    ("check-vocabulary-relationship", "compatible", True),
    ("explain-vocabulary-term", "id", "DataProduct"),
    ("inspect-vocabulary-profile", "profile.id", "ODPV-DCAT-3"),
    ("map-term-to-dcat", "0.mappingId", "dataset"),
    ("check-knowledge-bundle", "valid", True),
    ("summarize-knowledge-bundle", "concept_count", 1),
    ("prepare-knowledge-sources", "written.0", "source-docs/orders.md"),
    ("export-catalog-knowledge", "output", "knowledge-export"),
    ("check-recipe-definition", "valid", True),
    ("find-recipe-starter", "source", "starters"),
    ("initialize-catalog-workspace", "starter.id", "RCP-SDK-FRAGMENTS-CATALOG"),
    ("business-brief-to-reviewed-product", "kind", "OpenDataProduct"),
    ("contract-to-product-review-pack", "references.0.format", "ODCS"),
    ("graph-impact-review", "focusNode.id", "DP-AVIATION-001"),
    ("catalog-to-knowledge-handoff", "concept_count", 2),
    ("review-dprod-to-odps-exchange", "product.name", "Air quality product"),
]
CONTRACT_CHECKS = {
    "audit-product-definition",
    "report-product-contract",
    "check-product-contract-alignment",
}


@pytest.mark.parametrize(("skill", "field", "expected"), CASES)
def test_documented_operation(skill, field, expected, tmp_path, monkeypatch, capsys):
    if skill in CONTRACT_CHECKS:
        pytest.importorskip("datacontract")
    if skill == "draft-product-from-contract":
        pytest.importorskip("odp_data_contract")
    if skill == "business-brief-to-reviewed-product" and not os.getenv(
        "ODP_TEST_LOCAL_OLLAMA"
    ):
        pytest.skip("Set ODP_TEST_LOCAL_OLLAMA to exercise the local model example")

    folder = tmp_path / "installed skills" / skill
    shutil.copytree(SKILLS / skill, folder)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    example = (
        (folder / "SKILL.md").read_text(encoding="utf-8").split("## Example\n", 1)[1]
    )
    script = example.split("```sh\n", 1)[1].split("\n```", 1)[0]
    for line in script.splitlines():
        executable, *words = shlex.split(line)
        assert executable == "open-data-products"
        args = []
        for word in words:
            arg = word.replace("$SKILL_DIR", str(folder))
            if glob.has_magic(arg):
                matches = glob.glob(arg)
                assert len(matches) == 1
                args.extend(matches)
            else:
                args.append(arg)
        result = main(args)
        out = capsys.readouterr()
        assert result == (1 if skill in CONTRACT_CHECKS else 0), (out.out, out.err)
        payload = json.loads(out.out)

    if skill in CONTRACT_CHECKS:
        assert payload["product_valid"] and payload["contract_valid"]
        assert "ODPS_SCHEMA_NOT_FOUND" in json.dumps(payload)
    for part in field.split("."):
        payload = payload[int(part) if part.isdigit() else part]
    if skill == "fingerprint-product-definition":
        expected = hashlib.sha256(
            (folder / "examples/product.yaml").read_bytes()
        ).hexdigest()
    elif skill == "prepare-knowledge-sources":
        payload = Path(payload).as_posix()
    assert payload == expected
