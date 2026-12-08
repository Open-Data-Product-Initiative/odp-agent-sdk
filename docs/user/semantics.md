# Semantics extension

The separately installed Semantics extension searches a vocabulary service,
analyzes attributes observed in a JSON example and exports reviewed mappings
with an ODPS 4.3 **development** snippet. The SDK command bridge does not
install or load the extension automatically. From a checkout containing the
extension, install it in the same Python environment as the SDK:

```sh
python -m pip install ./plugins/semantics
open-data-products config extensions list
open-data-products config setup
```

Select the installed `semantics` setup option. It adds a named read-only profile
to `connections.yaml` after review, without changing other profiles. For example:

```yaml
version: 1
connections:
  semantics:
    platform: semantics
    base_url: https://skosmosapi-git-skosmos.2.rahtiapp.fi
    read_only: true
```

The URL comes from the supplied service example; its availability, permissions,
terms, vocabulary versions and ranking behavior have not been verified. Use a
service you are authorized to query. The API must expose `GET /search?term=`
and return a JSON array of concept records. A service can alternatively require
an environment-variable bearer token reference:

```yaml
    auth:
      type: bearer_token
      token:
        source: env
        name: VOCABULARY_TOKEN
```

Keychain references follow the existing connection configuration format. Tokens
are resolved only when making a request and must not be stored in YAML. TLS is
verified by default; HTTP requires `http.allow_insecure_http: true` in the
profile. The setup menu creates a new profile; edit the YAML to change one.

## Search and analyze

```sh
open-data-products semantics search --term wheat --json
open-data-products semantics analyze --input payload.json --output report.json
```

Use `--connection NAME` and `--config PATH` to select a non-default profile or
file. Both commands contact the configured service. Search sends the term;
analysis sends normalized attribute names, which can themselves be sensitive.
Payload values and full field paths are not sent. Reports contain local paths
within the JSON structure, so handle them as potentially sensitive. No values
or input document bodies are written to reports. The tool does not use an LLM.

Each field has `needs_review`, `no_candidates`, `search_failed`, or
`not_searched` status. Results carry the source graph, label, optional definition,
match type and score when provided by the service. Scores are service ranking,
not probabilities or evidence of semantic equivalence. Duplicate concept URIs
are grouped while retaining graph evidence. Empty containers and truncated
analysis are reported; only fields observed in the sample are covered. Limits:
2 MiB input and service response, 30 nesting levels, 100 elements per array,
200 distinct fields, 20 candidate URIs per search, 10 seconds per request and
30 seconds before starting further searches. Search is sequential. A running
request can extend the overall duration beyond 30 seconds. Failures or skipped
searches produce a partial report and nonzero exit code; do not read a failed
search as evidence that a concept does not exist.

Choose `--method normalized-levenshtein` (default) or `--method exact`
for either search or analysis. Each candidate has a `match_assessment` with
`label_similarity` from 0 to 100. The exact method returns 100 for the same
normalized label and 0 for a different label. The `normalized-levenshtein-similarity-v1` method normalizes the query and
label with Unicode NFKC, case folding and whitespace collapsing, computes the
Levenshtein edit distance `d`, then returns `round(100 * (1 - d / max(len(query),
len(label))))`. A candidate's highest label score is used. Labels exceeding 512
characters are not scored; if no label can be scored the value is null. This
normalized distance is used in [ontology matching research](https://moex.inria.fr/files/reports/ISWC2019-OM-ws.pdf),
while the normalization and integer rounding are plugin conventions. The score
measures spelling similarity, not a probability, calibrated accuracy, or
contextual meaning. A score of 100 can apply to multiple concepts with different
meanings. The service's original `score` stays separate. `semantic_confidence`
is null with status `not_assessed`; no numeric semantic confidence is available
in this version. Downstream rules must respect that status and require review
rather than treating 100 as approval. The reviewed export preserves the match
assessment when present. Earlier reports using the previous method remain valid.

JSON Pointer identifies a representative observed field. `structural_path`
uses JSON Pointer escapes (`~0`, `~1`) with `*` for array elements and `~2`
for literal `*` in object keys. Scalar arrays use the array property path and
report element types; mixed element shapes are tracked independently. Arrays
and one sample do not establish the complete production schema.

## Review and export

Create a review file from the report. Each accepted URI must appear in the
reported candidates for that structural path. Unlisted, rejected and unresolved
fields remain unresolved. Review is an explicit user decision; no match is
approved automatically.

```json
{
  "version": "1.0",
  "decisions": [
    {"structural_path": "/wheat", "decision": "accept", "uri": "http://aims.fao.org/aos/agrovoc/c_8373"},
    {"structural_path": "/id", "decision": "unresolved"}
  ]
}
```

```sh
open-data-products semantics export --report report.json --decisions review.json \
  --artifact payload-semantics.json --snippet odps-snippet.yaml
```

The command creates two separate files and refuses to overwrite existing files.
The JSON file is a versioned extension-defined mapping representation, not a
mapping format prescribed by ODPS. The YAML snippet references it from
`product.semantics.payloads.default`; the reference is relative to the snippet's
location. Copying the snippet to another location may require adjusting the
reference. The user must decide how to merge it into a 4.3 development document,
preserve any existing semantics and select any Data Access bindings. The
extension does not alter or publish a product and does not infer bindings.

The snippet's semantics object is structurally checked against the bundled ODPS
4.3 development schema from revision `8a5cd0d0c373ff023566b7b4b87f7878858ae03c`
of the semantics source; the separate JSON mapping document is checked against
the extension's own schema. Neither check proves semantic correctness, validates
a complete ODPS product, verifies access operations, nor fetches references.
The draft may change. The plugin does not claim ODPS 4.2 compatibility, released
4.3 conformance, completeness, assessed quality or human approval beyond the
explicit decisions supplied by the user.
