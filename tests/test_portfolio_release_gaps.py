"""Regression tests for portfolio data integrity and recovery."""

import json
import subprocess
import sys

import pytest

from open_data_products.portfolio import _identity_registry, _reconcile_plan_identity


def test_duplicate_access_names_never_hang_or_discard_profiles():
    program = """
import json
from open_data_products.portfolio import _unique_named_items
items = [('API', {'url': 'first'}), ('API-3', {'url': 'second'}), ('API', {'url': 'third'})]
print(json.dumps(_unique_named_items(items)))
"""
    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert list(json.loads(result.stdout).values()) == [
        {"url": "first"},
        {"url": "second"},
        {"url": "third"},
    ]


@pytest.mark.parametrize("ambiguous_side", ["previous", "proposed"])
def test_ambiguous_names_do_not_merge_distinct_objective_ids(ambiguous_side):
    previous = {"businessObjectives": [{"id": "old-one", "name": "Growth"}]}
    proposed = {"businessObjectives": [{"id": "new-one", "name": "Growth"}]}
    if ambiguous_side == "previous":
        previous["businessObjectives"].append({"id": "old-two", "name": "Growth"})
    else:
        proposed["businessObjectives"].append({"id": "new-two", "name": "Growth"})
    result = _reconcile_plan_identity(
        proposed, {"identityRegistry": _identity_registry(previous)}
    )
    assert result["businessObjectives"] == proposed["businessObjectives"]


@pytest.mark.parametrize("ambiguous_side", ["previous", "proposed"])
def test_ambiguous_product_names_do_not_reassign_product_ids_or_graph(ambiguous_side):
    def product(ref_id, product_id):
        return {
            "productReference": {
                "id": ref_id,
                "productID": product_id,
                "name": "Sales",
            },
            "odpsProduct": {"product": {"details": {"en": {"productID": product_id}}}},
        }

    previous = {"products": [product("old-ref", "old-product")]}
    proposed = {
        "products": [product("new-ref", "new-product")],
        "graphEdges": [{"source": "new-ref", "target": "new-product"}],
    }
    if ambiguous_side == "previous":
        previous["products"].append(product("another-old-ref", "another-old-product"))
    else:
        proposed["products"].append(product("another-new-ref", "another-new-product"))
    result = _reconcile_plan_identity(
        proposed, {"identityRegistry": _identity_registry(previous)}
    )
    assert result == proposed


def test_unique_product_name_keeps_stable_identity_and_updates_graph():
    old = {
        "products": [
            {
                "productReference": {
                    "id": "old-ref",
                    "productID": "old-product",
                    "name": "Sales",
                }
            }
        ]
    }
    new = {
        "products": [
            {
                "productReference": {
                    "id": "new-ref",
                    "productID": "new-product",
                    "name": "Sales",
                },
                "odpsProduct": {
                    "product": {"details": {"en": {"productID": "new-product"}}}
                },
            }
        ],
        "graphEdges": [{"source": "new-ref", "target": "new-product"}],
    }
    result = _reconcile_plan_identity(
        new, {"identityRegistry": _identity_registry(old)}
    )
    assert result["products"][0]["productReference"]["id"] == "old-ref"
    assert (
        result["products"][0]["odpsProduct"]["product"]["details"]["en"]["productID"]
        == "old-product"
    )
    assert result["graphEdges"] == [{"source": "old-ref", "target": "old-product"}]
    assert new["graphEdges"][0]["source"] == "new-ref"


def test_generated_product_normalization_preserves_links_quality_and_pricing():
    from open_data_products.portfolio import _normalize_odps_product

    document = {
        "version": "4.2",
        "product": {
            "details": {
                "en": {
                    "name": "Demo",
                    "status": "production",
                    "visibility": "internal",
                    "useCases": ["One"],
                }
            },
            "SLA": [
                {"name": "Standard", "availability": "99.9", "updateFrequency": "daily"}
            ],
            "dataOps": {"updateFrequency": [{"value": 3, "unit": "hours"}]},
            "dataQuality": {
                "declarative": {
                    "default": {
                        "dimensions": [
                            {"name": "accuracy", "objective": "95", "unit": "percent"}
                        ]
                    }
                }
            },
            "dataAccess": {
                "api": {"outputPortType": "API", "accessURL": "https://example.test"}
            },
            "pricing": [
                {
                    "plan": "Basic",
                    "priceAmount": 5,
                    "unit": "request",
                    "priceCurrency": "EUR",
                }
            ],
            "x-consumer": {"$ref": "#/product/dataAccess/API"},
        },
    }
    _normalize_odps_product(document)
    product = document["product"]
    assert product["details"]["en"]["visibility"] == "organisation"
    assert product["details"]["en"]["useCases"][0]["useCase"]["useCaseTitle"] == "One"
    assert product["dataAccess"]["default"]["accessURL"] == "https://example.test"
    assert product["x-consumer"]["$ref"] == "#/product/dataAccess/default"
    assert (
        product["dataQuality"]["declarative"]["default"]["dimensions"][0]["objective"]
        == 95
    )
    assert product["pricingPlans"]["declarative"]["en"][0]["price"] == "5"
    assert (
        product["SLA"]["declarative"]["default"]["dimensions"][0]["dimension"]
        == "uptime"
    )
    assert product["x-dataOps"]["updateFrequency"]["value"] == 3


@pytest.mark.parametrize("version", ["4.1", "4.2"])
def test_access_profile_duplicates_preserve_all_endpoints(version):
    from open_data_products.portfolio import _normalize_odps_product

    document = {
        "version": version,
        "product": {
            "details": {"en": {"status": "draft", "visibility": "private"}},
            "dataAccess": [
                {"outputPortType": "API", "accessURL": "https://first.example"},
                {"outputPortType": "API", "accessURL": "https://second.example"},
            ],
        },
    }
    _normalize_odps_product(document)
    profiles = document["product"]["dataAccess"]
    assert {item["accessURL"] for item in profiles.values()} == {
        "https://first.example",
        "https://second.example",
    }
    assert ("default" in profiles) == (version == "4.2")


@pytest.mark.parametrize(
    "profile,port_type",
    [
        ("file-download", "file"),
        ("sql-query", "database"),
        ("event-stream", "stream"),
        ("webhook-events", "webhook"),
        ("mcp-agent", "AI"),
        ("rest-api", "API"),
    ],
)
def test_generated_access_type_matches_named_delivery_method(profile, port_type):
    from open_data_products.portfolio import _normalize_odps_product

    document = {
        "version": "4.1",
        "product": {
            "details": {"en": {"status": "draft", "visibility": "private"}},
            "dataAccess": {profile: {"accessURL": "https://delivery.example"}},
        },
    }
    _normalize_odps_product(document)
    access = next(iter(document["product"]["dataAccess"].values()))
    assert access["outputPortType"] == port_type
    assert access["accessURL"] == "https://delivery.example"


def test_generated_quality_and_pricing_profiles_retain_distinct_values():
    from open_data_products.portfolio import _normalize_odps_product

    document = {
        "version": "4.2",
        "product": {
            "details": {"en": {"status": "draft", "visibility": "private"}},
            "dataQuality": [
                {"fi": {"description": "Finnish quality"}},
                {"en": {"description": "English quality"}},
            ],
            "pricingPlans": {
                "plans": [
                    {
                        "pricingPlanName": "Premium",
                        "priceAmount": 2,
                        "unit": "request",
                        "priceCurrency": "EUR",
                    }
                ]
            },
        },
    }
    _normalize_odps_product(document)
    product = document["product"]
    descriptions = {
        profile["description"]
        for profile in product["dataQuality"]["declarative"].values()
    }
    assert descriptions == {"Finnish quality", "English quality"}
    plan = product["pricingPlans"]["declarative"]["en"][0]
    assert (plan["name"], plan["price"], plan["priceCurrency"]) == (
        "Premium",
        "2",
        "EUR",
    )


@pytest.mark.parametrize("kind", ["plan", "summary", "localization"])
def test_invalid_repair_output_stops_after_one_attempt(kind):
    from open_data_products import portfolio

    calls = []

    def client(prompt, model):
        calls.append((prompt, model))
        return "broken: ["

    functions = {
        "plan": lambda: portfolio._parse_portfolio_plan_with_repair(
            "broken: [", client, "test"
        ),
        "summary": lambda: portfolio._parse_executive_summary_with_repair(
            "broken: [", client, "test"
        ),
        "localization": lambda: portfolio._parse_portfolio_localization_with_repair(
            "broken: [", client, "test", "fi"
        ),
    }
    with pytest.raises(ValueError, match="Repair attempt also failed"):
        functions[kind]()
    assert len(calls) == 1


def test_workspace_snapshots_do_not_overwrite_when_created_in_same_second(
    tmp_path, monkeypatch
):
    from datetime import datetime, timezone
    from open_data_products import portfolio

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 1, tzinfo=timezone.utc)

    from open_data_products import _portfolio_workflows as workflows

    monkeypatch.setattr(workflows, "datetime", FrozenClock)
    assert portfolio._snapshot_existing_workspace(tmp_path, "PortfolioSync") is None
    (tmp_path / "index.html").write_text("first")
    (tmp_path / "portfolio.yaml").write_text("name: first\n")
    first = portfolio._snapshot_existing_workspace(tmp_path, "PortfolioSync")
    (tmp_path / "index.html").write_text("second")
    (tmp_path / "portfolio.yaml").write_text("name: second\n")
    second = portfolio._snapshot_existing_workspace(tmp_path, "PortfolioSync")
    assert first != second
    assert (first / "index.html").read_text() == "first"
    assert (second / "index.html").read_text() == "second"
    assert (first / "portfolio.yaml").read_text() == "name: first\n"
    assert (second / "portfolio.yaml").read_text() == "name: second\n"


def test_snapshot_rejects_linked_artifact_directory_before_writing(tmp_path):
    from open_data_products.portfolio import _snapshot_existing_workspace

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "index.html").write_text("original")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "catalog.yaml").write_text("external data")
    (workspace / "odpc").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="linked artifact directory"):
        _snapshot_existing_workspace(workspace, "PortfolioRefresh")
    assert not (workspace / "versions").exists()
    assert (outside / "catalog.yaml").read_text() == "external data"


@pytest.mark.parametrize(
    "name",
    [
        "index.html",
        "portfolio.yaml",
        "portfolio-state.yaml",
        "executive-summary.yaml",
        "portfolio-i18n.yaml",
    ],
)
def test_snapshot_rejects_linked_artifact_files_before_copying(tmp_path, name):
    from open_data_products.portfolio import _snapshot_existing_workspace

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "index.html").write_text("original")
    outside = tmp_path / "external.txt"
    outside.write_text("external data")
    target = workspace / name
    if target.exists():
        target.unlink()
    target.symlink_to(outside)
    with pytest.raises(ValueError, match="linked artifact file"):
        _snapshot_existing_workspace(workspace, "PortfolioRefresh")
    assert not (workspace / "versions").exists()
    assert outside.read_text() == "external data"


def test_snapshot_preserves_nested_links_without_copying_external_targets(tmp_path):
    from open_data_products.portfolio import _snapshot_existing_workspace

    workspace = tmp_path / "workspace"
    (workspace / "odpc").mkdir(parents=True)
    (workspace / "index.html").write_text("original")
    outside = tmp_path / "external.txt"
    outside.write_text("external data")
    (workspace / "odpc" / "external-link").symlink_to(outside)
    snapshot = _snapshot_existing_workspace(workspace, "PortfolioRefresh")
    link = snapshot / "odpc" / "external-link"
    assert link.is_symlink()
    assert link.resolve() == outside
    assert outside.read_text() == "external data"


def test_snapshot_rejects_linked_versions_directory(tmp_path):
    from open_data_products.portfolio import _snapshot_existing_workspace

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "index.html").write_text("original")
    outside = tmp_path / "outside"
    outside.mkdir()
    (workspace / "versions").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="linked.*versions"):
        _snapshot_existing_workspace(workspace, "PortfolioRefresh")
    assert list(outside.iterdir()) == []


def test_refresh_keeps_new_links_to_existing_unchanged_items_but_not_new_unprocessed_items():
    from open_data_products.portfolio import _filter_delta_plan_by_changed_lanes

    existing = {"businessObjectives": [{"id": "existing-objective"}]}
    delta = {
        "businessObjectives": [
            {"id": "existing-objective"},
            {"id": "unexpected-objective"},
        ],
        "signals": [{"id": "new-signal"}],
        "graphEdges": [
            {
                "source": "new-signal",
                "target": "existing-objective",
                "type": "relatedTo",
            },
            {
                "source": "new-signal",
                "target": "unexpected-objective",
                "type": "relatedTo",
            },
            {
                "source": "new-signal",
                "target": "missing-objective",
                "type": "relatedTo",
            },
        ],
    }
    result = _filter_delta_plan_by_changed_lanes(
        delta, {"signals": [{"path": "new.md"}]}, existing
    )
    assert "businessObjectives" not in result
    assert result["signals"] == [{"id": "new-signal"}]
    assert result["graphEdges"] == [delta["graphEdges"][0]]


def test_refresh_merge_preserves_unchanged_products_and_updates_only_matching_ids():
    from copy import deepcopy
    from open_data_products.portfolio import _merge_portfolio_plans

    existing = {
        "businessObjectives": [{"id": "old", "name": "Old"}],
        "products": [
            {
                "productReference": {
                    "id": "ref-1",
                    "productID": "product-1",
                    "name": "First",
                }
            },
            {
                "productReference": {
                    "id": "ref-2",
                    "productID": "product-2",
                    "name": "Second",
                }
            },
        ],
        "graphEdges": [{"source": "old", "target": "ref-2", "type": "relatedTo"}],
        "warnings": ["original warning"],
    }
    before = deepcopy(existing)
    delta = {
        "products": [
            {
                "productReference": {
                    "id": "ref-1",
                    "productID": "product-1",
                    "name": "Updated",
                }
            }
        ],
        "graphEdges": [{"source": "old", "target": "ref-1", "type": "relatedTo"}],
        "warnings": ["original warning", "new warning"],
    }
    merged = _merge_portfolio_plans(existing, delta)
    assert existing == before
    assert [item["productReference"]["name"] for item in merged["products"]] == [
        "Updated",
        "Second",
    ]
    assert {item["target"] for item in merged["graphEdges"]} == {"ref-1", "ref-2"}
    assert merged["warnings"] == ["original warning", "new warning"]


def test_executive_summary_rejects_non_mapping_position_and_invalid_evidence():
    from open_data_products.portfolio import _validate_executive_summary

    briefing = {
        "recommendation": "Review",
        **{
            key: {
                "title": "T",
                "message": "M",
                "action": "A",
                "evidence": [{"type": "signal", "id": "S1"}],
            }
            for key in ("primaryFocus", "secondaryFocus", "blocker", "readinessCheck")
        },
    }
    document = {
        "kind": "PortfolioExecutiveSummary",
        "portfolioPosition": "not a mapping",
        "priorityBriefing": briefing,
    }
    result = _validate_executive_summary(document)
    assert not result["valid"]
    assert "portfolioPosition must be a mapping" in result["errors"]

    document["portfolioPosition"] = {"headline": "Headline", "narrative": "Narrative"}
    briefing["primaryFocus"]["evidence"] = [{"type": "signal"}]
    document["evidenceGaps"] = [{"statement": "Evidence is missing"}]
    result = _validate_executive_summary(document)
    assert not result["valid"]
    assert any("primaryFocus.evidence[0]" in error for error in result["errors"])
    assert any("evidenceGaps[0]" in warning for warning in result["warnings"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("leadershipDecisions", "not a list"),
        ("leadershipDecisions", ["not an object"]),
        ("evidenceGaps", {"statement": "not a list"}),
        ("evidenceGaps", ["not an object"]),
    ],
)
def test_executive_summary_rejects_malformed_decisions_and_evidence_gaps(field, value):
    from open_data_products.portfolio import _validate_executive_summary

    briefing = {
        "recommendation": "Review",
        **{
            key: {
                "title": "T",
                "message": "M",
                "action": "A",
                "evidence": [{"type": "signal", "id": "S1"}],
            }
            for key in ("primaryFocus", "secondaryFocus", "blocker", "readinessCheck")
        },
    }
    document = {
        "kind": "PortfolioExecutiveSummary",
        "portfolioPosition": {"headline": "H", "narrative": "N"},
        "priorityBriefing": briefing,
        field: value,
    }
    result = _validate_executive_summary(document)
    assert result["valid"] is False
    assert any(field in error for error in result["errors"])


@pytest.mark.parametrize("location", ["decision", "gap", "priority", "swot"])
def test_executive_summary_rejects_malformed_evidence_even_with_valid_ref(location):
    from open_data_products.portfolio import _validate_executive_summary

    ref = {"type": "signal", "id": "S1"}
    briefing = {
        "recommendation": "Review",
        **{
            key: {"title": "T", "message": "M", "action": "A", "evidenceRefs": [ref]}
            for key in ("primaryFocus", "secondaryFocus", "blocker", "readinessCheck")
        },
    }
    document = {
        "kind": "PortfolioExecutiveSummary",
        "portfolioPosition": {"headline": "H", "narrative": "N"},
        "priorityBriefing": briefing,
    }
    if location == "decision":
        document["leadershipDecisions"] = [
            {
                "question": "Q",
                "decisionType": "go",
                "urgency": "high",
                "evidenceRefs": [ref, "invalid"],
            }
        ]
    elif location == "gap":
        document["evidenceGaps"] = [
            {"statement": "S", "evidenceRefs": [ref, "invalid"]}
        ]
    elif location == "priority":
        briefing["primaryFocus"]["evidenceRefs"] = [ref, "invalid"]
    else:
        document["swot"] = {
            "strengths": [{"statement": "S", "evidenceRefs": [ref, "invalid"]}]
        }
    result = _validate_executive_summary(document)
    assert result["valid"] is False
    assert any(
        "evidenceRefs[1] must be a mapping" in error for error in result["errors"]
    )


def test_render_does_not_link_ambiguous_same_basename_to_arbitrary_product(tmp_path):
    from open_data_products.portfolio import _resolve_product

    products = {
        "one": {"path": tmp_path / "first" / "product.yaml", "document": {}},
        "two": {"path": tmp_path / "second" / "product.yaml", "document": {}},
    }
    reference = {
        "productID": "unknown",
        "productModel": {"$ref": "../products/product.yaml"},
    }
    assert _resolve_product(reference, products) is None


def test_render_fallback_requires_unique_product_but_exact_id_remains_authoritative(
    tmp_path,
):
    from open_data_products.portfolio import _resolve_product

    first = {"path": tmp_path / "customer-product.yaml", "document": {}}
    second = {"path": tmp_path / "customer-data-product.yaml", "document": {}}
    products = {"first": first, "second": second}
    assert _resolve_product({"productID": "customer"}, products) is None
    assert _resolve_product({"productID": "customer"}, {"first": first}) is first
    assert _resolve_product({"productID": "first"}, products) is first


def test_render_profile_reference_does_not_guess_between_ambiguous_names():
    from open_data_products.portfolio import _resolve_named_ref

    profiles = {"premium sla": {"name": "First"}, "premium-sla": {"name": "Second"}}
    assert _resolve_named_ref({"$ref": "#/product/SLA/premium@sla"}, profiles) is None
    assert _resolve_named_ref({"$ref": "#/product/SLA/premium sla"}, profiles) == {
        "name": "First"
    }
    duplicates = [
        {"name": "premium sla", "id": "first"},
        {"name": "premium sla", "id": "second"},
    ]
    assert _resolve_named_ref({"$ref": "#/product/SLA/premium-sla"}, duplicates) is None


def test_fallback_products_with_same_title_do_not_overwrite_each_other(tmp_path):
    from open_data_products.portfolio import _write_fallback_product_artifacts

    first = {"path": "one.md", "text": "# Customer\nPurpose: First product."}
    second = {"path": "two.md", "text": "# Customer\nPurpose: Second product."}
    first_id, first_reused = _write_fallback_product_artifacts(
        tmp_path, first, generation_error="offline"
    )
    first_product = tmp_path / "odps" / "products" / (first_id + ".yaml")
    saved = first_product.read_bytes()
    second_id, second_reused = _write_fallback_product_artifacts(
        tmp_path, second, generation_error="offline"
    )
    assert not first_reused and not second_reused and second_id != first_id
    assert first_product.read_bytes() == saved
    assert (tmp_path / "odps" / "products" / (second_id + ".yaml")).exists()
    second_product = tmp_path / "odps" / "products" / (second_id + ".yaml")
    second_product.write_text("manual edit")
    reused_id, reused = _write_fallback_product_artifacts(
        tmp_path, second, generation_error="offline"
    )
    assert (reused_id, reused) == (second_id, True)
    assert second_product.read_text() == "manual edit"


def test_fallback_does_not_overwrite_existing_nonfallback_product(tmp_path):
    from open_data_products.portfolio import _write_fallback_product_artifacts

    products = tmp_path / "odps" / "products"
    products.mkdir(parents=True)
    existing = products / "customer.yaml"
    existing.write_text("manual product data")
    new_id, reused = _write_fallback_product_artifacts(
        tmp_path, {"path": "brief.md", "text": "# Customer"}, generation_error="offline"
    )
    assert new_id != "customer"
    assert not reused
    assert existing.read_text() == "manual product data"
    assert (products / (new_id + ".yaml")).exists()


@pytest.mark.parametrize(
    "reference,profiles,expected",
    [
        (
            {"$ref": "#/product/SLA/default"},
            {"default": {"name": "Standard"}},
            "Standard",
        ),
        (
            {"ref": "#/product/SLA/basic@plan"},
            {"basic plan": {"name": "Basic"}},
            "Basic",
        ),
        ("#/product/SLA/premium-plan", [{"name": "premium plan"}], "premium plan"),
        ("#/product/SLA/unknown", {"default": {"name": "Standard"}}, None),
        ({}, {"default": {"name": "Standard"}}, None),
    ],
)
def test_render_profile_resolution_handles_existing_missing_and_normalized_references(
    reference, profiles, expected
):
    from open_data_products.portfolio import _resolve_named_ref

    result = _resolve_named_ref(reference, profiles)
    assert (result.get("name") if result else None) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("metadata: {id: demo}\n", "demo"),
        ("```yaml\nmetadata: {id: demo}\n```", "demo"),
        ("```yaml\nmetadata: {id: demo}\n", "demo"),
        ("Here is the plan:\n```yaml\nmetadata: {id: demo}\n```\nDone.", "demo"),
    ],
)
def test_plan_parser_handles_supported_model_yaml_wrappers(raw, expected):
    from open_data_products.portfolio import parse_portfolio_plan

    assert parse_portfolio_plan(raw)["metadata"]["id"] == expected


@pytest.mark.parametrize("raw", ["[]", "null", "broken: ["])
def test_plan_parser_rejects_non_mapping_and_invalid_yaml(raw):
    from open_data_products.portfolio import parse_portfolio_plan

    with pytest.raises(ValueError):
        parse_portfolio_plan(raw)


def test_signal_fallback_uses_source_title_and_evidence_without_exceeding_limit():
    from open_data_products.portfolio import (
        _source_signal_description,
        _source_signal_title,
        _unique_signal_id,
    )

    source = {
        "path": "demand-signal.md",
        "text": "# Demand\nSignal: customer demand rose\nFollow-up evidence\n",
    }
    assert _source_signal_title(source) == "Demand"
    assert "customer demand rose" in _source_signal_description(source)
    assert (
        _source_signal_title({"path": "demand-signal.md", "text": ""})
        == "Demand Signal"
    )
    assert "demand-signal.md" in _source_signal_description(
        {"path": "demand-signal.md", "text": ""}
    )
    assert _unique_signal_id("demand", {"SIG-DEMAND", "SIG-DEMAND-2"}) == "SIG-DEMAND-3"


def test_staged_generation_rejects_linked_destination_without_touching_target(
    tmp_path, monkeypatch
):
    from open_data_products import generation
    from open_data_products.generation.models import GeneratedArtifact
    from open_data_products.portfolio import _generate_checked_artifacts

    destination = tmp_path / "fragments"
    destination.mkdir()
    outside = tmp_path / "outside.yaml"
    outside.write_text("external data")
    (destination / "objective.yaml").symlink_to(outside)

    def generate(kind, source, output, **kwargs):
        artifact = output / "objective.yaml"
        artifact.write_text("businessObjective: {}\n")
        return [
            GeneratedArtifact(
                name="objective",
                prompt_name="prompt",
                output_path=artifact,
                valid_yaml=True,
            )
        ]

    monkeypatch.setattr(generation, "generate_local_artifacts_for_kind", generate)
    with pytest.raises(ValueError, match="linked"):
        _generate_checked_artifacts(
            "objective",
            tmp_path / "source.md",
            destination,
            model="test",
            client=lambda *_: "",
        )
    assert outside.read_text() == "external data"


@pytest.mark.parametrize(
    "item,expected",
    [
        (
            {
                "confidence": "high",
                "inference": False,
                "evidenceRefs": [{"type": "businessObjective", "id": "O1"}],
            },
            "Direct portfolio alignment",
        ),
        (
            {
                "confidence": "low",
                "inference": True,
                "evidenceRefs": [{"type": "signal", "id": "S1"}],
            },
            "Thin signal coverage",
        ),
        (
            {"confidence": "low", "inference": True, "evidenceRefs": []},
            "No evidence references",
        ),
        (
            {
                "confidence": "medium",
                "inference": True,
                "evidenceRefs": [
                    {"type": "businessObjective", "id": "O1"},
                    {"type": "useCase", "id": "U1"},
                ],
            },
            "Inferred from objectives and use cases",
        ),
        (
            {"confidence": "medium", "inference": True, "evidenceRefs": []},
            "No evidence references",
        ),
        (
            {"confidence": "high", "inference": False, "evidenceRefs": []},
            "No evidence references",
        ),
    ],
)
def test_swot_render_explains_confidence_and_escapes_evidence(item, expected):
    from open_data_products.portfolio import _render_swot_item

    item = dict(item, statement='<script>alert("x")</script>')
    output = _render_swot_item(item, {"S1": "<untrusted>"}, bucket="strengths")
    assert "<span>Basis</span><strong>" + expected + "</strong>" in output
    assert '<script>alert("x")</script>' not in output
    assert "&lt;script&gt;" in output
    assert "<untrusted>" not in output
    if not item["evidenceRefs"]:
        assert "<span>Evidence type</span><strong>Unverified</strong>" in output


def test_priority_evidence_type_does_not_claim_direct_without_a_valid_reference():
    from open_data_products.portfolio import _priority_evidence_type

    assert (
        _priority_evidence_type(
            {"evidenceType": "direct", "evidence": [{"type": "signal"}]}
        )
        == "Unverified"
    )
    assert (
        _priority_evidence_type(
            {"evidenceType": "direct", "evidence": [{"type": "signal", "id": "S1"}]}
        )
        == "Direct"
    )


@pytest.mark.parametrize("entries", ["not a list", ["not an object"]])
def test_executive_summary_rejects_malformed_swot_entries(entries):
    from open_data_products.portfolio import _validate_executive_summary

    briefing = {
        "recommendation": "Review",
        **{
            key: {
                "title": "T",
                "message": "M",
                "action": "A",
                "evidence": [{"type": "signal", "id": "S1"}],
            }
            for key in ("primaryFocus", "secondaryFocus", "blocker", "readinessCheck")
        },
    }
    document = {
        "kind": "PortfolioExecutiveSummary",
        "portfolioPosition": {"headline": "H", "narrative": "N"},
        "priorityBriefing": briefing,
        "swot": {"strengths": entries},
    }
    result = _validate_executive_summary(document)
    assert result["valid"] is False
    assert any("swot.strengths" in error for error in result["errors"])


@pytest.mark.parametrize("kind", ["", None, 0, "Unknown"])
def test_executive_summary_rejects_invalid_kind(kind):
    from open_data_products.portfolio import _validate_executive_summary

    result = _validate_executive_summary(
        {
            "kind": kind,
            "portfolioPosition": {"headline": "H", "narrative": "N"},
            "priorityBriefing": {},
        }
    )
    assert "kind must be PortfolioExecutiveSummary" in result["errors"]


def test_unreadable_multirecord_file_retains_all_prior_source_ids():
    from open_data_products.portfolio import _preserve_unreadable_sources

    previous = {
        "sources": {
            "signals": [
                {
                    "sourceId": "report.xlsx#sheet-1",
                    "path": "report.xlsx",
                    "sha256": "one",
                },
                {
                    "sourceId": "report.xlsx#sheet-2",
                    "path": "report.xlsx",
                    "sha256": "two",
                },
            ]
        }
    }
    lanes = {
        "signals": [],
        "__warnings": [
            {
                "lane": "signals",
                "path": "report.xlsx",
                "sourceId": "report.xlsx#file-1",
                "skipped": "true",
            }
        ],
    }
    tracked, pending = _preserve_unreadable_sources(previous, lanes)
    assert {item["sourceId"] for item in tracked["signals"]} == {
        "report.xlsx#sheet-1",
        "report.xlsx#sheet-2",
    }
    assert pending["signals"] == {"report.xlsx#sheet-1", "report.xlsx#sheet-2"}
