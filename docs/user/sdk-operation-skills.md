# SDK skills by task

Use a single operation for a specific question. Each of the five end-to-end reviews includes its own instructions and example inputs.


## Product and catalog inspection

- [Fingerprint a product definition](../../skills/fingerprint-product-definition/SKILL.md)
- [Explain an unfamiliar product definition](../../skills/explain-product-definition/SKILL.md)
- [List the files referenced by a catalog](../../skills/list-catalog-references/SKILL.md)
- [Count the contents of an ODPC catalog](../../skills/summarize-catalog-inventory/SKILL.md)
- [Look up catalog modeling guidance](../../skills/find-catalog-modeling-guidance/SKILL.md)

## Data contracts

- [Extract the field list from a contract](../../skills/extract-contract-schema/SKILL.md)
- [Locate contracts referenced by a product](../../skills/locate-product-contracts/SKILL.md)
- [Draft an ODPS product from an ODCS contract](../../skills/draft-product-from-contract/SKILL.md)
- [Run a static product audit](../../skills/audit-product-definition/SKILL.md)
- [Summarize product and contract evidence](../../skills/report-product-contract/SKILL.md)
- [Check product and contract alignment](../../skills/check-product-contract-alignment/SKILL.md)

## DPROD exchange

- [Check a DPROD exchange file](../../skills/validate-dprod-exchange/SKILL.md)
- [Turn a DPROD record into an ODPS draft](../../skills/draft-product-from-dprod/SKILL.md)

## Product graphs

- [Trace one product’s graph connections](../../skills/trace-graph-neighborhood/SKILL.md)
- [Prepare context for one graph node](../../skills/prepare-graph-context/SKILL.md)
- [Convert GraphML into ODPG YAML](../../skills/convert-graphml-to-odpg/SKILL.md)

## Vocabulary and interoperability

- [Inventory a controlled vocabulary](../../skills/summarize-vocabulary/SKILL.md)
- [Find candidate vocabulary terms](../../skills/search-vocabulary-terms/SKILL.md)
- [Resolve a phrase to a vocabulary term](../../skills/resolve-vocabulary-alias/SKILL.md)
- [Check a proposed graph relationship](../../skills/check-vocabulary-relationship/SKILL.md)
- [Explain a canonical modeling term](../../skills/explain-vocabulary-term/SKILL.md)
- [Check a vocabulary mapping profile](../../skills/inspect-vocabulary-profile/SKILL.md)
- [Map an ODPV term to DCAT](../../skills/map-term-to-dcat/SKILL.md)

## Knowledge bundles

- [Check a knowledge bundle for broken references](../../skills/check-knowledge-bundle/SKILL.md)
- [Inventory a knowledge bundle](../../skills/summarize-knowledge-bundle/SKILL.md)
- [Prepare knowledge concepts as generation inputs](../../skills/prepare-knowledge-sources/SKILL.md)
- [Export an ODPC catalog as a knowledge bundle](../../skills/export-catalog-knowledge/SKILL.md)

## Recipe operations

- [Check an ODPR recipe before handoff](../../skills/check-recipe-definition/SKILL.md)
- [Find a packaged recipe starter](../../skills/find-recipe-starter/SKILL.md)
- [Initialize a catalog recipe workspace](../../skills/initialize-catalog-workspace/SKILL.md)

## End-to-end reviews

- [Turn a business brief into a reviewed ODPS draft](../../skills/business-brief-to-reviewed-product/SKILL.md) — Deliver the generated YAML, schema result, source-backed business purpose and a short decision list for the owner.
- [Prepare an ODCS-to-ODPS review pack](../../skills/contract-to-product-review-pack/SKILL.md) — Deliver the product YAML, source contract identifier, extracted field inventory, reference-resolution result and validation outcome.
- [Review the impact of a product change](../../skills/graph-impact-review/SKILL.md) — Deliver affected incoming relationships, relevant governance findings and a compact context packet for the reviewer.
- [Build a browsable catalog and a knowledge handoff](../../skills/catalog-to-knowledge-handoff/SKILL.md) — Deliver the validated catalogue, HTML view, knowledge bundle and any broken-link warnings.
- [Review a DPROD-to-ODPS exchange end to end](../../skills/review-dprod-to-odps-exchange/SKILL.md) — Deliver DPROD conformance findings, the selected IRI, generated YAML and ODPS validation outcome.

## How the commands were selected

The review covered 173 command paths in the SDK main-branch parser, including its platform adapters, plus positional operations in the [CLI command reference](cli-command-reference.md). The runnable examples above target public SDK 0.9.0. Several commands can contribute to a single useful result, such as a contract-backed product draft with resolved references.

| Command families reviewed | Where the work belongs |
| --- | --- |
| Product, validate, summary, explain, refs, generate, DPROD validation | The inspection, contract and exchange skills above. A business owner reviews generated access terms and other assumptions. |
| ODPC, ODPG, ODPV, OKF, recipe | The catalog, graph, vocabulary, knowledge and recipe skills above. Look up one term or produce a complete catalog handoff. |
| Portfolio, catalog, handover | Existing portfolio intake and discovery skills cover source evidence. Other candidates include comparing two catalog revisions and checking a delivery handover before sharing it. |
| AWS, Databricks, DataHub, OpenMetadata, Jira, Semantics | Use the corresponding adapter or plugin skills for platform work. Examples include tracing DataHub lineage, comparing OpenMetadata product fields and assigning vocabulary concepts. These depend on the target platform and available access. |
| Config, connect, diagnostics, manifest, resources, serve, skills, storage | Environment setup and discovery are prerequisites in install guides. A useful standalone support task would collect a version and connection diagnostic for a failed setup. |
