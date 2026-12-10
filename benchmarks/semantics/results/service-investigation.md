# Vocabulary service investigation

The prior comparison recorded unsuccessful vocabulary searches in its ODPS assessment reports, but those reports retained the generic `search_failed` code rather than the HTTP status or underlying exception for each earlier failure. Their exact causes cannot be reconstructed retrospectively.

During the prior comparison, a separate curl request to `/search?term=wind` timed out after 12 seconds without receiving a response (`http_status=000`, curl exit 28). This is not an HTTP status returned by the service and was a shorter diagnostic timeout than the SDK's 60-second request timeout. It does not establish the cause of the earlier failures. The SPARQL endpoint answered a lightweight `ASK {}` request in about 0.54 seconds at that time.

On 2026-12-10, the investigation tested the same configured endpoints again without authentication. An independent SPARQL `ASK {}` returned HTTP 200 in 0.575 seconds. An independent `/search?term=outside temperature` request returned HTTP 200 with an empty JSON array in 9.473 seconds. Four sequential SDK `/search` calls succeeded:

| UTC start | Term | Duration | Candidate URIs |
| --- | --- | ---: | ---: |
| 04:46:58 | indoor temperature | 7.194s | 0 |
| 04:47:05 | outside temperature | 7.175s | 0 |
| 04:47:12 | soil moisture | 8.360s | 3 |
| 04:47:21 | wheat | 8.523s | 45 |

A fresh cache-seed preparation finished at 04:58:02 UTC, taking 614.794 seconds. It tested 86 distinct original terms: all 86 exact searches and all 86 broad searches succeeded. Exact searches were batched, with individual fallback; broad searches used up to three concurrent requests. This shows that these checks worked at that time; it does not establish the underlying cause of the earlier incident or guarantee future service availability. The seed and detailed results are retained locally in the ignored `healthy-comparison/seed` directory.

The Semantics extension now retries a failed vocabulary or SPARQL request once after a configured delay. Permanent HTTP 4xx errors other than 408 and 429, and TLS certificate verification failures, are not retried. A second failure remains a failure, not an empty result. The connection's request timeout and retry delay are configured under `http`, and original-search time limit can be set separately. The default has no overall original-search deadline. The ODPS report currently does not expose per-query retry counts.
