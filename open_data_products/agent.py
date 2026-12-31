"""Agent-oriented helpers across the Open Data Products standards family."""

from __future__ import annotations

from jsonschema import Draft202012Validator, FormatChecker
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from ._io import load_mapping
from .odpc import (
    AI_PRODUCT_SCHEMA_URL,
    explain_catalog,
    load_ai_product,
    load_catalog,
    validate_ai_product,
    validate_catalog,
)
from .odpg import explain_graph, load_graph, validate_graph
from .odps import OpenDataProduct
from .odps.exceptions import ODPSValidationError
from .odps.versions import ODPS_V41, ODPS_V42, ODPS_V43, detect_version, load_schema
from .odpv import load_vocabulary, validate_vocabulary
from .results import Reference, ValidationResult

Document = Union[OpenDataProduct, Dict[str, Any]]


def load_document(path: Union[str, Path]) -> Document:
    """Load a document, retaining the full source mapping for ODPS 4.3 drafts."""
    document_path = Path(path)
    data = _load_mapping(document_path)
    spec, _kind = detect_document(data)
    if spec == "odps":
        # Keep draft profile and annotation fields intact in the public document API.
        if detect_version(data) == ODPS_V43:
            return data
        return OpenDataProduct.from_file(document_path)
    if spec == "odpc" and _kind == "AIProduct":
        return load_ai_product(document_path)
    if spec == "odpc":
        return load_catalog(document_path)
    if spec == "odpg":
        return load_graph(document_path)
    if spec == "odpv":
        return load_vocabulary(document_path)
    raise ValueError(f"Unsupported Open Data Products document: {document_path}")


def detect_document(document: Document) -> Tuple[str, str]:
    """Return ``(spec, kind)`` for an Open Data Products document."""
    if isinstance(document, OpenDataProduct):
        return "odps", "OpenDataProduct"
    if not isinstance(document, dict):
        raise ValueError("Document must be an OpenDataProduct or mapping")

    schema = str(document.get("schema", "")).lower()
    kind = str(document.get("kind", "") or "")
    if schema == AI_PRODUCT_SCHEMA_URL or kind == "AIProduct":
        return "odpc", "AIProduct"
    if "odpc" in schema or kind == "Catalog" or "catalog" in document:
        return "odpc", kind or "Catalog"
    if "odpg" in schema or kind in {"Graph", "DataProductGraph"}:
        return "odpg", kind or "Graph"
    if "odps" in schema or "product" in document:
        return "odps", "OpenDataProduct"
    if document.get("id") == "ODPV" or "sections" in document:
        return "odpv", "Vocabulary"
    raise ValueError("Could not detect Open Data Products specification")


def validate_document(
    document: Union[Document, str, Path],
    *,
    path: Optional[Union[str, Path]] = None,
) -> ValidationResult:
    """Validate an Open Data Products document using the matching spec helper."""
    loaded, source_path = _prepare_document(document, path)
    spec, kind = detect_document(loaded)
    version = _document_version(loaded)

    if spec == "odps":
        raw_errors = _validate_raw_odps_document(document)
        if raw_errors:
            return ValidationResult(
                False,
                spec,
                kind,
                raw_errors,
                path=source_path,
                version=version,
            )
        if version == ODPS_V43 and isinstance(loaded, dict):
            return ValidationResult(True, spec, kind, path=source_path, version=version)
        try:
            product = (
                loaded
                if isinstance(loaded, OpenDataProduct)
                else OpenDataProduct.from_dict(loaded)
            )
            if version == ODPS_V42 and not isinstance(document, OpenDataProduct):
                # The original mapping has already passed the v4.2 schema check.
                # Revalidating the model's lossy serialization can reject valid
                # source documents; retain the model's behavioral validators.
                from .odps.protocols import validate_protocol_compliance
                from .odps.validation import ODPSValidationFramework

                issues = validate_protocol_compliance(product, "ODPSDocumentProtocol")
                issues.extend(ODPSValidationFramework().validate(product))
                if issues:
                    raise ODPSValidationError("Validation errors: " + "; ".join(issues))
            else:
                product.validate()
            return ValidationResult(True, spec, kind, path=source_path, version=version)
        except ODPSValidationError as exc:
            return ValidationResult(
                False,
                spec,
                kind,
                [str(exc)],
                path=source_path,
                version=version,
            )

    if spec == "odpc" and kind == "AIProduct":
        assert isinstance(loaded, dict)
        profile_result = validate_ai_product(loaded)
        return ValidationResult(
            valid=profile_result.valid,
            spec=spec,
            kind=kind,
            errors=profile_result.errors,
            path=source_path,
            version=version,
        )

    if spec == "odpc":
        assert isinstance(loaded, dict)
        catalog_result = validate_catalog(loaded)
        return ValidationResult(
            valid=catalog_result.valid,
            spec=spec,
            kind=kind,
            errors=catalog_result.errors,
            path=source_path,
            version=version,
        )

    if spec == "odpg":
        assert isinstance(loaded, dict)
        graph_result = validate_graph(loaded)
        return ValidationResult(
            valid=graph_result.valid,
            spec=spec,
            kind=kind,
            errors=graph_result.errors,
            warnings=graph_result.warnings,
            hints=graph_result.hints,
            path=source_path,
            version=version,
        )

    if spec == "odpv":
        assert isinstance(loaded, dict)
        vocabulary_result = validate_vocabulary(loaded)
        return ValidationResult(
            valid=vocabulary_result.valid,
            spec=spec,
            kind=kind,
            errors=vocabulary_result.errors,
            path=source_path,
            version=version,
        )

    return ValidationResult(
        False,
        spec,
        kind,
        [f"Validation is not available for detected spec: {spec}"],
        path=source_path,
        version=version,
    )


def explain_document(
    document: Union[Document, str, Path],
    *,
    path: Optional[Union[str, Path]] = None,
) -> str:
    """Return a compact explanation for humans and AI agents."""
    loaded, source_path = _prepare_document(document, path)
    spec, _kind = detect_document(loaded)
    if spec == "odps":
        if isinstance(loaded, dict):
            loaded = OpenDataProduct.from_dict(loaded)
        return explain_product(loaded, path=source_path)
    if spec == "odpc":
        assert isinstance(loaded, dict)
        return explain_catalog(loaded, path=source_path or "(memory)")
    if spec == "odpg":
        assert isinstance(loaded, dict)
        return explain_graph(loaded, path=source_path or "(memory)")
    if spec == "odpv":
        assert isinstance(loaded, dict)
        return explain_vocabulary(loaded, path=source_path)
    return f"Open Data Products document detected as {spec}.\n"


def _document_version(document: Document) -> Optional[str]:
    """Return the declared spec version when available."""
    if isinstance(document, OpenDataProduct):
        return str(document.version) if document.version is not None else None
    if isinstance(document, dict):
        version = document.get("version")
        return str(version) if version is not None else None
    return None


def explain_product(
    product: OpenDataProduct,
    *,
    path: Optional[Union[str, Path]] = None,
) -> str:
    """Render a compact ODPS product summary for humans and AI agents."""
    details = product.product_details
    lines = [
        f"File: {path or '(memory)'}",
        f"Schema: {product.schema}",
        f"ODPS version: {product.version}",
        f"Product id: {details.product_id}",
        f"Product name: {details.name}",
        f"Status: {details.status}",
        f"Visibility: {details.visibility}",
        f"Type: {details.type}",
        f"Components: {product.component_count}",
        f"Compliance level: {product.compliance_level}",
        f"Production ready: {product.is_production_ready}",
    ]
    if product.product_strategy:
        lines.append(f"Strategy objectives: {len(product.product_strategy.objectives)}")
        lines.append(f"Product KPIs: {len(product.product_strategy.product_kpis)}")
    if product.data_access:
        lines.append("Data access: configured")
    else:
        lines.append("Data access: (not set)")
    return "\n".join(lines) + "\n"


def explain_vocabulary(
    vocabulary: Dict[str, Any],
    *,
    path: Optional[Union[str, Path]] = None,
) -> str:
    """Render a compact ODPV vocabulary summary for humans and AI agents."""
    result = validate_vocabulary(vocabulary)
    sections = vocabulary.get("sections", [])
    lines = [
        f"File: {path or '(memory)'}",
        f"Vocabulary id: {vocabulary.get('id', '(missing)')}",
        f"Version: {vocabulary.get('version', '(missing)')}",
        f"Sections: {result.section_count}",
        f"Terms: {result.term_count}",
        f"Relationships: {result.relationship_count}",
        f"Valid: {result.valid}",
    ]
    if isinstance(sections, list) and sections:
        section_ids = [
            str(section.get("id"))
            for section in sections
            if isinstance(section, dict) and section.get("id")
        ]
        if section_ids:
            lines.append(f"Section ids: {', '.join(section_ids)}")
    return "\n".join(lines) + "\n"


def resolve_references(
    document: Union[Document, str, Path],
    *,
    path: Optional[Union[str, Path]] = None,
) -> List[Reference]:
    """Discover ``ref`` and ``$ref`` values for cross-spec traversal."""
    loaded, source_path = _prepare_document(document, path)
    spec, _kind = detect_document(loaded)
    data = loaded.to_dict() if isinstance(loaded, OpenDataProduct) else loaded
    refs = []
    for pointer, key, value in _walk_references(data):
        refs.append(
            Reference(
                ref=str(value),
                pointer=pointer,
                ref_type=_reference_type(pointer, key),
                source_spec=spec,
                target_spec=_infer_target_spec(str(value)),
                source_path=source_path,
            )
        )
    return refs


def _load_mapping(path: Path) -> Dict[str, Any]:
    return load_mapping(path)


def _prepare_document(
    document: Union[Document, str, Path],
    path: Optional[Union[str, Path]] = None,
) -> Tuple[Document, Optional[str]]:
    loaded = load_document(document) if isinstance(document, (str, Path)) else document
    source_path = (
        str(document) if isinstance(document, (str, Path)) else _path_str(path)
    )
    return loaded, source_path


def _validate_raw_odps_document(
    document: Union[Document, str, Path],
) -> List[str]:
    raw = _raw_mapping(document)
    if raw is None:
        return []
    version = detect_version(raw)
    if version is None:
        markers = " ".join(
            (str(raw.get("schema", "")).lower(), str(raw.get("version", "")).lower())
        )
        if (
            "v4.1" in markers
            or "v4.2" in markers
            or "4.3" in markers
            or markers.strip()
            in {
                "4.1",
                "4.2",
            }
        ):
            return [
                "/: conflicting ODPS version and schema marker; expected matching "
                "v4.1, v4.2 or v4.3 values"
            ]
        # Existing v4.0 and marker-free documents retain their historical SDK path.
        return []

    schema = load_schema(version)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(raw), key=lambda error: list(error.path))
    schema_uri = str(raw.get("schema", ""))
    expected_uri = "https://opendataproducts.org/v{0}/schema/odps".format(version)
    marker_errors = []
    if version == ODPS_V43:
        # The draft accepts a URI and is always validated against our bundled
        # snapshot, including when Semantics supplies a development schema URI.
        if raw.get("version") != ODPS_V43:
            marker_errors.append("/version: expected the ODPS 4.3 development version")
    elif schema_uri not in {expected_uri + ".json", expected_uri + ".yaml"}:
        marker_errors.append(
            "/schema: expected the official ODPS v{0} schema URI".format(version)
        )
    shape_errors = (
        _validate_odps_v41_shape(raw)
        if version == ODPS_V41
        else _validate_odps_profile_bindings(raw)
    )
    return (
        marker_errors + shape_errors + [_format_schema_error(error) for error in errors]
    )


def _is_odps_v41(document: Dict[str, Any]) -> bool:
    return detect_version(document) == ODPS_V41


def _validate_odps_v41_shape(document: Dict[str, Any]) -> List[str]:
    product = document.get("product")
    if not isinstance(product, dict):
        return []

    errors = []
    details = product.get("details")
    if not isinstance(details, dict) or not details:
        errors.append(
            "/product/details: ODPS v4.1 data products must define "
            "language-keyed details such as /product/details/en"
        )

    legacy_detail_fields = {"name", "productID", "visibility", "status", "type"}
    legacy_fields = sorted(legacy_detail_fields.intersection(product))
    if legacy_fields:
        errors.append(
            "/product: move legacy flat detail fields into "
            f"/product/details/<language>: {', '.join(legacy_fields)}"
        )

    pricing_plans = product.get("pricingPlans")
    if isinstance(pricing_plans, dict) and "plans" in pricing_plans:
        errors.append(
            "/product/pricingPlans: ODPS v4.1 pricing plans must use "
            "declarative or executable, not plans"
        )

    if "dataContract" in product:
        errors.append("/product/dataContract: ODPS v4.1 uses /product/contract")

    return errors


def _validate_odps_profile_bindings(document: Dict[str, Any]) -> List[str]:
    """Validate named internal Contract binding targets after schema validation."""
    product = document.get("product")
    if not isinstance(product, dict):
        return []
    contract_profiles = product.get("contract")
    data_access = product.get("dataAccess")
    if not isinstance(contract_profiles, dict) or "$ref" in contract_profiles:
        return []
    if not isinstance(data_access, dict) or "$ref" in data_access:
        return []

    errors: List[str] = []
    for access_name, access in data_access.items():
        if not isinstance(access, dict):
            continue
        if "$ref" in access and set(access) != {"$ref"}:
            errors.append(
                "/product/dataAccess/{0}: invalid-reference-wrapper; "
                "an external profile reference must contain only $ref".format(
                    access_name
                )
            )
        binding = access.get("contract")
        if not isinstance(binding, dict) or set(binding) != {"$ref"}:
            continue
        reference = binding["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            continue
        expected = "#/product/contract/"
        if not reference.startswith(expected):
            errors.append(
                "/product/dataAccess/{0}/contract: invalid-contract-target; "
                "internal references must target one named Contract profile".format(
                    access_name
                )
            )
            continue
        profile_name = reference[len(expected) :]
        if (
            not profile_name
            or "/" in profile_name
            or profile_name not in contract_profiles
        ):
            errors.append(
                "/product/dataAccess/{0}/contract: invalid-contract-target; "
                "profile '{1}' does not exist".format(access_name, profile_name)
            )
    return errors


def _raw_mapping(document: Union[Document, str, Path]) -> Optional[Dict[str, Any]]:
    if isinstance(document, (str, Path)):
        return _load_mapping(Path(document))
    if isinstance(document, dict):
        return document
    return None


def _format_schema_error(error: Any) -> str:
    path = "/".join(str(part) for part in error.absolute_path)
    pointer = f"/{path}" if path else "/"
    if error.validator == "required":
        missing = ", ".join(str(item) for item in error.validator_value)
        return f"{pointer}: required fields missing or invalid; expected {missing}"
    return f"{pointer}: {error.message}"


def _walk_references(value: Any, pointer: str = "") -> Iterable[Tuple[str, str, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            child_pointer = f"{pointer}/{escaped}" if pointer else f"/{escaped}"
            if key in {"$ref", "ref", "schema"} and isinstance(item, str):
                yield child_pointer, key, item
            yield from _walk_references(item, child_pointer)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            child_pointer = f"{pointer}/{index}" if pointer else f"/{index}"
            yield from _walk_references(item, child_pointer)


def _reference_type(pointer: str, key: str) -> str:
    if key == "schema":
        return "schema"
    if pointer.endswith("/product/contract/$ref"):
        return "contract-profile-package"
    if "/product/contract/" in pointer and pointer.endswith("/$ref"):
        return "contract-profile"
    if pointer.endswith("/product/dataAccess/$ref"):
        return "data-access-profile-package"
    if "/product/dataAccess/" in pointer and pointer.endswith("/contract/$ref"):
        return "contract-binding"
    if "/product/dataAccess/" in pointer and pointer.endswith("/$ref"):
        return "data-access-profile"
    if "/nodes/" in pointer:
        return "node"
    if "/edges/" in pointer:
        return "edge"
    if "graph" in pointer.lower():
        return "graph"
    return "reference"


def _infer_target_spec(ref: str) -> Optional[str]:
    lowered = ref.lower()
    for spec in ("odps", "odpc", "odpg", "odpv"):
        if spec in lowered:
            return spec
    return None


def _path_str(path: Optional[Union[str, Path]]) -> Optional[str]:
    return str(path) if path is not None else None
