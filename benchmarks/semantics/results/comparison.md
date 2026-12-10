# Batched expansion benchmark comparison

**Status: partial, provisional.** Every run returned exit code 1 because one or more vocabulary searches failed. The weather baseline reports 118 failed expanded-broad field-search records; the optimized weather report records 125. These records can repeat the same query for multiple fields. Both runs also include partial candidate results. This is not a clean accuracy or latency validation.

Both versions analyzed the same payloads with `--llm` and `gpt-5.2`, using separate copies of a 159-entry direct-search cache seed. Expansion entries were not included unless a suggested term also appeared among original direct queries. Empty-result TTL was explicitly set to 604799 seconds to prevent expiry of the seed between runs; the SDK's normal default was unchanged. Weather runs overlapped, and additional domain runs may have overlapped, affecting service load. The model was called independently in each run, so suggested terms differed. Search timing, errors, and model decisions are uncontrolled.

| Case | Version | Seconds | Exact requests | Broad requests | Model calls | Input / output tokens | Candidate entries | Proposed mappings | Correct / judged | Uncertain or partial selections | Unselected |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weather | Baseline | 1307.500 | 113 | 111 | 14 | 32534 / 1806 | 163 | 6 | 4 / 4 | 0 | 2 |
| Weather | Batched | 1235.257 | 12 | 109 | 15 | 33921 / 1920 | 164 | 6 | 4 / 4 | 0 | 2 |
| Agriculture | Baseline | 72.612 | 6 | 4 | 3 | 1613 / 312 | 14 | 4 | 3 / 3 | 1 | 2 |
| Agriculture | Batched | 72.067 | 1 | 4 | 3 | 1613 / 298 | 14 | 4 | 3 / 3 | 1 | 2 |
| Energy | Baseline | 43.790 | 4 | 3 | 3 | 5181 / 218 | 50 | 5 | 3 / 3 | 2 | 1 |
| Energy | Batched | 72.246 | 1 | 5 | 3 | 5208 / 236 | 50 | 4 | 3 / 3 | 1 | 2 |
| Transport | Baseline | 71.991 | 6 | 5 | 3 | 1225 / 214 | 9 | 4 | 2 / 2 | 2 | 2 |
| Transport | Batched | 70.316 | 1 | 5 | 3 | 1225 / 225 | 9 | 4 | 3 / 3 | 1 | 2 |

Candidate entries are summed per field, not unique concepts across the payload. The judgment counts cover only the six reference fields per case. Correct / judged excludes uncertain and partial-search selections, as well as unselected fields. Review judgments are provisional, not independent expert review, and do not measure recall or overall accuracy.

In the weather run, exact requests decreased from 113 to 12 and total vocabulary requests from 224 to 121. Observed duration decreased by 72 seconds (1307.5 to 1235.257 seconds), but concurrent runs, service failures and independently generated terms prevent attributing the timing change solely to batching. The baseline and optimized runs produced 113 and 112 unique expanded exact terms respectively; 61 were shared. Comparing the separately populated cache entries for common, non-seed exact terms found 60 successful entries in both runs; all 60 had identical candidate lists and truncation flags. This excludes failed and unshared terms, and is not proof of general equivalence.

The four provisionally reviewed, selected weather reference URIs were the same. `heat_index` and `wind_chill` had no proposal and were partial in both runs. The unreviewed `uv` field received different proposed URIs, both with the label `ultraviolet radiation`; no equivalence or correctness claim is made. Energy's `power` was proposed in baseline but not evaluated in the batched partial run. Transport's `latitude` selected different URIs: the baseline URI is uncertain under the technical review, while the optimized URI's vocabulary context includes geographical coordinates and is provisionally consistent. These differences may arise from independently generated model decisions and service failures; this experiment cannot establish their cause.

The implementation groups at most ten uncached exact expansion terms per request and retains per-term results and limits. Failed batches fall back to individual searches. Identical simultaneous searches within one analysis share in-flight work. Initial exact searches and broad-search behavior are unchanged. The focused tests cover independent limits, fallback, cache behavior, and in-flight success/failure; the full SDK suite passed with live opt-in tests skipped. A live exact lookup for three terms produced the same concept URIs in batched and individual requests. Tests cannot establish equality for truncated unordered result sets or general domain accuracy.

Run `python3 benchmarks/semantics/compare.py benchmarks/semantics/results/comparison` to regenerate the structured comparison. Each raw report, profile, instrumentation file and the shared cache seed are retained locally under the ignored `comparison` directory. Vocabulary review context is in `comparison-evidence.json` and was obtained outside measured runs. Rerun under a healthy service and use more independently reviewed references before drawing accuracy or performance conclusions.
