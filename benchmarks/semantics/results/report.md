# Semantics benchmark — provisional technical review

Status: all eight runs have completed. Weather and transport LLM results are partial. This document and the judgments are provisional, not expert-approved, and the samples are too small for a population-level accuracy claim. The weather reference subset was selected after earlier exploratory runs.

The benchmark observes field mappings against the expected field meanings in `../reference.json`. For selected concepts, the judgments in `../judgments.json` are based on vocabulary labels and broader concepts; ambiguous specificity is marked uncertain. Precision is the number judged correct divided by the number judged either correct or incorrect. Unresolved fields and uncertain judgments are not included in that denominator. This conditional figure is not recall or overall accuracy. No exhaustive list of correct concepts is available for every field. Weather meanings are inferred from field names, not confirmed by station documentation.

All cases use the configured vocabulary service, English and a local cache. The model was `gpt-5.2`; prompts received field structure and vocabulary evidence, not payload values. The pre-existing cache had 495 entries before the runs. Runs shared the cache and the weather runs overlapped with other runs, so timings and request counts cannot be used as a controlled LLM-versus-no-LLM speed comparison. HTTP counts are actual attempts, including failed attempts. Token counts come from provider usage fields.

| Case | LLM | Seconds | Vocabulary HTTP attempts | LLM calls | Input / output tokens | Candidate entries | Proposed | Correct / judged | Uncertain | Unselected | Exit |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Weather | No | 872.155 | 126 | 0 | 0 / 0 | 163 | 1 | 1 / 1 | 0 | 5 | 0 |
| Weather | Yes | 1579.745 | 289 | 14 | 32534 / 1887 | 163 | 6 | 4 / 4 | 0 | 2 | 1 |
| Agriculture | No | 14.229 | 7 | 0 | 0 / 0 | 10 | 2 | 2 / 2 | 0 | 4 | 0 |
| Agriculture | Yes | 31.512 | 6 | 3 | 1586 / 300 | 14 | 5 | 4 / 4 | 1 | 1 | 0 |
| Energy | No | 26.479 | 8 | 0 | 0 / 0 | 48 | 3 | 3 / 3 | 0 | 3 | 0 |
| Energy | Yes | 39.312 | 7 | 3 | 5181 / 219 | 50 | 5 | 4 / 4 | 1 | 1 | 0 |
| Transport | No | 38.714 | 9 | 0 | 0 / 0 | 8 | 1 | 1 / 1 | 0 | 5 | 0 |
| Transport | Yes | 65.999 | 11 | 3 | 1291 / 255 | 10 | 5 | 2 / 2 | 3 | 1 | 1 |

Candidate entries are summed per field after the plugin's limits and deduplication; they are not unique concepts across fields. The transport LLM run is partial: the expanded broad search for `vehicle category` failed, while `vehicle class` succeeded. Failure does not mean the vocabulary has no concept. No accuracy outcome is inferred from a failed search.

The weather LLM run took 26 minutes 20 seconds and returned exit code 1. Its report marks 66 fields complete and two partial: `/bar` and `/uv` each record 54 candidates encountered with 50 retained. The weather baseline was complete after 14 minutes 32 seconds. These are observed times under the shared and overlapping cache conditions above, not a controlled comparison. The weather reference subset contains just six selected fields; four of them had a proposal judged consistent, and two remained unresolved. Two other proposals are outside that subset and were not scored.

Across the 18 synthetic reference fields, the non-LLM runs produced 6 provisionally consistent proposals and left 12 unselected. The LLM runs produced 10 provisionally consistent proposals, 5 uncertain proposals and 3 unselected fields. One LLM run was partial. These are small, selected cases, not population-level accuracy statistics.

The energy field `/current` returned 42 candidate entries without LLM and 44 with LLM. The LLM then proposed the vocabulary concept `electric current`; the provisional review found it consistent with the reference meaning. This is a useful candidate-volume example, not evidence of performance on other data.

Review evidence is recorded in `review-evidence.json`; fetching it was outside the measured runs. Full generated reports and instrumentation are retained locally under this directory but excluded from Git. The core SDK and Semantics test suites passed with this checkout's package paths; live integration tests were skipped except for the benchmark's explicitly requested live service calls.
