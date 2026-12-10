# Semantics comparison after service recovery

The two implementations produced identical field mapping decisions, candidate URI lists and search statuses for all 86 observed fields across these four inputs. The optimized runs replayed the baseline model's responses only after matching each model and prompt hash: 23 of 23 calls matched, with no unused responses or mismatches. This is one controlled technical comparison, not a claim of general semantic correctness.

The previously failing `/search` endpoint was responding before this comparison: 86 exact and 86 broad direct-search seed checks succeeded, following four successful individual SDK diagnostics. See [service investigation](service-investigation.md). No field-search records in the eight benchmark reports failed. Both weather reports remain partial and exit 1 because `/bar` exceeded the 50-candidate retention limit; the other six runs exit 0.

## Setup

- Baseline: single-term exact searches, with the same retry policy and timeout settings as the optimized version. Optimized: up to ten uncached exact expansion terms in a batch and in-flight reuse.
- Cases ran sequentially, without a whole-analysis deadline. Per-request timeout was 60 seconds; the retry delay was one second. A transient error is tried twice; permanent client/authentication errors are not retried.
- Both versions started from independent copies of the same freshly prepared 172-entry cache seed. For this experiment the empty-result TTL was set to 604799 seconds so the snapshots could not expire between paired runs; the seed was freshly obtained during the service investigation. The SDK's normal empty-result TTL was not changed.
- The baseline used the configured `gpt-5.2` provider. The optimized run replayed its exact model responses. Prompt hashes were checked; prompts and payload values are not stored in the recording. Model responses and full reports are kept locally in the ignored results directory.
- Provider latency is present only in the baseline elapsed time; replay does not contact the model provider. The table shows total elapsed time and the separately measured baseline provider time. Do not treat their difference as a controlled prediction of live end-to-end latency.

| Case | Version | Elapsed seconds | Provider seconds | Exact requests | Broad requests | Candidate entries | Proposed mappings | Consistent / judged | Uncertain | Unselected |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weather | Baseline | 919.723 | 55.967 | 126 | 122 | 165 | 6 | 4 / 4 | 0 | 2 |
| Weather | Batched | 859.818 | 0 (replay) | 13 | 122 | 165 | 6 | 4 / 4 | 0 | 2 |
| Agriculture | Baseline | 28.465 | 11.804 | 4 | 2 | 14 | 5 | 4 / 4 | 1 | 1 |
| Agriculture | Batched | 16.015 | 0 (replay) | 1 | 2 | 14 | 5 | 4 / 4 | 1 | 1 |
| Energy | Baseline | 31.465 | 8.566 | 4 | 3 | 50 | 5 | 4 / 4 | 1 | 1 |
| Energy | Batched | 22.514 | 0 (replay) | 1 | 3 | 50 | 5 | 4 / 4 | 1 | 1 |
| Transport | Baseline | 74.571 | 8.918 | 10 | 9 | 10 | 1 | 1 / 1 | 0 | 5 |
| Transport | Batched | 65.964 | 0 (replay) | 1 | 9 | 10 | 1 | 1 / 1 | 0 | 5 |

Counts are HTTP attempts, including any retries. Candidate entries are summed per field; they are not globally unique URIs. On weather, exact requests went from 126 to 13 and all vocabulary requests from 248 to 135. Broad requests were unchanged at 122. The model's baseline usage was 30,543 input and 2,093 output tokens; the replay did not use model tokens.

## Mapping review and limits

Each case has six reference fields with meanings in `../reference.json`. Across the 24 reference fields, both versions produced 13 mappings provisionally judged consistent, two uncertain mappings and nine unselected fields. `consistent / judged` excludes uncertain, partial and unselected fields. It is not recall or an overall accuracy percentage. Judgment evidence is in `healthy-evidence.json` and `../judgments.json`.

The weather references were selected after earlier exploration, and field meanings were inferred from the snapshot rather than confirmed by a weather-station domain expert. Other domains are small synthetic examples. The reference set does not enumerate all acceptable concept URIs. Identical results under this replay and sample do not prove correctness in other domains or equality for truncated, unordered endpoint results.

## Timestamp verification

The ODPS 4.3 development draft adds optional `product.semantics.generatedAt`, separate from assessment `assessedAt`. The SDK-generated semantics object sets this to the same instant as the semantic document's `generated_at`. A generated external-profile ODPS YAML was parsed by an independent YAML process and validated against the updated draft schema with date-time format checking. Its timestamp was a string, not an implicit YAML date object. The full product and semantic artifact are retained in `healthy-comparison/timestamp-check/`.
