"""Bundled resource registry for the Open Data Products SDK."""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from .results import Resource

_PACKAGE_ROOT = Path(__file__).resolve().parent

ResourceDefinition = Tuple[str, str, str, str, str]


def _resource(definition: ResourceDefinition) -> Resource:
    resource_id, spec, resource_type, relative_path, description = definition
    return Resource(
        id=resource_id,
        spec=spec,
        type=resource_type,
        path=str(_PACKAGE_ROOT / relative_path),
        description=description,
    )


_RESOURCE_DEFINITIONS: Tuple[ResourceDefinition, ...] = (
    (
        "odps.schema.json",
        "odps",
        "schema",
        "odps/data/schema/odps-v4.2.json",
        "Bundled canonical ODPS v4.2 data product schema in JSON format.",
    ),
    (
        "odps.v4.3.development.schema.json",
        "odps",
        "schema",
        "odps/data/schema/odps-v4.3-development.json",
        "Pinned ODPS 4.3 development schema used by Semantics.",
    ),
    (
        "odps.v4.1.schema.json",
        "odps",
        "schema",
        "odps/data/schema/odps-v4.1.json",
        "Bundled ODPS v4.1 data product schema in JSON format.",
    ),
    (
        "odps.v4.2.schema.yaml",
        "odps",
        "schema",
        "odps/data/schema/odps-v4.2.yaml",
        "Bundled canonical ODPS v4.2 data product schema in YAML format.",
    ),
    (
        "odpr.schema.yaml",
        "odpr",
        "schema",
        "odpr/data/schema/odpr.yaml",
        "Bundled ODPR recipe schema in YAML format.",
    ),
    (
        "odpr.schema.json",
        "odpr",
        "schema",
        "odpr/data/schema/odpr.json",
        "Bundled ODPR recipe schema in JSON format.",
    ),
    (
        "odpr.recipe-config-template",
        "odpr",
        "config",
        "odpr/recipes.config.yaml",
        "Bundled recipe runner config template.",
    ),
    (
        "odpr.recipes",
        "odpr",
        "jsonl",
        "odpr/data/recipes/recipes.jsonl",
        "Bundled ODPR recipe guidance records for search and agent context.",
    ),
    (
        "odpr.starter-catalog",
        "odpr",
        "catalog",
        "odpr/data/starters/catalog.yaml",
        "Bundled ODPR RecipeCatalog for SDK starter recipes.",
    ),
    (
        "odpc.schema.yaml",
        "odpc",
        "schema",
        "odpc/data/schema/odpc.yaml",
        "Bundled ODPC catalog schema in YAML format.",
    ),
    (
        "odpc.schema.json",
        "odpc",
        "schema",
        "odpc/data/schema/odpc.json",
        "Bundled ODPC catalog schema in JSON format.",
    ),
    (
        "odpc.objects",
        "odpc",
        "jsonl",
        "odpc/data/catalog/objects.jsonl",
        "Bundled ODPC object guidance records.",
    ),
    (
        "odpg.schema.yaml",
        "odpg",
        "schema",
        "odpg/data/schema/odpg.yaml",
        "Bundled ODPG graph schema in YAML format.",
    ),
    (
        "odpg.schema.json",
        "odpg",
        "schema",
        "odpg/data/schema/odpg.json",
        "Bundled ODPG graph schema in JSON format.",
    ),
    (
        "odpg.graph",
        "odpg",
        "example",
        "odpg/data/graph/graph.yaml",
        "Bundled ODPG example graph used by graph explorer helpers.",
    ),
    (
        "odpg.objects",
        "odpg",
        "jsonl",
        "odpg/data/graph/objects.jsonl",
        "Bundled ODPG graph object guidance records.",
    ),
    (
        "odpv.vocabulary",
        "odpv",
        "vocabulary",
        "odpv/data/vocab/odpv.yaml",
        "Bundled canonical ODPV vocabulary YAML.",
    ),
    (
        "odpv.terms",
        "odpv",
        "jsonl",
        "odpv/data/vocab/terms.jsonl",
        "Bundled ODPV term records for retrieval and search.",
    ),
    (
        "odpv.v1_1.vocabulary",
        "odpv",
        "vocabulary",
        "odpv/data/v1_1/vocab/odpv.yaml",
        "Bundled draft ODPV 1.1 vocabulary; callers must select it explicitly.",
    ),
    (
        "odpv.v1_1.profile-schema",
        "odpv",
        "schema",
        "odpv/data/v1_1/schema/odpv.profile.schema.json",
        "Bundled draft ODPV 1.1 interoperability-profile validation schema.",
    ),
    (
        "okf.spec",
        "okf",
        "reference",
        "okf_spec.md",
        "Reference pointer for OKF v0.1 adapter support.",
    ),
    (
        "generation.prompt.system",
        "generation",
        "prompt",
        "generation/data/prompts/system.md",
        "System prompt for local LLM generation of ODP standards artifacts.",
    ),
    (
        "generation.prompt.odps_data_product_fragment",
        "generation",
        "prompt",
        "generation/data/prompts/odps_data_product_fragment.md",
        "Prompt for generating ODPC product reference fragments from source docs.",
    ),
    (
        "generation.prompt.odps_product_facts",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_facts.md",
        "Prompt for extracting ODPS product facts from source docs.",
    ),
    (
        "generation.prompt.odps_product_minimal_yaml",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_minimal_yaml.md",
        "Prompt for generating minimal full ODPS product YAML from facts.",
    ),
    (
        "generation.prompt.odps_product_merge_facts",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_merge_facts.md",
        "Prompt for merging ODPS product fact chunks from long sources.",
    ),
    (
        "generation.prompt.odps_product_component_draft",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_component_draft.md",
        "Prompt for drafting requested ODPS product components.",
    ),
    (
        "generation.prompt.odps_product_assemble_yaml",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_assemble_yaml.md",
        "Prompt for assembling full ODPS product YAML with drafted components.",
    ),
    (
        "generation.prompt.odps_product_repair_yaml",
        "generation",
        "prompt",
        "generation/data/prompts/odps_product_repair_yaml.md",
        "Prompt for repairing ODPS product YAML after validation errors.",
    ),
    (
        "generation.prompt.odpc_use_case_fragment",
        "generation",
        "prompt",
        "generation/data/prompts/odpc_use_case_fragment.md",
        "Prompt for generating ODPC use case fragments from source docs.",
    ),
    (
        "generation.prompt.odpc_objective_fragment",
        "generation",
        "prompt",
        "generation/data/prompts/odpc_objective_fragment.md",
        "Prompt for generating ODPC objective fragments from source docs.",
    ),
    (
        "generation.prompt.odpc_signal_fragment",
        "generation",
        "prompt",
        "generation/data/prompts/odpc_signal_fragment.md",
        "Prompt for generating ODPC signal fragments from source docs.",
    ),
    (
        "generation.prompt.odpg_graph_yaml",
        "generation",
        "prompt",
        "generation/data/prompts/odpg_graph_yaml.md",
        "Prompt for generating ODPG graph YAML from generated fragments.",
    ),
)

_RESOURCES = [_resource(definition) for definition in _RESOURCE_DEFINITIONS]


def list_resources() -> List[Resource]:
    """List bundled SDK resources for tools and AI agents."""
    return list(_RESOURCES)


def get_resource(resource_id: str) -> Resource:
    """Return a bundled SDK resource by id."""
    for resource in _RESOURCES:
        if resource.id == resource_id:
            return resource
    raise KeyError(f"Unknown Open Data Products resource: {resource_id}")
