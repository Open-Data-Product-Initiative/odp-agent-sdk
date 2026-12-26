"""Regression tests for product command status, reporting and safety."""

import json
from types import SimpleNamespace

import pytest

from open_data_products.cli import main


@pytest.mark.parametrize("valid", [False, True])
@pytest.mark.parametrize("structured", [False, True])
def test_wrap_dcat_reports_each_result_and_fails_if_any_invalid(
    monkeypatch, capsys, tmp_path, valid, structured
):
    from open_data_products import dcat

    def make_result(resource):
        ok = valid or resource == "first"
        return SimpleNamespace(
            output=resource + ".yaml",
            warnings=["Review mapping"],
            validation=SimpleNamespace(
                valid=ok, errors=[] if ok else ["Missing owner"]
            ),
            to_dict=lambda: {"valid": ok, "output": resource + ".yaml"},
        )

    calls = []

    def batch(source, resources, output, **kwargs):
        calls.append((source, resources, output, kwargs))
        return [make_result(resource) for resource in resources]

    monkeypatch.setattr(dcat, "wrap_dcat_resources", batch)
    args = [
        "product",
        "wrap-dcat",
        "--input",
        "catalog.ttl",
        "--resource",
        "first",
        "--resource",
        "second",
        "--output",
        str(tmp_path),
    ]
    if structured:
        args.append("--json")
    assert main(args) == (0 if valid else 1)
    out = capsys.readouterr().out
    if structured:
        assert [r["valid"] for r in json.loads(out)["results"]] == [True, valid]
    else:
        assert "first.yaml" in out and "second.yaml" in out and "Review mapping" in out
        if not valid:
            assert "ODPS_VALIDATION: Missing owner" in out
    assert calls[0][1] == ["first", "second"] and calls[0][3]["overwrite"] is False


@pytest.mark.parametrize("valid", [False, True])
def test_wrap_dprod_human_result_reports_validation_and_warnings(
    monkeypatch, capsys, tmp_path, valid
):
    from open_data_products import dprod

    monkeypatch.setattr(
        dprod,
        "wrap_dprod_resource",
        lambda *args, **kwargs: SimpleNamespace(
            output=tmp_path / "product.yaml",
            warnings=["Review mapping"],
            validation=SimpleNamespace(valid=valid),
        ),
    )
    assert main(
        [
            "product",
            "wrap-dprod",
            "--input",
            "source.ttl",
            "--resource",
            "urn:test",
            "--output",
            str(tmp_path / "product.yaml"),
        ]
    ) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert ("draft valid" if valid else "draft invalid") in out
    assert "Review mapping" in out


@pytest.mark.parametrize("valid", [False, True])
def test_export_dprod_human_returns_validation_status(
    monkeypatch, capsys, tmp_path, valid
):
    from open_data_products import dprod

    source = tmp_path / "source.yaml"
    source.write_text("product: {}\n")
    monkeypatch.setattr(
        dprod,
        "write_dprod_export",
        lambda *args, **kw: {
            "turtle_output": "export.ttl",
            "jsonld_output": "export.jsonld",
            "validation": {"conforms": valid},
        },
    )
    assert main(
        [
            "product",
            "export-dprod",
            "--input",
            str(source),
            "--output",
            str(tmp_path / "out"),
        ]
    ) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert "export.ttl" in out and "export.jsonld" in out


@pytest.mark.parametrize("valid", [False, True])
def test_wrap_contract_dry_run_reports_validation_without_creating_output(
    monkeypatch, capsys, tmp_path, valid
):
    from open_data_products import contracts

    calls = []
    result = SimpleNamespace(
        validation=SimpleNamespace(
            valid=valid, errors=[] if valid else ["Invalid product"]
        ),
        warnings=["Review ownership"],
        errors=["Contract incomplete"],
    )

    def wrap(*args, **kw):
        calls.append(kw)
        return result

    monkeypatch.setattr(contracts, "wrap_contract", wrap)
    output = tmp_path / "out.yaml"
    assert main(
        [
            "product",
            "wrap-contract",
            "--input",
            "contract.yaml",
            "--output",
            str(output),
            "--dry-run",
        ]
    ) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert (
        "(dry run)" in out
        and "Review ownership" in out
        and "Contract incomplete" in out
    )
    if not valid:
        assert "ODPS_VALIDATION: Invalid product" in out
    assert calls[0]["dry_run"] is True and not output.exists()


@pytest.mark.parametrize(
    "inputs",
    [
        [],
        ["positional.yaml", "--input", "other.yaml"],
        ["positional.yaml", "--example", "orders"],
        ["--input", "other.yaml", "--example", "orders"],
    ],
)
def test_wrap_contract_rejects_missing_or_conflicting_input_before_writes(
    monkeypatch, capsys, tmp_path, inputs
):
    from open_data_products import contracts

    monkeypatch.setattr(
        contracts, "wrap_contract", lambda *a, **kw: pytest.fail("unexpected write")
    )
    output = tmp_path / "out.yaml"
    assert (
        main(
            ["product", "wrap-contract"] + inputs + ["--output", str(output), "--json"]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["valid"] is False
    assert not output.exists()


@pytest.mark.parametrize(
    "product_valid,contract_valid",
    [(True, True), (False, True), (True, False), (False, False)],
)
def test_check_contract_human_reports_both_findings(
    monkeypatch, capsys, product_valid, contract_valid
):
    from open_data_products import cli_product, contracts

    finding = SimpleNamespace(code="CONTRACT_INVALID", message="Missing owner")
    monkeypatch.setattr(
        cli_product,
        "validate_document",
        lambda *a: SimpleNamespace(
            valid=product_valid,
            errors=["Invalid product"],
            to_dict=lambda: {"valid": product_valid},
        ),
    )
    monkeypatch.setattr(
        contracts,
        "validate_contract",
        lambda *a: SimpleNamespace(
            passed=contract_valid,
            findings=[finding],
            to_dict=lambda: {"passed": contract_valid},
        ),
    )
    assert main(["product", "check-contract", "product.yaml", "contract.yaml"]) == (
        0 if product_valid and contract_valid else 1
    )
    out = capsys.readouterr().out
    assert ("Product valid" if product_valid else "Product invalid") in out
    if not product_valid:
        assert "Invalid product" in out
    if not contract_valid:
        assert "CONTRACT_INVALID: Missing owner" in out


@pytest.mark.parametrize(
    "references", [[], [SimpleNamespace(pointer="/contract", href="contract.yaml")]]
)
def test_resolve_contracts_human_reports_empty_and_references(
    monkeypatch, capsys, references
):
    from open_data_products import contracts

    monkeypatch.setattr(contracts, "resolve_product_contracts", lambda *a: references)
    assert main(["product", "resolve-contracts", "product.yaml"]) == 0
    out = capsys.readouterr().out
    assert (
        "/contract -> contract.yaml"
        if references
        else "No Data Contract references found"
    ) in out


@pytest.mark.parametrize("passed", [False, True])
def test_contract_report_and_audit_surface_findings_and_live_test_status(
    monkeypatch, capsys, passed
):
    from open_data_products import contracts

    finding = SimpleNamespace(code="MISSING_OWNER", message="Owner is missing")
    report = SimpleNamespace(
        passed=passed,
        summary="Contract report",
        findings=[finding],
        to_dict=lambda: {"summary": "Contract report", "findings": []},
    )
    monkeypatch.setattr(
        contracts, "generate_product_contract_report", lambda *a: report
    )
    code = 0 if passed else 1
    assert main(["product", "contract-report", "product.yaml"]) == code
    assert "MISSING_OWNER: Owner is missing" in capsys.readouterr().out
    assert (
        main(["product", "audit", "product.yaml", "--run-contract-tests", "--json"])
        == code
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["live_contract_tests_requested"] is True
    assert payload["findings"][0]["code"] == "LIVE_TESTS_NOT_IMPLEMENTED"
    assert main(["product", "audit", "product.yaml", "--run-contract-tests"]) == code
    assert "live tests not run" in capsys.readouterr().out


@pytest.mark.parametrize(
    "exported,content",
    [(True, "schema text"), (True, {"type": "object"}), (False, None)],
)
def test_contract_export_human_reports_content_or_findings(
    monkeypatch, capsys, exported, content
):
    from open_data_products import contracts

    result = SimpleNamespace(
        exported=exported,
        content=content,
        findings=[SimpleNamespace(code="EXPORT_FAILED", message="Tool unavailable")],
    )
    monkeypatch.setattr(contracts, "export_contract", lambda *args: result)
    assert main(["product", "export-contract", "contract.yaml"]) == (
        0 if exported else 1
    )
    out = capsys.readouterr().out
    assert (
        "schema text"
        if isinstance(content, str)
        else '"object"' if content else "EXPORT_FAILED"
    ) in out


@pytest.mark.parametrize("valid", [False, True])
def test_dprod_validation_human_reports_conformance_and_violations(
    monkeypatch, capsys, valid
):
    from open_data_products import cli_interop

    result = SimpleNamespace(
        conforms=valid,
        parse_errors=[],
        violations=(
            []
            if valid
            else [SimpleNamespace(property_path="dct:title", message="Title required")]
        ),
    )
    monkeypatch.setattr(cli_interop, "validate_dprod", lambda source: result)
    assert main(["dprod-validate", "source.ttl"]) == (0 if valid else 1)
    out = capsys.readouterr().out
    assert f"SHACL conforms: {valid}" in out
    if not valid:
        assert "dct:title: Title required" in out


@pytest.mark.parametrize("format_name", ["dcat", "dprod"])
@pytest.mark.parametrize("structured", [False, True])
def test_portfolio_discovery_missing_input_reports_error(
    format_name, structured, tmp_path, capsys
):
    args = ["portfolio", "discover-" + format_name, str(tmp_path / "missing.ttl")]
    if structured:
        args.append("--json")
    assert main(args) == 1
    result = capsys.readouterr()
    if structured:
        assert json.loads(result.out)["spec"] == format_name
    else:
        assert result.err


def test_dcat_discovery_human_writes_requested_report(tmp_path, monkeypatch, capsys):
    from open_data_products import cli_interop

    report = SimpleNamespace(
        resources=[1, 2], relationships=[1], findings=[], to_dict=lambda: {}
    )
    monkeypatch.setattr(cli_interop, "discover_dcat_catalog", lambda source: report)
    monkeypatch.setattr(
        cli_interop, "render_dcat_catalog_html", lambda result: "<h1>Catalog</h1>"
    )
    output = tmp_path / "reports" / "catalog.html"
    assert (
        main(["portfolio", "discover-dcat", "catalog.ttl", "--output", str(output)])
        == 0
    )
    out = capsys.readouterr().out
    assert (
        "DCAT resources: 2" in out and "Relationships: 1" in out and str(output) in out
    )
    assert output.read_text() == "<h1>Catalog</h1>"


def test_dprod_discovery_human_reports_products_and_validation(monkeypatch, capsys):
    from open_data_products import cli_interop

    report = SimpleNamespace(
        products=[1, 2], validation=SimpleNamespace(conforms=False, parse_errors=[])
    )
    monkeypatch.setattr(cli_interop, "discover_dprod_catalog", lambda source: report)
    assert main(["portfolio", "discover-dprod", "products.ttl"]) == 0
    out = capsys.readouterr().out
    assert "DPROD products: 2" in out and "SHACL conforms: False" in out


@pytest.mark.parametrize("structured", [False, True])
def test_dprod_discovery_reports_malformed_rdf_as_failure(tmp_path, capsys, structured):
    source = tmp_path / "broken.ttl"
    source.write_text("@prefix this is not valid RDF\n")
    args = ["portfolio", "discover-dprod", str(source)] + (
        ["--json"] if structured else []
    )
    assert main(args) == 1
    result = capsys.readouterr()
    if structured:
        assert json.loads(result.out)["validation"]["parse_errors"]
    else:
        assert "Parse error:" in result.out


def test_dprod_validate_human_explains_parse_failure(tmp_path, capsys):
    source = tmp_path / "bad.ttl"
    source.write_text("@prefix invalid RDF\n")
    assert main(["dprod-validate", str(source)]) == 1
    out = capsys.readouterr().out
    assert "SHACL conforms: False" in out and "Parse error:" in out
