# Experimental Semantics benchmark

This benchmark measures the separately installed Semantics extension against a
weather-station snapshot and three small synthetic records. The synthetic field
meanings are defined in `reference.json`. Weather meanings are inferred from
field names only, so require confirmation from the data owner. Fields with no
safe interpretation are excluded from accuracy assessment, not treated as wrong.
No reference URI is assumed to be the only possible correct one.

`run.py` calls the normal SDK CLI in-process and counts actual HTTP attempts
and model calls. It reads token counts only when the provider includes usage in
its response. It stores no prompts, credentials, payload values or model
responses in instrumentation. The standard profile and report remain separate.
Requests include failures; counts are grouped by endpoint path, and an unknown
provider endpoint is included as `other_http`. Time is wall-clock elapsed time.

Install [Open Semantics](https://github.com/Open-Data-Product-Initiative/open-semantics) in the benchmark environment. Each run needs its own new output directory. From the repository root:

```sh
python3 benchmarks/semantics/run.py \
  benchmarks/semantics/payloads/weather.json /tmp/semantics-run \
  --config /path/to/connections.yaml --llm-config /path/to/generation.config.yaml \
  --cache-dir /tmp/semantics-cache --llm
```

Omit `--llm` for the non-LLM mode. Cache state and service latency materially
affect requests and time; make independent identical cache snapshots before
runs to compare modes fairly, and record the starting state and execution order.
The weather payload has 68 fields and may require a long run. By default no
overall search budget is imposed; individual request timeouts come from the
connection. `--search-time-limit` may explicitly bound the initial searches.

`reference.json` records expected meanings before judging results. The separate
`judgments.json` maps case, field path and selected concept URI to `correct`,
`incorrect` or `uncertain`. A reviewer must check the concept's definition and
context, not merely a label, and record reasons in a separate review sheet.
When evidence is insufficient, use `uncertain`. The sample, judgments, and
measurements are provisional until an independent domain reviewer signs off.

Run `python3 benchmarks/semantics/summarize.py RESULTS_DIRECTORY` to summarize
completed runs. `selected_precision` is correct selected mappings divided by
selected mappings judged correct or incorrect with a complete search; unselected,
unjudged, uncertain, partial, failed and unreferenced fields are not counted as correct. Show all denominator
counts beside this number. This is not recall: it cannot establish which valid
concepts were missed. Candidate counts are summed per field (a repeated URI can
be counted more than once), not the number of HTTP requests. The report's
search states must be checked separately from semantic judgments.

The summary and technical review are small; full generated run
reports and the cache belong under `results/` and are ignored by Git. Review
evidence is queried separately and is not included in the measured run's HTTP
counts or elapsed time. The reference set is a convenience sample, not a
representative statistical sample. A selected-precision figure alone cannot
measure recall or overall mapping accuracy.

For the optimization comparison, the retained local comparison directory includes
an identical direct-search cache seed used separately by each run. The benchmark
uses `--cache-empty-ttl 604799` to keep the seed stable across paired runs; this
is a benchmark condition, not the SDK's one-hour default for empty results. The
model can suggest different terms across runs. Run `compare.py` against the
comparison directory to recompute the results from its reports and instrumentation.

For a paired comparison without model variation, run the baseline with
`--record-llm /path/to/model-responses.json` and the optimized case with
`--replay-llm /path/to/model-responses.json`. Replay requires each model and
prompt SHA-256 to match exactly; a mismatch is counted as an error and makes
the comparison invalid. The recording contains model response text but no
prompt or payload values; it can still contain potentially sensitive field
names or suggested terms, so keep it in the ignored local results directory.
Replay omits provider latency and tokens, so use `llm_seconds` to distinguish
model time from elapsed time; do not present replay tokens as live usage.
