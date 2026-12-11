# Semantics plugin: concept search and payload analysis

- Status: initial extension implemented locally; development draft, no release commitment
- Date: 2026-12-08
- Scope: optional SDK plugin, vocabulary search and JSON payload analysis

For the commercial product, assistant skills and shared setup requirements, see the [commercial plugin skills plan](commercial-plugin-skills-plan.md).

This initial plan records earlier design choices and is not the current behavior
contract. The implementation now supports automatic proposals, optional LLM
assessment and multiple ODPS semantic document formats. For current commands,
formats and limitations, see [Semantics extension](../user/semantics.md).

## Purpose and outcome

Data product teams need a practical way to discover shared concepts and explain
what payload attributes mean. The proposed Semantics plugin searches configured
vocabulary services and proposes vocabulary concepts for attributes observed in
a JSON example. It returns inspectable evidence for review; a matching label,
ranking score or example value does not establish semantic equivalence.

The plugin is general-purpose. A separate Health Data Interoperability plugin
could later use its capabilities alongside domain-specific standards and
profiles; healthcare transformation and conformance are not part of this plan.
The plugin is also distinct from the proposed
virtual interoperability layer, which
could eventually consume reviewed semantic information.

## First release: two workflows

### 1. Search for concepts

Given a term, query an explicitly configured vocabulary service and return a
bounded list of candidates. Preserve the concept URI, label and language,
definition and language when available, graph, match type and service ranking.
Missing definitions stay missing. Report empty results separately from a failed
or partial search. Show which configured service produced the results.

The initial service adapter targets the supplied HTTP API contract:
`GET /search?term=...`, returning a JSON array of `uri`, `label`,
`label_language`, `graph`, `definition`, `definition_language`, `match_type`
and `score`. The supplied example points at a CSC Rahti-hosted API backed by
Fuseki and includes AGROVOC, NALT and YSO results. Its live availability,
access conditions, supported parameters, ranking method, version information,
and operational ownership are **not verified**. Configure the base URL rather
than assuming this endpoint is a permanent public service. Whether CSC hosts a
long-term vocabulary service is an open question, not a dependency or decision.

Identical URIs appearing in several graphs are not separate concepts merely
because they appear in different graphs. Group identical URIs for presentation
while retaining each graph and its associated evidence; do not merge different
URIs solely because their labels match. Preserve ranking as a service-provided
ordering signal, not as a probability or a cross-service comparable score.

### 2. Analyze an example JSON payload

Accept `--payload <file.json>` and examine the observed JSON structure locally.
For each observed leaf attribute, derive a stable JSON Pointer (RFC 6901), its
observed JSON types, and search terms from its property name. Preserve parent
path as local review context. Split common camelCase, snake_case and kebab-case
names into words; keep the original spelling. Do not infer that a name is an
established definition. Record the exact query used for each search.

Proposed traversal contract:

- Accept a top-level object or array. Traverse nested objects and arrays.
  Represent an array element with the literal `*` in a separate display path,
  but use a valid JSON Pointer to an actually observed representative element
  for each finding. Group equivalent array-element paths using a documented
  structural path in which array indices become `*`; object keys are escaped so
  they cannot be confused with array markers. Include the observed pointer and
  structural path in the report.
- Merge observations for the same structural path across array elements and
  retain all observed types, including `null`. A scalar array is an attribute
  at its array property, with element types reported. Empty objects and arrays
  are reported as unassessed containers, not silently counted as mapped fields.
- Record duplicate JSON keys as an input error rather than silently accepting
  whichever value the parser retains. Invalid JSON, unsupported scalar roots,
  unreadable files and exceeded limits are explicit errors.
- Analyze only fields actually present in the supplied sample. Missing fields,
  optionality, units, business rules and the meaning of a complete production
  schema cannot be inferred from one example.

Search candidates for each distinct attribute using the normalized attribute
name. Show the service match type, definition and source for each candidate,
and a short deterministic reason describing the actual lexical match. The
first version does not choose or approve a concept automatically. Each field is
`needs_review`, `no_candidates`, `not_searched` or `search_failed`; a failed
service request is never represented as a finding of no matching concepts.
For ambiguous names such as `id`, preserve all returned candidates up to the
limit and make the need for contextual review explicit.

The report is a separate proposal artifact; analysis does not modify the input,
an ODPS document, a vocabulary, or any external service. It must not report
candidate coverage as verified semantic coverage or validated mappings. The
ODPS draft makes the next step part of the product workflow: use reviewed
decisions to prepare a separate payload semantic artifact and a draft ODPS
profile referencing it, as described below.

## Proposed user interface

The SDK exposes these commands when the separate extension is installed:

```sh
open-data-products semantics search --term "wheat" --json
open-data-products semantics analyze --payload ./payload.json --json
open-data-products semantics analyze --payload ./payload.json --output ./semantics-report.json
open-data-products semantics export --report ./semantics-report.json --decisions ./review.json --artifact ./semantics/payload-semantics.json --snippet ./semantics/odps-snippet.yaml
```

Expose the same underlying operations as a small Python API. Return a versioned,
machine-readable report, with an abbreviated human-readable CLI rendering.
`--output` writes only to the explicitly requested path and refuses to overwrite
an existing file. `--json` prints JSON to stdout; diagnostics go to stderr.
Together they write the report and also print it to stdout.

The existing [plugin setup hook](../user/plugin-setup.md) discovers installed
distribution metadata and can run a selected plugin's configuration callable.
It does **not** register CLI commands, Python APIs, or MCP tools. To deliver the
commands above, implement and test an explicit SDK-to-plugin integration
contract, including missing-plugin diagnostics and compatible-version handling.
Keep `open-data-products` as the unified console script; do not add another
console-script entry point. The setup hook alone is not an implementation of
this command integration. Package name, distribution, version compatibility and
commercial licensing are decisions for implementation, not existing features.

MCP exposure is a later phase: the current setup hook does not provide it.
Any eventual read-only search or analysis tool must follow the SDK MCP registry,
safe-class and agentic-pattern tests, return bounded results, and not expose
absolute local paths or complete payloads. Agent access is a goal, not a claim
that an MCP integration exists in version one.

## Report contract

Define a versioned JSON schema and examples before implementing the API. The
report should contain:

- `report_version`, operation, timestamp, plugin version and a logical input
  identifier; never embed an absolute local path in the report.
- Scope: sample-only, input digest if explicitly enabled, observed field and
  container counts, traversal/search limits and any truncation. Avoid implying
  a schema or complete dataset was inspected.
- Service identity and endpoint identifier, when available a vocabulary or
  dataset version, and retrieval time. Mark unavailable version information as
  unknown; record graph URIs independently from concept URIs.
- Per field: valid observed JSON Pointer, structural path, observed types,
  normalized query, status, candidates, evidence and any caveats. Preserve
  `null` for absent definitions; distinguish omitted or unsupported service
  fields from an empty result.
- Summary counts for reviewed-needed, no candidates, failed and not searched,
  plus partial/truncated indicators. No automatic approval or overall quality
  score. Do not persist example values or raw payload bodies.

Example shape (fictional URI, for illustration only):

```json
{
  "report_version": "1.0",
  "scope": "observed_sample_only",
  "fields": [{
    "pointer": "/order/total",
    "structural_path": "/order/total",
    "types": ["number"],
    "query": "total",
    "status": "needs_review",
    "candidates": [{
      "uri": "https://example.org/concept/total",
      "label": "total",
      "definition": null,
      "graphs": ["https://example.org/vocabulary"],
      "match_type": "exact",
      "service_score": 100,
      "reason": "The service reported an exact label match for 'total'."
    }]
  }]
}
```

The example omits required provenance and summary fields for readability; it
is not the final schema. It illustrates a lexical match, not proof that the
concept is the intended order total. A deterministic local result is reproducible
given the same input and captured service responses; a live vocabulary may
change, so a repeated remote search need not produce the same result.

## Privacy, configuration and boundaries

Payload contents can be sensitive, and attribute names themselves can disclose
information. The user explicitly runs analysis knowing that normalized attribute
names are sent to the configured service. Display the destination and the kind
of information sent in setup and command help. The first version does not send
example values, full paths, payload bodies or context to the service or an LLM;
it also does not persist or log values. Field paths remain in the local report
and should be treated as potentially sensitive. Configure endpoint and network
timeouts locally; use existing environment-variable or Keychain references for
credentials if authentication is needed, never literals in repository files or
logs. Verify the actual service's authentication contract before implementing it.

No network call occurs during installation, plugin discovery or configuration
inspection. Explicit search and analysis commands are online operations; a
service failure produces a clear error or a partial report with failed fields.
Set documented limits for input size, nesting depth, array observations,
distinct fields, searches, response size, candidates, and total request time;
report what was truncated or skipped. Do not follow redirects to unexpected
destinations or fetch concept URIs automatically. No telemetry is included.

## ODPS 4.3 development draft: product application

The [ODPS 4.3 Data Semantics development specification](https://opendataproducts.org/semantics/#data-semantics)
is the design target, but is unreleased and can change. Pin the exact draft
schema and source revision used for any development validation and clearly
label output as draft. Do not change or claim compatibility with released 4.2.

The draft defines optional `product.semantics`. It contains
`productSemantics`, `payloads`, or both; a `payloads` collection must include
`default`. Payload profiles can contain a semantic document inline using a
declared `format` and optional `spec`, or reference a separate semantic document
or complete profile using a standalone `$ref`. A payload profile can also wrap
an `artifact` and optional `assessment`. The optional `sources` identifies
systems used to support descriptions. A Data Access profile may explicitly
reference a named payload profile, or use operation bindings. These are ODPS
containers and associations; they do not prescribe how an individual JSON
attribute maps to a vocabulary concept inside a semantic document.

Target the complete user journey, in three distinct artifacts:

1. **Analysis report:** observed JSON paths, candidate concepts and unresolved
   fields. This is a proposal, not an ODPS semantics artifact or an assessment.
2. **Reviewed semantic document:** an explicitly selected set of field-to-concept
   decisions, derived from the report and carrying paths, concept URIs, source
   provenance and review status. For the first version, define and document a
   small versioned plugin-owned `application/json` representation, including
   array path semantics. It is one supported semantic document format, not a
   field-mapping vocabulary prescribed by ODPS. Never represent unreviewed
   candidates as confirmed mappings; unresolved fields remain explicit.
3. **ODPS draft snippet:** propose a `product.semantics.payloads.default` profile
   pointing to that separate document. The user can inspect and apply it to a
   4.3 development product. Preserve existing product semantics and profiles;
   never overwrite or merge into a product automatically. An existing `default`
   requires an explicit user's choice, and a named profile does not remove the
   requirement for `default`. Do not guess a Data Access profile or operation
   selector from sample JSON. Produce an access binding only when the user
   explicitly identifies the target interface and payload profile; operation,
   status and media type selectors require explicit input, not inferred facts.

Illustrative snippet, not a claim that the file or vocabulary exists:

```yaml
product:
  semantics:
    payloads:
      default:
        $ref: ./semantics/payload-semantics.json
```

The relative reference is resolved against the document containing it, so a
snippet copied into a different product location may need a different path.
Standalone `$ref` objects have no sibling fields. The referenced JSON file must
be a semantic document, not merely the candidate report. Establish how format
is identified for referenced artifacts before output; the draft's inline form
can explicitly declare `format: application/json` and embed the document as
text under `spec` if preferred. Require a clear choice of target location.

For the first version, implement a local review-decision file and an explicit
export command producing the semantic document and snippet at user-selected
paths. Export is opt-in and refuses overwrites by default; it never publishes or
modifies the source product. Validate the generated ODPS wrapper against the
pinned local development schema, separately validate the plugin's semantic
document against its own schema, and report precisely which checks ran. These
checks do not establish the correctness of the semantic mappings. Do not fetch
remote schemas or arbitrary `$ref` targets automatically. Pinning, a review-file
schema, and handling of changed draft versions must be decided before release.

An ODPS assessment is separate from the artifact: the draft permits a wrapper
with `artifact`, optional `artifactVersion` and optional `assessment`, including
an optional report reference. Do not generate scores or claim human approval as
a side effect of candidate search. Any future assessment must identify its
method, sample scope, artifact version and time as applicable; omitted metrics
mean not assessed, not zero. Bindings and references do not prove that an API
operation exists or serves the described payload.

## Explicitly outside version one

- Direct Fuseki/SPARQL adapter, vocabulary editing, automatic vocabulary
  downloads, generic remote schema resolution, and a hosted vocabulary service.
- Multilingual translation, automatic concept approval, automatic mapping, and
  automatic modifications to a source ODPS product. The extension now offers
  explicitly requested LLM candidate suggestions for ambiguous two-stage searches;
  those suggestions are uncalibrated and require review.
- Data transformation, FHIR/EHDS profiles or conformance claims; broad
  cross-standard alignment and operational data validation.
- MCP registration, quality scoring, background processing and telemetry.

These are candidates for later evaluation, not promised features. In particular,
data values may be useful evidence in future, but require an explicit privacy
and consent design before any external transmission.

## Implementation sequence and acceptance

1. **Confirm the service contract.** With authorized access, verify the HTTP
   response and error shapes, paging or result limits, language behavior,
   authentication and vocabulary provenance. Record findings and unknowns; do
   not make service access or permanent hosting assumptions. Use synthetic terms
   for optional live checks.
2. **Define contracts and SDK integration.** Specify plugin configuration,
   service adapter, report schema, bounded inputs and the unified CLI bridge.
   Confirm package ownership and supported SDK versions. Verify setup discovery
   does not import or execute plugin code until explicitly selected.
3. **Implement concept search.** Add the HTTP adapter, normalized results,
   explicit error handling and Python/CLI operations. Fixture tests cover missing
   definitions, same URI in multiple graphs, different URIs with the same label,
   ordering, empty results, malformed responses, authentication failure, timeouts
   and service failure. Mock network calls in automated tests.
4. **Implement payload analysis.** Add bounded local traversal, deterministic
   query construction and proposal reports. Test nested objects, arrays with
   different structures, scalar arrays, empty containers, nulls, mixed types,
   JSON Pointer escaping, duplicate keys, malformed input, limits, ambiguous
   names, no candidates and partial service failures. Assert values and full
   paths are not sent over the network and values are absent from output/logs.
5. **Review and prepare ODPS draft output.** Specify a decision-file schema,
   separate versioned semantic document and draft snippet. Check explicit
   accept/reject/unresolved decisions, paths, provenance, no unreviewed mappings,
   default and named-profile handling, no automatic access associations,
   overwrite protection, pinned schema validation and reference base behavior.
   Confirm the selected 4.3 development schema revision and document its limits.
6. **Verify end to end.** Test missing and incompatible plugin diagnostics,
   setup, CLI help, JSON schema, stdout/stderr, output overwrite behavior and
   Python API. Use a synthetic payload and mocked service for CI; run an
   explicitly authorized live smoke test only after access is confirmed. Record
   the actual command, service, scope and outcome. Run the repository's required
   pre-commit checks and any plugin-specific test suite.

Version one is ready for review when both search and analysis run through the
unified CLI, reviewed decisions can explicitly produce a separate semantic
document and ODPS 4.3 development snippet, the JSON report clearly identifies
candidates and unresolved fields, service and privacy boundaries are documented,
partial results are distinguishable from success, and tests demonstrate the
behavior above. A later semantic accuracy
evaluation requires a reviewed reference set; passing these checks alone does
not establish accuracy or suitability for a particular domain.

## Decisions still needed

- Who operates the initial service, who has access, and which vocabularies and
  versions does it actually expose? Can it support bounded responses and the
  search behavior required here?
- How should the SDK register optional plugin commands and establish compatible
  plugin versions? What package and ownership model will be used?
- Which domains and representative synthetic payloads should guide evaluation?
- What review-decision and plugin semantic-document schemas should be used, and
  which exact ODPS 4.3 development revision should be pinned? How will the
  implementation adapt to changes before an ODPS release?
