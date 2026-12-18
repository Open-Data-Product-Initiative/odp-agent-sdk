# Semantics extension

The separately installed Semantics extension searches a vocabulary service,
analyzes attributes observed in a JSON example and exports generated mappings
with an ODPS 4.3 **development** snippet. The SDK command bridge does not
install or load the extension automatically. From a checkout containing the
extension, install it in the same Python environment as the SDK:

```sh
python -m pip install ./plugins/semantics
open-data-products config extensions list
open-data-products config connections add
```

Choose `Semantics` in `config connections add`. Setup asks for both endpoints and
saves one named read-only profile in `connections.yaml` after
review. Use `open-data-products config connections edit --name semantics` to
change them. The extension also appears in the `config setup` menu. For example:

```yaml
version: 1
connections:
  semantics:
    platform: semantics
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
credential workflow; do not put the value in `connections.yaml`.

The same profile contains both endpoint URLs. A bearer token for the search API
is not sent to the SPARQL endpoint; when SPARQL requires authentication, define
`sparql_auth` using the same credential-reference format as `auth`.
Keychain references follow the existing connection configuration format. Tokens
are resolved only when making a request and must not be stored in YAML. TLS is
verified by default; HTTP requires `http.allow_insecure_http: true` in the
profile. Use the connection edit command to update the profiles.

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

Use `--connection NAME` and `--config PATH` to select a non-default profile or
file. Both commands contact the configured service. Search sends the term;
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

For each unique term, the first phase queries the configured SPARQL endpoint;
the second phase calls `/search` only when no exact label was returned. If the
SPARQL query fails, the broader search is attempted but the report is marked
partial. Exact results can include multiple distinct concepts; a single exact
label is still an automatically generated candidate, not an approved mapping. The
exact phase searches preferred labels in the selected language only; a missing
match in that language does not prove there is no matching concept.

The separately installed and activated [professional Semantics extension](https://github.com/Maysano/professional-semantics) is required for `--llm`. Add `--llm` to assess ambiguous exact results and broad-search results with the
SDK's configured model. `--llm` also enables an extra search round. For fields
without candidates, or whose candidates the model
rejects, it suggests at most two alternative search terms per field.
The extension searches each alternative against the same configured vocabulary
service: exact SPARQL first, then broad search if needed. Expansion batches up to
ten uncached exact terms in each SPARQL request. Each term keeps its own candidate
limit and cache entry; a failed batch falls back to individual exact searches.
Identical simultaneous searches within an analysis share an in-flight request.
Broad searches are bounded to three concurrent requests and reuse the same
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
untrusted. The model proposes a listed candidate or none and returns a reason
and an uncalibrated 0–100 estimate for a selected candidate. This is not a
measured probability or an approved mapping. A failed or invalid assessment is
marked failed and makes the report partial; other valid assessments in the same
response are retained. If the whole response cannot be parsed or the model
request fails, all fields in that request are marked failed. The resulting mappings can be exported automatically; model estimates and their
uncalibrated status remain visible. An explicit decisions file is optional. No aggregate ODPS `mappingConfidence`
is generated from model estimates.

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
measures overlap between distinct whitespace-separated tokens. All produce
integer scores from 0 to 100 using the definitions in the
[ODPS semantics draft](https://opendataproducts.org/semantics/#data-semantics).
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
`application/json` and `application/yaml`. JSON and YAML use the extension's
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
4.3 development schema based on revision `c190c4cd7a6c8d93638d60601a897e89d4dc9714`
of the semantics source, with the proposed `generatedAt` semantics timestamp; the internal mapping object is checked against the
extension's own schema before serialization. When `--product` is supplied, its
input and output are also checked against the pinned schema. These checks do not
prove semantic correctness, verify access operations or fetch references.
The draft may change. The plugin does not claim ODPS 4.2 compatibility, released
4.3 conformance, completeness, assessed quality or human approval beyond the
explicit decisions supplied by the user.

## Persistent vocabulary cache

Successful vocabulary searches are cached across SDK runs in a local JSON file.
Results with candidates expire after seven days; successful empty results expire
in one hour. Search failures and LLM assessments are never cached. The existing
per-run deduplication remains in effect. Expired results are not used when the
service fails. Expired entries remain on disk until replaced or cleared.

The default location is `$XDG_CACHE_HOME/open-data-products/semantics/` or,
if `XDG_CACHE_HOME` is unset, `~/.cache/open-data-products/semantics/`.
Set `ODP_SEMANTICS_CACHE_DIR` or pass `--cache-dir PATH` to choose a directory.
The file is `search-cache.json`. On POSIX, authenticated entries are persisted only
when the cache directory and file are private to the user. On Windows,
authenticated entries are encrypted using the current user’s Windows Data
Protection API (DPAPI); they normally cannot be decrypted by another user or
on another machine. Public search entries remain unencrypted. If protection
fails, online searches still work without caching the private result.

Both `search` and `analyze` accept `--cache-ttl SECONDS` (default 604800) and
`--cache-empty-ttl SECONDS` (default 3600). Both must be positive and the empty
result TTL must be shorter. These settings apply when reading entries, so a
changed TTL also affects entries already saved.

- `--no-cache` bypasses the persistent cache completely, without reading or
  changing its files. `--refresh` fetches fresh results and updates the cache.
- `--offline` uses only unexpired cached results, makes no vocabulary network
  requests, and cannot be combined with `--llm`. Missing, expired, unavailable
  and inaccessible entries are reported as unavailable, rather than as
  successful empty searches. An incomplete analysis remains partial and exits
  with a nonzero status.
- `open-data-products semantics cache clear [--cache-dir PATH]` clears the
  stored results. A search already in flight can subsequently repopulate them.

The search report and analyzed fields include additive `cache` metadata:
`source` identifies `service`, `cache`, or `offline`; `status` explains a hit,
miss, bypass or disabled cache; and cache hits include the original `retrieved_at`
and `age_seconds`. In the two-stage workflow, `exact_cache` reports the SPARQL
stage separately from the final `cache` result. Cache failures are listed in
`cache_warnings`; online searches continue even if the file is unreadable,
invalid or unwritable. A damaged file is left intact until explicitly cleared.

Keys distinguish the service URL, term, language, matching method, search stage,
limit and transport settings. Cached vocabulary results can contain terms,
labels and definitions, but never payload values or LLM selections. Credentials
are not stored. Authenticated searches use a keyed HMAC-SHA-256
cache key derived from the credential and search parameters; different tokens
have separate entries, including for separately authenticated SPARQL searches.
Use high-entropy credentials: someone able to read the cache could test guesses
against the keyed hashes. The cache cannot detect a permission change or
revocation affecting the same token; use `--refresh` or clear it after such a
change. Offline cache hits do not revalidate credentials against the service.
The same credential must still be available locally to identify its partition.

Authenticated caching requires a cache directory and file owned by the current
user with no group or other access, as checked on POSIX systems. If permissions
cannot be verified, including on Windows, persistent caching of authenticated
results is unavailable: online searches continue and report a cache warning;
offline searches report a miss. Optional environment-token authentication is
treated as anonymous only while its token is absent. Token rotation creates a
new cache partition; old entries remain until cleared.
The cache is not encrypted: access controls and filesystem ACLs must prevent
other users from reading it. Separate people sharing one OS account can read
each other's local cache file even though lookups use distinct token keys.

Processes coordinate using an advisory lock and merge updates under that lock;
writes use a temporary file and atomic replacement. Concurrent misses can still
issue duplicate service requests, and all participating processes must honor
the lock. The lock file remains after clearing to preserve coordination.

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

The generated `product.semantics.generatedAt` records when the semantics object
was constructed, independently of the assessment's `assessedAt`. The same
instant appears as `generated_at` in the generated semantic document. This
reflects construction of the semantics object, not updates to source data.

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
