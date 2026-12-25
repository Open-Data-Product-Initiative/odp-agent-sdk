# Semantics extension

The separately installed Semantics extension searches a vocabulary service,
analyzes attributes observed in a JSON example and exports generated mappings
with an ODPS 4.3 **development** snippet. The SDK command bridge does not
install or load the extension automatically. Install [Open Semantics](https://github.com/Open-Data-Product-Initiative/open-semantics) into the SDK environment from its independent repository:

```sh
python -m pip install "git+https://github.com/Open-Data-Product-Initiative/open-semantics.git@48809c1716bbda2da5ea207649e9f4d1cd65888f"
python -m open_data_products_semantics.example wheat
```

The local example returns the sample candidate URI `https://example.org/crops/wheat`. Try `unknown` to see an empty candidate list. No vocabulary service or license is needed for this example. For live search, follow the connection setup below. The [extension usage guide](https://github.com/Open-Data-Product-Initiative/open-semantics/blob/main/docs/usage.md) is maintained alongside the implementation.

Configure the plugin-owned vocabulary connections:

```sh
open-data-products semantics config setup --cache-workspace .
open-data-products semantics config test --cache-workspace . --term test --json
```

The test sends the supplied term to the configured REST endpoint and, if present, the SPARQL endpoint. It reports each result independently and returns a nonzero exit status if either configured service fails. A successful response may contain no matching concepts.

The setup writes `.open-data-products/plugins/semantics/config.yaml` in the selected workspace. For example:

```yaml
version: 1
plugin_id: semantics
settings:
  connections:
    default_connection: semantics
    profiles:
      semantics:
        base_url: https://skosmosapi-git-skosmos.2.rahtiapp.fi
        sparql_url: https://fuseki-skosmos.2.rahtiapp.fi/ds/sparql
        read_only: true
        http:
          timeout_seconds: 60
          retry_delay_seconds: 1
        search_time_limit_seconds: null
        auth:
          type: bearer_token
          required: false
          token:
            source: env
            name: SEMANTICS_API_TOKEN
```

To copy a legacy profile from `connections.yaml` without changing the source, use `open-data-products semantics config migrate --config connections.yaml --cache-workspace . --connection semantics`. Existing legacy profiles remain usable when no plugin-owned connections are configured. The plugin-owned profiles take precedence and a missing profile does not fall back to the legacy file. Shared SQLite storage stays in the selected `connections.yaml`. See [SDK and plugin configuration](plugin-configuration.md).

The URL comes from the supplied service example; its availability, permissions,
terms, vocabulary versions and ranking behavior have not been verified. Use a
service you are authorized to query. The API must expose `GET /search?term=`
and return a JSON array of concept records. Setup includes an optional API token
reference even when the service currently accepts unauthenticated requests:

```yaml
    auth:
      type: bearer_token
      required: false
      token:
        source: env
        name: SEMANTICS_API_TOKEN
```

With `required: false`, an unset environment variable means no token is sent; if
the variable is set, its value is sent as a bearer token. Set `required: true`
when authentication is mandatory. Use `open-data-products config credentials
set --name SEMANTICS_API_TOKEN` to store the token through the SDK's existing
credential workflow; do not put the value in any YAML configuration file.

The same profile contains both endpoint URLs. A bearer token for the search API
is not sent to the SPARQL endpoint; when SPARQL requires authentication, define
`sparql_auth` using the same credential-reference format as `auth`.
Keychain references follow the existing connection configuration format. Tokens
are resolved only when making a request; only references belong in YAML. TLS is
verified by default; HTTP requires `http.allow_insecure_http: true` in the
profile. Use `open-data-products semantics config setup --connection NAME` to edit an existing plugin profile.

## Search and analyze

```sh
open-data-products semantics search --term wheat --json
open-data-products semantics analyze --payload payload.json --output report.json
```

To produce an updated ODPS 4.3 development product in the same analysis, pass
the existing ODPS document with `--product` and a new output path:

```sh
open-data-products semantics analyze --payload payload.json \
  --product product.yaml --odps-output product-with-semantics.yaml \
  --output report.json
```

The generated product lists the vocabulary services used in
`product.semantics.sources`. Each service has an ID, name, type and API URL.
Inline payload artifacts refer to these IDs. External artifact references
remain standalone. The assessment report distinguishes service and cached
results and identifies the model and configured generation provider.
For products saved against the earlier 4.3 draft, move each source map key
into the corresponding list item as its `id` before analysis.

The detailed JSON artifact produced by analysis (format version 1.1) starts with an optional dataset
description and a `fields` array. Each entry pairs the original payload field
and its path with its dataset description, mapping status and matched concept.
The concept includes its vocabulary label, URI and returned definitions.
An unresolved field has a null matched concept. A selected concept with no
returned definition is explicitly marked `none_returned`. Proposed mappings
remain proposals. This is the plugin's JSON format inside the ODPS envelope.

Use `--payload-schema payload.schema.json` with `analyze` or `export` to
supply dataset meanings from JSON Schema `description` annotations. For
example, an array of records can document its rate field at
`items.properties.rate.description`. The exporter reads descriptions along
inline `properties` and `items` paths for observed fields. It does not resolve
references or select schema composition branches. Missing descriptions remain
null. Providing this file supplies export metadata; its contents are not sent
to the vocabulary or model services. The detailed JSON keeps the mappings and unresolved
paths for programmatic use. Export also accepts the earlier 1.0 artifact.

Inline JSON semantics is the default. `--placement inline|external` selects
where the semantic document goes; `--format` selects its ODPS media type.
For example, to reference an external Turtle document, add
`--placement external --format text/turtle`. The document name is derived from
`--output`; `--artifact` can select a different path.
The original ODPS file is preserved. The updated file must be in the original
file's directory so existing relative references keep their meaning; JSON
output is selected by a `.json` extension, otherwise YAML is written. Both
input and output are structurally checked against the bundled development
schema without fetching external references. Existing default payload
semantics or a referenced `product.semantics` object are not overwritten.

Use `--connection NAME` to select a plugin profile and `--config PATH` to select
the SDK storage configuration file. The same `--config` supplies legacy profiles
when no plugin-owned connections exist. Both commands contact the configured service. Search sends the term;
analysis sends normalized attribute names and, with `--llm`, model-suggested
alternative terms. These terms can themselves be sensitive. Payload values and
full field paths are not sent to vocabulary services. Reports
contain local paths within the JSON structure, so handle them as potentially
sensitive. No values or input document bodies are written to reports.

## Two-stage search and optional LLM assessment

Use a SPARQL connection to check exact SKOS `prefLabel` values first. The
default language is English; choose another language tag with `--language`.
Only fields with no exact result use the broader `/search` endpoint:

```sh
open-data-products semantics analyze --payload payload.json \
  --language en --output report.json
```

For each unique term, the first phase queries the configured SPARQL endpoint; uncached terms are grouped into batches of up to 10, while a single remaining term uses an individual query. The same batching applies to LLM-suggested alternatives. Cached entries and offline mode retain their existing per-term behavior.
The second phase calls `/search` only when no exact label was returned. If the
SPARQL query fails, the broader search is attempted but the report is marked
partial. Exact results can include multiple distinct concepts; a single exact
label is still an automatically generated candidate, not an approved mapping. The
exact phase searches preferred labels in the selected language only; a missing
match in that language does not prove there is no matching concept.

The separately installed and activated [professional Semantics extension](https://github.com/Maysano/professional-semantics) is required for `--llm`. Add `--llm` to assess ambiguous exact results and broad-search results with the
SDK's configured model. When the caller supplies domain context or product details,
the model also checks single exact matches against that context. `--llm` also enables an extra search round. For fields
without candidates, or whose candidates the model
rejects, it suggests at most two alternative search terms per field.
The extension searches each alternative against the same configured vocabulary
service: exact SPARQL first, then broad search if needed. Expansion batches up to
ten uncached exact terms in each SPARQL request. Each term keeps its own candidate
limit and cache entry; a failed batch falls back to individual exact searches.
Identical simultaneous searches within an analysis share an in-flight request.
Broad searches use the configured REST worker limit (one by default) and reuse the same
vocabulary cache. The model then
assesses any newly found candidates. Model-generated terms are search queries,
not concept identifiers or definitions. The payload snapshot alone is sufficient
as analysis input: the extension builds bounded model context from observed
field paths and types, without sending sample values. Optionally supply
`--context` or a `--product` containing product name, description or value
proposition to add domain and purpose:

```sh
open-data-products semantics analyze --payload payload.json --llm --output report.json

# Or add a known domain context:
open-data-products semantics analyze --payload payload.json \
  --llm \
  --context "Weather station observations, including wind speed" --output report.json
```

Without `--llm` the model is never called. With it, the explicit context,
ambiguous or unmatched field paths, names, types and bounded candidate labels, definitions
and graph identifiers are sent to the configured provider. Input values and the
full payload are not sent. Treat context and field paths as potentially
sensitive; choose an appropriate provider. Requests contain at most ten fields
and 50 candidates; definitions are bounded. Candidate and context content are
untrusted. The model classifies suitability and semantic relation separately;
only a suitable candidate with an equivalent relation can be proposed. A
related but unsuitable candidate is retained as review evidence, not selected.
Missing or inconsistent structured responses cannot create a proposal. The
model gives a reason and an uncalibrated 0–100 estimate for a selected
candidate; an estimate is not used as an automatic cutoff. This is not a
measured probability or an approved mapping. A failed or invalid assessment is
marked failed and makes the report partial; other valid assessments in the same
response are retained. If the whole response cannot be parsed or the model
request fails, all fields in that request are marked failed. The resulting mappings can be exported automatically; model estimates and their
uncalibrated status remain visible. An explicit decisions file is optional. No aggregate ODPS `mappingConfidence`
is generated from model estimates.

### Build context from documents

Create a reusable, source-backed context before analyzing a payload:

```sh
open-data-products semantics context \
  --source-dir ./context-documents \
  --output derived-context.json
open-data-products semantics analyze --payload payload.json --llm \
  --derived-context derived-context.json --output report.json
```

Put the documents together in the folder, including any documents referenced by
a graph. The builder discovers supported files recursively, but does not follow
graph references outside that folder. It reuses
the SDK source-document extractor, including embedded PDF text where available;
it does not perform OCR. Unreadable or empty documents fail rather than being
silently omitted. Source text is sent to the configured model and may contain
sensitive information. Every supported file in the folder is sent, so keep
payload files or other private files elsewhere unless that is intended. Hidden
files are ignored; unsupported formats and symbolic links are recorded in the
artifact and reported by the CLI. Save generated context outside the input
folder to avoid treating an earlier output as a source in a later run.

Supported source types include text (`.txt`, `.md`), JSON and YAML, CSV,
Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), email (`.eml`, and
`.msg` with the optional email extra), and PDFs with extractable embedded text.
Text-based knowledge graphs (`.jsonld`, `.ttl`, `.nt`, `.nq`, `.trig`, `.rdf`,
`.owl`) must be UTF-8. Image files and scanned PDFs have no OCR extraction;
if present, they cause an explicit no-extractable-text error. The SDK's CSV
extractor includes at most 50 rows, which must be considered when choosing
source material.

The model is prompted to explain the domain, product purpose, use cases,
terminology, relationships and uncertainties, distinguish stated information
from inference, mark missing information as not established, and cite source
quotations for stated and inferred claims. Missing information can be recorded
without fabricating a quotation. The builder checks the format and
that each quotation appears in its cited source, resolving whitespace-only
differences to an exact source substring. It does not prove the model's
interpretation. After one correction attempt, any unsupported statements or
citations are discarded and recorded; analyses using that context are marked
partial. Review the JSON before reuse. The output contains source paths,
hashes, quotations and derived statements. It is not a verified knowledge graph.
At most 20 files, 5 MiB per file and 100,000 extracted characters are accepted;
the rendered context is limited to 2,200 characters. If the full result is
longer, the artifact keeps every statement but marks how many were omitted from
the analysis context; the analysis report records the truncation. The `context` command uses
the same configured model and professional authorization as `--llm`. Existing
`--context` and product-metadata handling remain available; `--derived-context`
requires `--llm` and cannot be combined with `--context`.

The derived text reaches the current candidate assessment and alternative-term
suggestion workflow; it does not yet change the initial exact or REST searches.
Each referenced source's text is used only when present in the input folder.

The `llm_context` report field states whether only the payload structure or
also an explicit/product context was used, how many fields fit in the bounded
context, and whether it was truncated. Truncation makes the report partial.
Field names and types alone may not reveal the domain, units or meaning of an
abbreviation; model suggestions remain proposals and must be verified against
the vocabulary and actual data product context.

Each field has `needs_review`, `no_candidates`, `search_failed`, or
`not_searched` status. Each alternative search records its query, status,
candidate URIs, search stage, retrieval time and available cache metadata.
If an initially rejected field is reviewed again after expansion, the initial
assessment is preserved as `initial_llm_assessment` alongside the final one.
Candidates carry `discovery` entries recording the actual query and whether they
came from `direct_exact`, `direct_broad`, `llm_suggested_exact` or
`llm_suggested_broad`. These record the search path, not proof of semantic
correctness. Each discovery entry preserves its own available match assessment;
its `label_similarity` compares the candidate label with that entry's query,
which for an alternative search is not the original field name. A candidate
can have multiple discovery entries. Failed alternative
searches and invalid model suggestions make the report partial. Results carry the source graph, label, optional definition,
match type and score when provided by the service. Scores are service ranking,
not probabilities or evidence of semantic equivalence. Duplicate concept URIs
are grouped while retaining graph evidence. Empty containers and truncated
analysis are reported; only fields observed in the sample are covered. Limits:
2 MiB input and service response, 30 nesting levels, 100 elements per array,
200 distinct fields and 50 candidate URIs per search. The semantics connection
defaults to a 60-second per-request HTTP timeout; `http.timeout_seconds` can set
any positive value up to 300 seconds. Initial searches are sequential and have
no overall time limit unless configured. LLM-suggested searches run at most three
at a time and are bounded by
two alternatives per field; they do not share the initial phase's deadline.
The full LLM workflow can therefore take considerably longer than 60 seconds.
Failures or skipped
searches produce a partial report and nonzero exit code; do not read a failed
search as evidence that a concept does not exist.

Choose `--method` for search or analysis: `exact`, `normalized-levenshtein`
(the default), `jaro-winkler`, or `jaccard`. The latter two require the
separately installed, activated [professional Semantics extension](https://github.com/Maysano/professional-semantics). The first compares normalized
labels for equality, the next two measure character similarity, and Jaccard
measures overlap between distinct whitespace-separated tokens. These plugin
methods score returned candidate labels on a 0–100 scale; they do not select the
vocabulary endpoint or alter the exact-then-broad search order. The
[ODPS semantics draft](https://opendataproducts.org/semantics/#data-semantics)
describes informative matching examples, not a mandatory list of algorithms.
Its examples also include embedding cosine similarity and vocabulary mapping
relations; this plugin does not currently implement those as matching methods.
Field names are split at ASCII camel-case boundaries, and underscores and
hyphens become spaces; queries and labels are then normalized with Unicode
NFKC, case folding and whitespace collapsing. The highest score across
available labels is used. Labels over 512 characters are not scored; a missing
score is `null`.

The semantic profile gives each selected mapping `confidence`, the selected
`confidenceMethod`, its discovery methods and whether selection was automatic,
LLM-assisted or explicit. This score compares the **original field name** with
the vocabulary label, even when an LLM proposed an alternative search term.
The separate process report provides candidate evidence, definitions, queries,
per-search label similarities and any LLM assessment. A search similarity can
therefore differ from the mapping score. These are lexical scores, not semantic
correctness, calibrated probability or human approval. Identical labels can
refer to different concepts. Vocabulary service scores and model estimates are
recorded separately.

JSON Pointer identifies a representative observed field. `structural_path`
uses JSON Pointer escapes (`~0`, `~1`) with `*` for array elements and `~2`
for literal `*` in object keys. Scalar arrays use the array property path and
report element types; mixed element shapes are tracked independently. Arrays
and one sample do not establish the complete production schema.

## Automatic ODPS output and optional decisions

Analysis writes a semantic document and a separate ODPS 4.3 development
assessment report. The semantic document uses the selected format. The extension selects a single unambiguous exact match or a
valid model-suggested candidate. It records these as `proposed`, not human
approved. Multiple exact matches without a model selection, unsupported broad
matches, failed assessments and missing matches remain in `unresolved_paths`.
The output is usable as a draft semantic description without a review step; the
report preserves candidate evidence and any uncalibrated model assessment.

By default, JSON export writes one object per observed field. Each object gives
the `source_term`, the vocabulary label in `found_semantic_term`, a
`description`, the concept `url`, and `confidence`, in that order. When a field
name occurs at several structural paths, each occurrence also has a trailing
`source_path`. The description combines the dataset annotation with available
vocabulary definitions. If neither exists, a model explanation for that
selected concept can supply the description. Unresolved fields retain their
dataset description and have null vocabulary label, URL and confidence.

Confidence is the model's estimate of how well the selected concept describes
this field, on a 0–100 scale. It is null when the report has no model estimate
for that field and concept. The report records the model, method and calibration
status. Lexical similarity is recorded separately in the detailed evidence.
For the mapping document with discovery and review decisions, use
`semantics export --json-layout detailed`. Python callers of `export_semantics`
can request the reader format with `json_layout="fields"`; the Python default
remains the detailed document.

To save an external semantic document and a snippet with a relative `$ref`:

```sh
open-data-products semantics export --report report.json \
  --placement external --artifact payload-semantics.json --snippet odps-snippet.yaml
```

For an inline `format: application/json` / `spec` snippet, use:

```sh
open-data-products semantics export --report report.json \
  --placement inline --snippet odps-snippet.yaml
```

Pass `--product product.yaml` to write a new copy of an existing ODPS 4.3
development product with this payload profile. `--snippet` must be in the same
folder as the input product so existing relative references retain their base.
The original file is not changed. An existing default payload profile or an
external semantics object is not replaced; choose a different output workflow.
Without `--product`, the output is a semantics snippet rather than a complete
ODPS product. The output filename must not exist.

The supported `--format` values match the ODPS 4.3 development draft:
`text/turtle`, `application/rdf+xml`, `application/ld+json`,
`application/n-triples`, `application/trig`, `application/n-quads`,
`application/json` and `application/yaml`. Detailed JSON and YAML use the extension's
mapping model; the six RDF serializations use the same field-to-concept mapping
as an RDF graph. The RDF vocabulary is defined by the extension under
`urn:odp-sdk:semantics:v1:`; it is not an ODPS-standardized mapping vocabulary.
Field paths, concept URIs, confidence, discovery methods, selection and
unresolved paths are retained. Detailed evidence and queries remain in the
separate report. Choose an
artifact extension appropriate to the media type, because a standalone external
`$ref` does not carry its media type.

Optionally, supply `--decisions review.json` to replace automatic selection with
explicit decisions. For example:

```json
{
  "version": "1.0",
  "decisions": [
    {"structural_path": "/wheat", "decision": "accept", "uri": "http://aims.fao.org/aos/agrovoc/c_8373"},
    {"structural_path": "/id", "decision": "unresolved"}
  ]
}
```

Accepted URIs must appear in the field's reported candidates. Unlisted,
rejected and unresolved fields remain unresolved. Explicitly accepted mappings
are labeled `accepted`; automatically generated ones are labeled `proposed`.
Neither syntax validation nor an automatic selection proves semantic correctness.
The semantic document uses an extension-defined mapping representation, not a mapping
format prescribed by ODPS. Relative references resolve from the output
snippet's location. The extension does not publish a product or infer Data Access
bindings.

The snippet's semantics object is structurally checked against the bundled ODPS
4.3 development schema snapshot based on revision `c5bb79f` and subsequent
local semantics alignment. The internal mapping object is checked against the
extension's own schema before serialization. The 4.3 draft changes contract
profiles from `contractVersion` and `contractURL` to `version` and `url`;
updating a 4.2 version label alone does not migrate a product. When `--product` is supplied, its
input and output are also checked against the pinned schema. These checks do not
prove semantic correctness, verify access operations or fetch references.
The draft may change. The plugin does not claim ODPS 4.2 compatibility, released
4.3 conformance, completeness, assessed quality or human approval beyond the
explicit decisions supplied by the user.

## Persistent vocabulary cache

Semantics CLI searches, analysis and the independent Semantics MCP server use the SDK's workspace-scoped SQLite cache. Initialize the storage profile before first use:

```sh
open-data-products storage init --workspace . --journal-mode delete
open-data-products semantics analyze --payload sample.json --output report.json
```

For a persistent journal-mode choice and quota, set `storage` in the selected `connections.yaml` as described in [SDK and plugin configuration](plugin-configuration.md). Use `--cache-workspace PATH` to select a different workspace. SQLite starts with a fresh cache; old cache files are not imported, read, changed or deleted. Windows storage is unavailable until ACL checks are verified. The default WAL mode requires an approved SQLite runtime; `delete` selects the rollback journal mode, not WAL.

Successful nonempty results expire after seven days and successful empty results after one hour. Search failures and LLM assessments are not cached. `--cache-ttl` and `--cache-empty-ttl` can lower the applicable TTL when reading; extending a TTL does not revive an entry already expired under the TTL used when it was written. `--refresh` fetches new results, `--offline` uses only fresh cached results and `--no-cache` bypasses persistent storage. `open-data-products semantics cache clear --cache-workspace PATH` clears this workspace's Semantics namespace. An in-flight request may repopulate it after clearing.

Cache keys distinguish the service, term, language, search method, operation, limit, transport and credential context. Credentials and input values are not stored as cache values. Token changes use a separate partition; token revocation is not rechecked on an offline hit. The database is not encrypted, so its private filesystem permissions matter. A missing or incompatible store must first be initialized or migrated. If coordination is unavailable before a search starts, the search fails instead of issuing an uncoordinated request; if storage fails after a successful response, the response is returned with a warning. The cache coordinates concurrent misses across local SDK processes with expiring leases. Exact searches and batches are serialized per endpoint and credential scope so overlapping batches can share results; REST lookups coordinate per request. Explicit `--no-cache` and `--refresh` can cause new requests, and a lease expiry or provider failure can permit a retry, so this is not an exactly-once guarantee.

Analysis runs one REST fallback at a time by default. Set `settings.search.rest_workers` to an integer from 1 to 8 in the Semantics plugin configuration to enable bounded concurrency when the service can handle it. The search deadline controls starting new requests, and in-flight requests may finish afterward.

### ODPS draft assessment report

Analysis produces two separate files. `--output` names the process report;
the semantic document is written alongside it using a derived name:

```sh
open-data-products semantics analyze --payload payload.json --llm --output report.json
```

This writes `report.json` (the assessment report) and `report.semantics.json`
(the semantic document). The report refers to the semantic document by a
relative path. No separate SDK analysis file is required. The `--output` path
is required; add `--json` to print the report as well. Neither file is
overwritten. With another `--format`, the semantic document receives the
corresponding file extension.

To attach both to an ODPS 4.3 development product:

```sh
open-data-products semantics analyze --payload payload.json --llm \
  --product product.yaml --odps-output product-with-semantics.yaml \
  --placement external --output report.json
```

The generated `product.semantics.generatedAt` records the latest generated
update to the semantics object, independently of the assessment's `assessedAt`. The same
instant appears as `generated_at` in the generated semantic document. This
does not assert that other profiles or vocabularies were generated or reviewed
at that time, or that source data changed.

The resulting payload profile has an `artifact` reference to the semantic
document and a `report` reference to the process report. The default inline
placement embeds the same semantic document in the product while the report
continues to refer to the separate file. An explicit `--artifact PATH` can
choose the external document path. References are relative to their containing
files. `semantics export --report report.json` can use the report and its JSON
semantic document; accepting a new mapping for an unresolved array path requires
a new analysis because the report does not retain a representative array index.

The report follows the local, unreleased ODPS 4.3 draft and may change before
approval. The extension bundles the draft schema as
`data/assessment-report.schema.json`.
The report's `profileSchema` is a draft URN identifying that profile; it is not
a published schema download URL. Use a trusted local copy to validate it.

The report describes observed field types, direct exact and broader searches,
cache or service provenance where known, model query suggestions, searches for
those suggestions, candidate assessments and any automatic exact-label
selection. It records failed, partial and skipped operations separately from
successful searches with no candidates. A model recommendation and an automatic
selection remain **proposals**, not human-approved mappings. Coverage metrics use
the draft field-coverage method, expose counts and omit ratios with a zero
denominator. Incomplete searches are excluded. Model estimates are uncalibrated;
lexical similarity is not semantic confidence.

Configure `http.timeout_seconds` and `http.retry_delay_seconds` in the semantics
connection, or use the existing `config connections add` / `edit` commands. A
vocabulary or SPARQL request is retried once after the configured delay (one
second by default) on a timeout, connection failure, transient HTTP error or
invalid service response. Other HTTP 4xx errors, including authentication
failures, and TLS certificate verification errors are not retried. Failed final
attempts remain failures and are never cached as empty results. Retry counts are
not individually recorded in the current ODPS report.

Original field searches have no overall time budget by default. Set
`search_time_limit_seconds: 1200` in the Semantics connection to limit starting
new original searches to 1,200 seconds; `null` means no limit. The optional
`--search-time-limit 1200` overrides the connection setting for that run.
The budget is checked before starting an original term not yet searched in the
current run, even if it may exist in the persistent cache; it
does not interrupt an in-progress request and does not limit later LLM calls or
LLM-suggested searches. Individual service request timeouts still apply. Fields
skipped when the budget expires appear as `notRun` with the local error code
`search_time_limit_reached` in the affected assessment-report search phases.
Such fields remain `notSearched` and are excluded from coverage denominators.

The extension does not copy payload values or credentials into the report.
User-provided context, vocabulary content, or model explanations can themselves
contain sensitive information; when free-form context is sent to a model the
report marks whether payload values were sent as unknown. Field paths, search terms,
vocabulary labels and definitions, and model explanations can nevertheless be
sensitive: handle the report accordingly. The generated report records which
context sources and field paths were sent to the model, not private prompts or
model chain-of-thought. Its schema reference identifies a development profile;
the corresponding online schema is not necessarily published yet. The report
can be checked with the draft ODPS reference validator; validation does not
verify semantic correctness, vocabulary evidence or model claims.

### Independent Semantics MCP server

Run `python -m open_data_products_semantics.mcp --config connections.yaml --connection NAME --cache-workspace .` from the environment with the SDK and Semantics extension installed. The server uses local stdio and the configured read-only Semantics profile; it is separate from the SDK MCP server. Configure your MCP client to launch that command. This does not provide a hosted HTTP endpoint.

The server exposes `ping`, `searchExact`, `searchExactBatch`, and `searchConcepts`. Exact searches require the profile's `sparql_url` and match SKOS preferred labels in the requested language (`en` by default). The batch tool sends up to 20 terms in one SPARQL query and reports truncation for each result. Broad search uses the profile's existing `/search` service and expected response format; it is not a generic adapter for every Skosmos REST API. Search results are candidates and an exact label is not proof of semantic equivalence. Search terms are sent to the configured service.
