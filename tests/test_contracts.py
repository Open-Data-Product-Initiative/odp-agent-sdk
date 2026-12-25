"""Tests for optional Data Contract integration."""

from pathlib import Path
from types import SimpleNamespace
from typing import Dict
from urllib.error import URLError

import pytest

from open_data_products.cli import main
from open_data_products.contracts import validate_contract
from open_data_products.contracts.models import (
    ContractExportResult,
    ContractToolAvailability,
    ContractValidationResult,
    Finding,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ODPS_PRODUCT = (
    REPO_ROOT / "examples" / "apps" / "pricing_402_builder" / "priced_product.yaml"
)


def test_load_contract_preserves_local_source_and_resolved_uri(tmp_path: Path) -> None:
    from open_data_products.contracts import load_contract

    contract_path = tmp_path / "orders contract.yaml"
    contract_path.write_text("id: orders-contract\n", encoding="utf-8")

    contract = load_contract(str(contract_path))

    assert contract.source == str(contract_path)
    assert contract.resolved_uri == contract_path.resolve().as_uri()


def test_load_contract_reads_percent_encoded_file_uri(tmp_path: Path) -> None:
    from open_data_products.contracts import load_contract

    contract_path = tmp_path / "orders contract.yaml"
    contract_path.write_text("id: orders-contract\n", encoding="utf-8")

    contract = load_contract(contract_path.resolve().as_uri())

    assert contract.document == {"id": "orders-contract"}
    assert contract.source == contract_path.resolve().as_uri()
    assert contract.resolved_uri == contract_path.resolve().as_uri()


def test_load_contract_reads_http_mapping_with_bounded_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            assert size > 0
            return b'{"id": "orders-contract"}'

        def geturl(self) -> str:
            return "https://contracts.example.test/orders.json"

    def fake_urlopen(url: str, timeout: float, context: object) -> Response:
        assert url == "https://contracts.example.test/orders.json"
        assert timeout > 0
        assert timeout < 60
        return Response()

    monkeypatch.setattr(loader, "urlopen", fake_urlopen)

    contract = load_contract("https://contracts.example.test/orders.json")

    assert contract.document == {"id": "orders-contract"}
    assert contract.source == "https://contracts.example.test/orders.json"
    assert contract.resolved_uri == "https://contracts.example.test/orders.json"


def test_load_contract_http_uses_certifi_trust_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the SDK CA bundle for HTTPS contract retrieval."""
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    context = object()
    captured: Dict[str, object] = {}

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            return b"id: orders-contract\n"

        def geturl(self) -> str:
            return "https://contracts.example.test/orders.yaml"

    def fake_context(*, cafile: str) -> object:
        captured["cafile"] = cafile
        return context

    def fake_urlopen(url: str, timeout: float, context: object = None) -> Response:
        captured["context"] = context
        return Response()

    monkeypatch.setattr(
        loader,
        "certifi",
        SimpleNamespace(where=lambda: "/tmp/certifi.pem"),
        raising=False,
    )
    monkeypatch.setattr(
        loader,
        "ssl",
        SimpleNamespace(create_default_context=fake_context),
        raising=False,
    )
    monkeypatch.setattr(loader, "urlopen", fake_urlopen)

    load_contract("https://contracts.example.test/orders.yaml")

    assert captured == {"cafile": "/tmp/certifi.pem", "context": context}


def test_load_contract_does_not_expose_url_credentials_in_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            return b"id: orders-contract\n"

        def geturl(self) -> str:
            return "https://user:secret@contracts.example.test/orders.yaml"

    monkeypatch.setattr(loader, "urlopen", lambda url, timeout, context: Response())

    with pytest.raises(ValueError, match="Credential-bearing Data Contract URL"):
        load_contract("https://user:secret@contracts.example.test/orders.yaml")


def test_load_contract_rejects_non_http_redirect_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            return b"id: orders-contract\n"

        def geturl(self) -> str:
            return "ftp://contracts.example.test/orders.yaml"

    monkeypatch.setattr(loader, "urlopen", lambda url, timeout, context: Response())

    with pytest.raises(ValueError, match="Could not load remote Data Contract"):
        load_contract("https://contracts.example.test/orders.yaml")


def test_load_contract_rejects_credential_bearing_query_parameters() -> None:
    from open_data_products.contracts import load_contract

    for query in (
        "access_token=secret",
        "accessToken=secret",
        "clientSecret=secret",
        "Authorization=Bearer",
        "foo=1;accessToken=secret",
        "sig=secret",
        "jwt=secret",
    ):
        with pytest.raises(ValueError, match="Credential-bearing Data Contract URL"):
            load_contract(f"https://contracts.example.test/orders.yaml?{query}")


def test_load_contract_rejects_empty_uri_query_or_fragment(tmp_path: Path) -> None:
    """Opaque URI delimiters cannot enter contract location results."""
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    contract = tmp_path / "orders.yaml"
    contract.write_text("id: orders\n", encoding="utf-8")

    for suffix in ("?", "#"):
        with pytest.raises(ValueError, match="query parameters and fragments"):
            load_contract(contract.as_uri() + suffix)
        with pytest.raises(ValueError, match="query parameters and fragments"):
            loader._safe_http_uri("https://contracts.example.test/orders.yaml" + suffix)


def test_load_contract_rejects_unsupported_uri_scheme() -> None:
    from open_data_products.contracts import load_contract

    with pytest.raises(ValueError, match="Unsupported Data Contract URI scheme: s3"):
        load_contract("s3://contracts/orders.yaml")


def test_load_contract_bounds_http_response_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int) -> bytes:
            return b"x" * size

        def geturl(self) -> str:
            return "https://contracts.example.test/orders.yaml"

    monkeypatch.setattr(
        loader,
        "urlopen",
        lambda url, timeout, context: Response(),
    )

    with pytest.raises(ValueError, match="maximum size"):
        load_contract("https://contracts.example.test/orders.yaml")


def test_load_contract_does_not_expose_url_credentials_in_network_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import load_contract
    from open_data_products.contracts import loader

    def fail(url: str, timeout: float) -> None:
        raise URLError("network failure")

    monkeypatch.setattr(loader, "urlopen", fail)

    with pytest.raises(ValueError) as error:
        load_contract("https://user:secret@contracts.example.test/orders.yaml")

    assert "user" not in str(error.value)
    assert "secret" not in str(error.value)


def test_validate_contract_returns_install_hint_when_dependency_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import datacontract_cli_adapter

    monkeypatch.setattr(
        datacontract_cli_adapter,
        "detect_datacontract_cli",
        lambda: ContractToolAvailability(python_package=False),
    )

    result = validate_contract("contract.yaml")

    assert result.passed is False
    assert result.tool == "datacontract-cli"
    assert result.findings[0].code == "DATACONTRACT_CLI_NOT_INSTALLED"
    assert "open-data-products[contracts]" in result.findings[0].message


def test_validate_contract_normalizes_valid_python_api_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import datacontract_cli_adapter

    monkeypatch.setattr(
        datacontract_cli_adapter,
        "detect_datacontract_cli",
        lambda: ContractToolAvailability(
            python_package=True,
            tool_version="0.12.3",
        ),
    )
    monkeypatch.setattr(
        datacontract_cli_adapter,
        "_validate_with_python_api",
        lambda path, version: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            tool_version=version,
            contract_format="yaml",
        ),
    )

    result = validate_contract("valid.contract.yaml")

    assert result.passed is True
    assert result.tool_version == "0.12.3"
    assert result.contract_format == "yaml"
    assert result.findings == []


def test_validate_contract_normalizes_invalid_python_api_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import datacontract_cli_adapter

    monkeypatch.setattr(
        datacontract_cli_adapter,
        "detect_datacontract_cli",
        lambda: ContractToolAvailability(python_package=True),
    )
    monkeypatch.setattr(
        datacontract_cli_adapter,
        "_validate_with_python_api",
        lambda path, version: ContractValidationResult(
            passed=False,
            tool="datacontract-cli",
            tool_version=version,
            contract_format="yaml",
            findings=[
                Finding(
                    code="DATACONTRACT_VALIDATION_FAILED",
                    message="model name is required",
                    severity="error",
                    path="/models/0/name",
                )
            ],
        ),
    )

    result = validate_contract("invalid.contract.yaml")

    assert result.passed is False
    assert result.findings[0].code == "DATACONTRACT_VALIDATION_FAILED"
    assert result.findings[0].path == "/models/0/name"


def test_summarize_contract_counts_models_fields_and_servers(tmp_path: Path) -> None:
    from open_data_products.contracts import summarize_contract

    contract = tmp_path / "orders.contract.yaml"
    contract.write_text(
        """
id: orders-contract
info:
  title: Orders Contract
  version: 1.0.0
servers:
  production:
    type: s3
models:
  orders:
    fields:
      order_id:
        type: string
      amount:
        type: number
""",
        encoding="utf-8",
    )

    summary = summarize_contract(str(contract))

    assert summary.contract_id == "orders-contract"
    assert summary.name == "Orders Contract"
    assert summary.model_count == 1
    assert summary.field_count == 2
    assert summary.server_count == 1


def test_extract_contract_schema_normalizes_models_and_fields(tmp_path: Path) -> None:
    from open_data_products.contracts import extract_contract_schema

    contract = tmp_path / "orders.contract.yaml"
    contract.write_text(
        """
models:
  orders:
    description: Order facts
    fields:
      order_id:
        type: string
        required: true
        description: Stable order id
      amount:
        type: number
        nullable: true
""",
        encoding="utf-8",
    )

    schema = extract_contract_schema(str(contract))

    assert schema.model_count == 1
    assert schema.field_count == 2
    assert schema.models[0].name == "orders"
    assert schema.models[0].fields[0].name == "order_id"
    assert schema.models[0].fields[0].required is True
    assert schema.models[0].fields[1].required is False


def test_extract_contract_schema_reports_empty_models(tmp_path: Path) -> None:
    from open_data_products.contracts import extract_contract_schema

    contract = tmp_path / "empty.contract.yaml"
    contract.write_text("id: empty-contract\n", encoding="utf-8")

    schema = extract_contract_schema(str(contract))

    assert schema.model_count == 0
    assert schema.findings[0].code == "CONTRACT_SCHEMA_EMPTY"


def test_odcs_31_schema_is_counted_and_extracted(tmp_path: Path) -> None:
    from open_data_products.contracts import extract_contract_schema, summarize_contract

    contract = tmp_path / "holdings.yaml"
    contract.write_text(
        """apiVersion: v3.1.0
kind: DataContract
schema:
  - name: holdings
    properties:
      - name: holding_id
        logicalType: string
        required: true
      - name: customer_id
        logicalType: string
""",
        encoding="utf-8",
    )
    summary = summarize_contract(str(contract))
    schema = extract_contract_schema(str(contract))
    assert (summary.model_count, summary.field_count) == (1, 2)
    assert (schema.model_count, schema.field_count) == (1, 2)
    assert schema.models[0].fields[0].type == "string"
    assert schema.models[0].fields[0].required is True


def test_export_contract_returns_install_hint_when_dependency_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import export_contract
    from open_data_products.contracts import datacontract_cli_adapter

    monkeypatch.setattr(
        datacontract_cli_adapter,
        "detect_datacontract_cli",
        lambda: ContractToolAvailability(python_package=False),
    )

    result = export_contract("contract.yaml", "jsonschema")

    assert result.exported is False
    assert result.format == "jsonschema"
    assert result.findings[0].code == "DATACONTRACT_CLI_NOT_INSTALLED"


def test_export_contract_normalizes_python_api_json_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from open_data_products.contracts import export_contract
    from open_data_products.contracts import datacontract_cli_adapter

    monkeypatch.setattr(
        datacontract_cli_adapter,
        "detect_datacontract_cli",
        lambda: ContractToolAvailability(
            python_package=True,
            tool_version="0.12.3",
        ),
    )
    monkeypatch.setattr(
        datacontract_cli_adapter,
        "_export_with_python_api",
        lambda path, format, version: ContractExportResult(
            exported=True,
            format=format,
            content={"type": "object"},
            tool_version=version,
        ),
    )

    result = export_contract("contract.yaml", "jsonschema")

    assert result.exported is True
    assert result.content == {"type": "object"}
    assert result.tool_version == "0.12.3"


def test_resolve_product_contracts_finds_extension_reference(tmp_path: Path) -> None:
    from open_data_products.contracts import resolve_product_contracts

    product = tmp_path / "product.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Contracted Product
  productID: contracted-product
  visibility: public
  status: production
  type: dataset
extensions:
  dataContract:
    href: ./contracts/orders.contract.yaml
    format: datacontract-cli
""",
        encoding="utf-8",
    )

    references = resolve_product_contracts(str(product))

    assert len(references) == 1
    assert references[0].href == "./contracts/orders.contract.yaml"
    assert references[0].format == "datacontract-cli"


def test_resolve_product_contracts_finds_native_odps_contract_ref(
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import resolve_product_contracts

    product = tmp_path / "product.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.1/schema/odps.json
version: '4.1'
product:
  details:
    en:
      name: Contracted Product
      productID: contracted-product
      visibility: public
      status: production
      type: dataset
  contract:
    type: DCS
    "$ref": ./contracts/orders.contract.yaml
""",
        encoding="utf-8",
    )

    references = resolve_product_contracts(str(product))

    assert len(references) == 1
    assert references[0].href == "./contracts/orders.contract.yaml"
    assert references[0].format == "DCS"


def test_resolve_product_contracts_finds_native_odps_contract_url(
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import resolve_product_contracts

    product = tmp_path / "product.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.1/schema/odps.json
version: '4.1'
product:
  details:
    en:
      name: Contracted Product
      productID: contracted-product
      visibility: public
      status: production
      type: dataset
  contract:
    type: ODCS
    contractURL: https://example.com/contracts/orders.yaml
""",
        encoding="utf-8",
    )

    references = resolve_product_contracts(str(product))

    assert len(references) == 1
    assert references[0].href == "https://example.com/contracts/orders.yaml"
    assert references[0].format == "ODCS"


def test_product_contract_report_uses_inline_odps_contract_spec(
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import generate_product_contract_report

    product = tmp_path / "product.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Orders
  productID: orders
  visibility: public
  status: production
  type: dataset
  datasets:
    orders:
      fields:
        order_id:
          type: string
  contract:
    type: DCS
    spec:
      name: Orders
      models:
        orders:
          fields:
            order_id:
              type: string
              required: true
""",
        encoding="utf-8",
    )

    report = generate_product_contract_report(str(product))

    assert report.passed is True
    assert report.references[0].inline_spec is not None
    assert report.validations[0].tool == "open-data-products"
    assert report.summaries[0].name == "Orders"
    assert report.alignments[0].passed is True


def test_generate_product_contract_report_uses_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import generate_product_contract_report
    import open_data_products.contracts.alignment as alignment
    import open_data_products.contracts.product as product_contracts

    contract = tmp_path / "orders.contract.yaml"
    contract.write_text(
        """
id: orders-contract
models:
  orders:
    fields:
      order_id:
        type: string
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        product_contracts,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )
    monkeypatch.setattr(
        alignment,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )

    report = generate_product_contract_report(ODPS_PRODUCT, str(contract))

    assert report.passed is False
    assert any(f.code == "ODPS_SCHEMA_NOT_FOUND" for f in report.alignments[0].findings)
    assert report.product_valid is True
    assert report.contract_count == 1
    assert report.contract_tests_run is False
    assert report.summaries[0].contract_id == "orders-contract"


def test_product_check_contract_cli_json_success(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import open_data_products.contracts

    monkeypatch.setattr(
        open_data_products.contracts,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            tool_version="0.12.3",
            contract_format="yaml",
        ),
    )

    exit_code = main(
        [
            "product",
            "check-contract",
            str(ODPS_PRODUCT),
            "orders.contract.yaml",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["passed"] is True
    assert payload["product"]["valid"] is True
    assert payload["contract"]["passed"] is True


def test_product_resolve_contracts_cli_json(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import json

    product = tmp_path / "product.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Contracted Product
  productID: contracted-product
  visibility: public
  status: production
  type: dataset
extensions:
  dataContract:
    href: ./orders.contract.yaml
""",
        encoding="utf-8",
    )

    exit_code = main(["product", "resolve-contracts", str(product), "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["references"][0]["href"] == "./orders.contract.yaml"


def test_product_contract_report_cli_json(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import json
    import open_data_products.contracts.alignment as alignment
    import open_data_products.contracts.product as product_contracts

    contract = tmp_path / "orders.contract.yaml"
    contract.write_text(
        """
id: orders-contract
models:
  orders:
    fields:
      order_id:
        type: string
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        product_contracts,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )
    monkeypatch.setattr(
        alignment,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )

    exit_code = main(
        [
            "product",
            "contract-report",
            str(ODPS_PRODUCT),
            str(contract),
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 1
    assert payload["contract_count"] == 1
    assert payload["alignments"][0]["passed"] is False
    assert payload["summaries"][0]["contract_id"] == "orders-contract"


def test_check_product_contract_alignment_passes_for_matching_schema(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import check_product_contract_alignment
    import open_data_products.contracts.alignment as alignment

    product = tmp_path / "product.yaml"
    contract = tmp_path / "orders.contract.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Orders
  productID: orders
  visibility: public
  status: production
  type: dataset
  datasets:
    orders:
      fields:
        order_id:
          type: string
        amount:
          type: number
""",
        encoding="utf-8",
    )
    contract.write_text(
        """
name: Orders
models:
  orders:
    fields:
      order_id:
        type: string
        required: true
      amount:
        type: number
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        alignment,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )

    result = check_product_contract_alignment(str(product), str(contract))

    assert result.passed is True
    assert result.findings == []


def test_check_product_contract_alignment_finds_missing_required_field(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from open_data_products.contracts import check_product_contract_alignment
    import open_data_products.contracts.alignment as alignment

    product = tmp_path / "product.yaml"
    contract = tmp_path / "orders.contract.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Orders
  productID: orders
  visibility: public
  status: production
  type: dataset
  datasets:
    orders:
      fields:
        order_id:
          type: string
""",
        encoding="utf-8",
    )
    contract.write_text(
        """
name: Orders
models:
  orders:
    fields:
      order_id:
        type: string
        required: true
      amount:
        type: number
        required: true
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        alignment,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )

    result = check_product_contract_alignment(str(product), str(contract))

    assert result.passed is False
    assert result.findings[0].code == "REQUIRED_FIELD_MISSING_IN_ODPS"
    assert result.findings[0].severity == "error"


def test_product_align_contract_cli_json(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import json
    import open_data_products.contracts.alignment as alignment

    product = tmp_path / "product.yaml"
    contract = tmp_path / "orders.contract.yaml"
    product.write_text(
        """
schema: https://opendataproducts.org/v4.0/schema/odps.json
version: '4.0'
product:
  name: Orders
  productID: orders
  visibility: public
  status: production
  type: dataset
  datasets:
    orders:
      fields:
        order_id:
          type: string
""",
        encoding="utf-8",
    )
    contract.write_text(
        """
name: Orders
models:
  orders:
    fields:
      order_id:
        type: string
        required: true
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        alignment,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=True,
            tool="datacontract-cli",
            contract_format="yaml",
        ),
    )

    exit_code = main(
        ["product", "align-contract", str(product), str(contract), "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["passed"] is True
    assert payload["contract_tests_run"] is False


def test_product_contract_schema_cli_json(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import json

    contract = tmp_path / "orders.contract.yaml"
    contract.write_text(
        """
models:
  orders:
    fields:
      order_id:
        type: string
        required: true
""",
        encoding="utf-8",
    )

    exit_code = main(["product", "contract-schema", str(contract), "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["model_count"] == 1
    assert payload["field_count"] == 1
    assert payload["models"][0]["fields"][0]["required"] is True


def test_product_export_contract_cli_json(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import open_data_products.contracts

    monkeypatch.setattr(
        open_data_products.contracts,
        "export_contract",
        lambda contract, format: ContractExportResult(
            exported=True,
            format=format,
            content={"type": "object"},
        ),
    )

    exit_code = main(
        [
            "product",
            "export-contract",
            "orders.contract.yaml",
            "--format",
            "jsonschema",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["exported"] is True
    assert payload["content"] == {"type": "object"}


def test_product_check_contract_cli_json_failure(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import open_data_products.contracts

    monkeypatch.setattr(
        open_data_products.contracts,
        "validate_contract",
        lambda contract: ContractValidationResult(
            passed=False,
            tool="datacontract-cli",
            findings=[
                Finding(
                    code="DATACONTRACT_VALIDATION_FAILED",
                    message="invalid contract",
                    severity="error",
                )
            ],
        ),
    )

    exit_code = main(
        [
            "product",
            "check-contract",
            str(ODPS_PRODUCT),
            "orders.contract.yaml",
            "--json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 1
    assert payload["passed"] is False
    assert payload["contract"]["findings"][0]["message"] == "invalid contract"


def test_datacontract_passed_checks_are_not_reported_as_errors():
    from enum import Enum
    from types import SimpleNamespace
    from open_data_products.contracts.datacontract_cli_adapter import _findings_from_run

    class Result(Enum):
        passed = "passed"
        failed = "failed"

    passed = SimpleNamespace(result=Result.passed, name="Contract is valid")
    failed = SimpleNamespace(result=Result.failed, name="Missing property")
    assert _findings_from_run(SimpleNamespace(checks=[passed])) == []
    findings = _findings_from_run(SimpleNamespace(checks=[passed, failed]))
    assert len(findings) == 1 and findings[0].severity == "error"
    assert "Missing property" in findings[0].message


def test_unknown_datacontract_status_does_not_pass():
    from types import SimpleNamespace
    from open_data_products.contracts.datacontract_cli_adapter import _run_passed

    assert _run_passed(SimpleNamespace(checks=[])) is False
    assert _run_passed(SimpleNamespace(passed="false")) is False


def test_export_adapter_accepts_engine_format_argument(monkeypatch):
    import sys
    from open_data_products.contracts import datacontract_cli_adapter as adapter

    class Engine:
        def __init__(self, data_contract_file):
            assert data_contract_file == "orders.yaml"

        def export(self, export_format):
            assert export_format == "jsonschema"
            return '{"properties":{"order_id":{}}}'

    monkeypatch.setitem(
        sys.modules, "datacontract.data_contract", SimpleNamespace(DataContract=Engine)
    )
    result = adapter._export_with_python_api("orders.yaml", "jsonschema", "1.3.1")
    assert result.exported
    calls = []

    def run(args):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="{}", stderr="")

    monkeypatch.setattr(adapter, "_run_command", run)
    assert adapter._export_with_cli(
        "datacontract", "orders.yaml", "jsonschema", "1.3.1"
    ).exported
    assert calls == [["datacontract", "export", "jsonschema", "orders.yaml"]]
