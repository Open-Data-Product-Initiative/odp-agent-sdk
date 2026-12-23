"""Create the optional ODPS 4.3 draft semantic assessment report."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import jsonschema

from .core import _match_assessment

PROFILE_SCHEMA = "urn:odp-sdk:semantics:assessment-report:1.0-draft"
METHOD = "urn:odp-sdk:semantics:field-coverage-v1-draft"
PATH_NOTATION = (
    "JSON Pointer with array indices replaced by *; object-key * escaped as ~2"
)
FORMAT_CHECKER = jsonschema.FormatChecker()


def require_format_checker():
    """Require date-time validation rather than silently omitting it."""
    if "date-time" not in FORMAT_CHECKER.checkers:
        raise ValueError("date-time validation requires rfc3339-validator")
    return FORMAT_CHECKER


@FORMAT_CHECKER.checks("uri-reference")
def _valid_uri_reference(value):
    if not isinstance(value, str) or re.search(
        r"[\s\x00-\x1f\x7f]|%(?![0-9A-Fa-f]{2})", value
    ):
        return False
    try:
        _ = urlsplit(value).hostname
        return True
    except ValueError:
        return False


@FORMAT_CHECKER.checks("uri")
def _valid_absolute_uri(value):
    return _valid_uri_reference(value) and bool(urlsplit(value).scheme)


def _text(value):
    return (
        {"status": "included", "value": value} if value else {"status": "unavailable"}
    )


def _metric(n, d):
    return {
        "method": "odps-field-coverage-v1-draft",
        "numerator": n,
        "denominator": d,
        "value": (200 * n + d) // (2 * d),
    }


def _phase(name, kind, results, depends=None, model=None):
    states = {r["status"] for r in results}
    status = (
        "notRun"
        if not results or states == {"notRun"}
        else (
            "complete"
            if states == {"complete"}
            else "failed" if states == {"failed"} else "partial"
        )
    )
    phase = {
        "id": name,
        "kind": kind,
        "status": status,
        "resultsStatus": "recorded",
        "fieldResults": results,
    }
    if depends:
        phase["dependsOn"] = [depends]
    if model:
        phase["model"] = {"name": model}
    return phase


def _search(field, term, origin, kind, status, result, service, cache=None):
    status = {
        "completed": "complete",
        "truncated": "partial",
        "offline_miss": "notRun",
        "failed": "failed",
    }.get(status, status)
    item = {
        "queryOrigin": origin,
        "searchMethod": kind,
        "query": _text(term),
        "status": status,
    }
    if service:
        item["source"] = service
    if status in ("complete", "partial"):
        uris = list(dict.fromkeys(c["uri"] for c in result.get("candidates", [])))
        item.update(candidateCount=len(uris), candidateUris=uris)
        cache = cache or result.get("cache") or {}
        item["resultSource"] = cache.get("source", "unknown")
        if item["resultSource"] not in ("service", "cache", "mixed", "unknown"):
            item["resultSource"] = "unknown"
        retrieved = cache.get("retrieved_at") or result.get("retrieved_at")
        if retrieved:
            item["retrievedAt"] = retrieved
    elif status == "failed":
        item["error"] = {"source": "vocabulary", "code": "search_failed"}
    elif status == "notRun":
        reason = field.get("search_skip_reason")
        if not reason and (
            field.get("broad_offline_miss")
            or field.get("exact_search_status") == "offline_miss"
            or (field.get("cache") or {}).get("source") == "offline"
        ):
            reason = "offline_cache_miss"
        if reason:
            item["error"] = {"source": "local", "code": reason}
    return item


def _field_search(path, item):
    result = {"path": path, "status": item["status"], "searches": [item]}
    if item["status"] == "notRun" and item.get("error"):
        result["error"] = dict(item["error"])
    return result


def build_assessment(
    report, artifact_reference, artifact, context_source=None, model=None, provider=None
):
    """Build an assessment using recorded results, never payload values."""
    mappings = {m["structural_path"]: m for m in artifact["mappings"]}
    direct_exact, direct_broad, initial_review, suggestions = [], [], [], []
    expanded_exact, expanded_broad, final_review = [], [], []
    final_fields = []
    two_stage = report.get("workflow") == "exact_then_broad"
    for f in report["fields"]:
        path, query = f["structural_path"], f.get("query", "")
        searches = []
        if two_stage and f.get("exact_search_status"):
            item = _search(
                f,
                query,
                "original",
                "exactLabel",
                f["exact_search_status"],
                f.get("exact_result", {}),
                report.get("exact_service"),
                f.get("exact_cache"),
            )
            direct_exact.append(_field_search(path, item))
            searches.append(item)
        elif two_stage and f.get("search_skip_reason"):
            item = _search(
                f,
                query,
                "original",
                "exactLabel",
                "notRun",
                {},
                report.get("exact_service"),
            )
            direct_exact.append(_field_search(path, item))
            searches.append(item)
        if (
            not two_stage
            or f.get("search_stage") == "broad"
            or f.get("search_skip_reason")
        ):
            if two_stage:
                status = (
                    "notRun"
                    if f.get("broad_offline_miss") or f.get("search_skip_reason")
                    else (
                        "failed"
                        if f.get("broad_failed")
                        else (
                            "truncated"
                            if f.get("broad_result", {}).get("truncated")
                            else "completed"
                        )
                    )
                )
                result = f.get("broad_result", {})
            else:
                status = {"not_searched": "notRun", "search_failed": "failed"}.get(
                    f["status"], "partial" if f.get("search_truncated") else "complete"
                )
                result = {
                    "candidates": f["candidates"],
                    "cache": f.get("cache"),
                    "retrieved_at": f.get("retrieved_at"),
                }
            item = _search(
                f, query, "original", "broad", status, result, report.get("service")
            )
            direct_broad.append(_field_search(path, item))
            searches.append(item)
        for alt in f.get("alternative_searches", []):
            term = alt["query"]
            if alt.get("exact_search_status"):
                item = _search(
                    f,
                    term,
                    "llmSuggested",
                    "exactLabel",
                    alt["exact_search_status"],
                    alt.get("exact_result", {}),
                    report.get("exact_service"),
                    alt.get("exact_cache"),
                )
                expanded_exact.append((path, item))
                searches.append(item)
            if alt.get("search_stage") == "broad":
                status = (
                    "failed"
                    if alt.get("broad_failed")
                    else (
                        "truncated"
                        if alt.get("broad_result", {}).get("truncated")
                        else "completed"
                    )
                )
                item = _search(
                    f,
                    term,
                    "llmSuggested",
                    "broad",
                    status,
                    alt.get("broad_result", {}),
                    report.get("service"),
                )
                expanded_broad.append((path, item))
                searches.append(item)
        proposal = f.get("llm_query_suggestions")
        if proposal is not None:
            suggestions.append(
                {
                    "path": path,
                    "status": (
                        "failed" if proposal["status"] == "failed" else "complete"
                    ),
                    "inputQuery": _text(query),
                    "suggestedTerms": [_text(t) for t in proposal.get("terms", [])],
                }
            )
            if proposal["status"] == "failed":
                suggestions[-1]["error"] = {
                    "source": "model",
                    "code": "suggestion_unavailable_or_invalid",
                }
        for target, result, candidates in (
            (
                initial_review,
                f.get("initial_llm_assessment")
                or (
                    f.get("llm_assessment")
                    if "initial_review_candidates" in f
                    and "expanded_review_candidates" not in f
                    else None
                ),
                f.get("initial_review_candidates"),
            ),
            (
                final_review,
                f.get("llm_assessment") if "expanded_review_candidates" in f else None,
                f.get("expanded_review_candidates"),
            ),
        ):
            if result is None:
                continue
            entry = {
                "path": path,
                "status": "failed" if result.get("status") == "failed" else "complete",
                "candidateUris": candidates or [],
            }
            if result.get("status") == "failed":
                entry["error"] = {
                    "source": "model",
                    "code": "assessment_unavailable_or_invalid",
                }
            if (
                result.get("status") == "suggested"
                and result.get("candidate_uri") in entry["candidateUris"]
            ):
                entry["outcome"] = {
                    "status": "proposed",
                    "conceptUri": result["candidate_uri"],
                }
            elif result.get("status") in (
                "no_suitable_candidate",
                "related_but_unsuitable",
                "uncertain",
            ):
                entry["outcome"] = {"status": "unresolved"}
            if result.get("suitability") in (
                "suitable",
                "related_but_unsuitable",
                "no_suitable_candidate",
                "uncertain",
            ):
                entry["suitability"] = result["suitability"]
            if result.get("relation") in (
                "equivalent",
                "candidate_narrower",
                "candidate_broader",
                "different",
                "unknown",
            ):
                entry["semanticRelation"] = result["relation"]
            if result.get("related_candidate_uri") in entry["candidateUris"]:
                entry["relatedCandidateUri"] = result["related_candidate_uri"]
            if result.get("reason"):
                entry["reason"] = result["reason"]
            target.append(entry)
        all_uris = {u for s in searches for u in s.get("candidateUris", [])}
        all_uris.update(c["uri"] for c in f["candidates"])
        states = [s["status"] for s in searches]
        success = any(s in ("complete", "partial") for s in states)
        if not states or all(s == "notRun" for s in states):
            state = "notSearched"
        elif not success:
            state = "failed" if "failed" in states else "notSearched"
        elif (
            any(s != "complete" for s in states)
            or f.get("search_truncated")
            or (f.get("llm_query_suggestions") or {}).get("status") == "failed"
        ):
            state = "partial"
        else:
            state = "complete"
        search = {"status": state}
        if state in ("complete", "partial"):
            search["candidateCount"] = len(all_uris)
        mapping = mappings.get(path)
        llm = f.get("llm_assessment") or {}
        if mapping:
            decision = {
                "status": "proposed",
                "conceptUri": mapping["concept_uri"],
                "confidence": mapping["confidence"],
            }
        elif (
            state in ("partial", "failed", "notSearched")
            or llm.get("status") == "failed"
            or (f.get("llm_query_suggestions") or {}).get("status") == "failed"
            or (
                f["candidates"]
                and llm.get("status")
                not in ("no_suitable_candidate", "related_but_unsuitable", "uncertain")
            )
        ):
            decision = {"status": "notEvaluated"}
        else:
            decision = {"status": "unresolved"}
        candidates = []
        for c in f["candidates"]:
            evidence = c.get("evidence") or []
            item = {
                "conceptUri": c["uri"],
                "evidence": evidence,
                "confidence": _match_assessment(
                    query, evidence, artifact["confidenceMethod"]
                )["label_similarity"],
            }
            if evidence:
                for key in ("label", "definition"):
                    if evidence[0].get(key):
                        item[key] = evidence[0][key]
            discovery = []
            for d in c.get("discovery", []):
                origin = (
                    "llmSuggested"
                    if d["method"].startswith("llm_suggested_")
                    else "original"
                )
                method = "exactLabel" if d["method"].endswith("exact") else "broad"
                entry = {
                    "queryOrigin": origin,
                    "searchMethod": method,
                    "query": d["query"],
                }
                source = (
                    report.get("exact_service")
                    if method == "exactLabel"
                    else report.get("service")
                )
                if source:
                    entry["source"] = source
                similarity = (d.get("match_assessment") or {}).get("label_similarity")
                if similarity is not None:
                    entry["labelSimilarity"] = similarity
                discovery.append(entry)
            if discovery:
                item["discovery"] = discovery
            scores = []
            match = c.get("match_assessment") or {}
            if match.get("label_similarity") is not None:
                scores.append(
                    {
                        "kind": "lexicalSimilarity",
                        "value": match["label_similarity"],
                        "scale": {"minimum": 0, "maximum": 100},
                        "method": "urn:odp-sdk:semantics:" + match["method"],
                        "calibrated": False,
                    }
                )
            if (
                llm.get("candidate_uri") == c["uri"]
                and llm.get("confidence") is not None
            ):
                score = {
                    "kind": "modelEstimate",
                    "value": llm["confidence"],
                    "scale": {"minimum": 0, "maximum": 100},
                    "method": (
                        "urn:odp-sdk:semantics:llm-candidate-review-v2"
                        if llm.get("method") == "llm_candidate_review_v2"
                        else "urn:odp-sdk:semantics:llm-candidate-review-v1"
                    ),
                    "calibrated": False,
                }
                if llm.get("model"):
                    score["model"] = {"name": llm["model"]}
                scores.append(score)
            if scores:
                item["scores"] = scores
            candidates.append(item)
        final_fields.append(
            {
                "path": path,
                "search": search,
                "mapping": decision,
                "candidates": candidates,
                "dataTypes": {"observed": f.get("types", [])},
                "review": {"status": "notReviewed"},
            }
        )

    def grouped(items):
        by_path = {}
        for path, item in items:
            by_path.setdefault(path, []).append(item)
        return [
            {
                "path": path,
                "status": (
                    "notRun"
                    if all(s["status"] == "notRun" for s in entries)
                    else (
                        "complete"
                        if all(s["status"] == "complete" for s in entries)
                        else (
                            "failed"
                            if all(s["status"] == "failed" for s in entries)
                            else "partial"
                        )
                    )
                ),
                "searches": entries,
            }
            for path, entries in by_path.items()
        ]

    phases = []

    def add(name, kind, entries, enabled=True, phase_model=None):
        if enabled:
            phases.append(
                _phase(
                    name,
                    kind,
                    entries,
                    phases[-1]["id"] if phases else None,
                    phase_model,
                )
            )

    add("direct-exact", "exactSearch", direct_exact, two_stage)
    add("direct-broad", "broadSearch", direct_broad)
    llm_enabled = bool(report.get("llm_requested"))
    add("initial-assessment", "candidateAssessment", initial_review, llm_enabled, model)
    add("query-suggestion", "querySuggestion", suggestions, llm_enabled, model)
    add("expanded-exact", "exactSearch", grouped(expanded_exact), llm_enabled)
    add("expanded-broad", "broadSearch", grouped(expanded_broad), llm_enabled)
    add("expanded-assessment", "candidateAssessment", final_review, llm_enabled, model)
    automatic = []
    for field in report["fields"]:
        mapping = mappings.get(field["structural_path"])
        if mapping and mapping.get("selection") == "automatic":
            automatic.append(
                {
                    "path": field["structural_path"],
                    "status": "complete",
                    "candidateUris": [c["uri"] for c in field["candidates"]],
                    "outcome": {
                        "status": "proposed",
                        "conceptUri": mapping["concept_uri"],
                    },
                    "reason": "Unique direct exact-label candidate selected mechanically.",
                }
            )
    add("automatic-selection", "candidateAssessment", automatic, bool(automatic))
    by_id = {phase["id"]: phase for phase in phases}
    for name in ("direct-exact", "direct-broad"):
        phase = by_id.get(name)
        if phase and any(
            result.get("error", {}).get("code") == "search_time_limit_reached"
            for result in phase.get("fieldResults", [])
        ):
            phase["error"] = {
                "source": "local",
                "code": "search_time_limit_reached",
                "message": "The configured time limit prevented starting some field searches.",
            }
    direct_dependency = (
        "direct-broad" if direct_broad or not two_stage else "direct-exact"
    )
    if "initial-assessment" in by_id:
        by_id["initial-assessment"]["dependsOn"] = [direct_dependency]
    if "query-suggestion" in by_id:
        by_id["query-suggestion"]["dependsOn"] = [
            "initial-assessment" if initial_review else direct_dependency
        ]
    if "expanded-assessment" in by_id:
        by_id["expanded-assessment"]["dependsOn"] = [
            "expanded-broad" if expanded_broad else "expanded-exact"
        ]
    if "automatic-selection" in by_id:
        by_id["automatic-selection"]["dependsOn"] = [direct_dependency]
    complete = [f for f in final_fields if f["search"]["status"] == "complete"]
    evaluated = [f for f in complete if f["mapping"]["status"] != "notEvaluated"]
    metrics = {}
    if complete:
        metrics["candidateCoverage"] = _metric(
            sum(f["search"]["candidateCount"] > 0 for f in complete), len(complete)
        )
    if evaluated:
        metrics["mappingCoverage"] = _metric(
            sum(f["mapping"]["status"] in ("proposed", "accepted") for f in evaluated),
            len(evaluated),
        )
        metrics["acceptedCoverage"] = _metric(
            sum(f["mapping"]["status"] == "accepted" for f in evaluated), len(evaluated)
        )
    info = report.get("llm_context")
    context = {
        "sourcesStatus": "recorded",
        "sources": [],
        "payloadValuesSent": "no",
        "fieldPathsStatus": "recorded",
        "fieldPaths": [],
    }
    if info and (initial_review or suggestions or final_review):
        if info["source"] == "provided_and_payload_structure":
            # Free-form user or product context may itself contain sample values.
            context["payloadValuesSent"] = "unknown"
        context["sources"] = ["payloadStructure"] + (
            [context_source or "userProvided"]
            if info["source"] == "provided_and_payload_structure"
            else []
        )
        if initial_review or final_review:
            context["sources"].append("vocabulary")
        context["truncated"] = info["truncated"]
        context["fieldPaths"] = list(
            dict.fromkeys(
                [
                    f["structural_path"]
                    for f in report["fields"][: info["fields_included"]]
                ]
                + [r["path"] for r in initial_review + suggestions + final_review]
            )
        )
        context["pathNotation"] = PATH_NOTATION
    if provider:
        for phase in phases:
            if "model" in phase:
                phase["model"]["provider"] = provider
    result = {
        "reportType": "odps-semantic-assessment-report",
        "reportVersion": "1.0-draft",
        "confidenceMethod": artifact["confidenceMethod"],
        "confidenceNormalization": (
            "Field names: split ASCII camel-case boundaries, replace underscores "
            "and hyphens with spaces, strip and lowercase; then apply Unicode "
            "NFKC, case folding and whitespace collapsing to query and labels."
        ),
        "profileSchema": PROFILE_SCHEMA,
        "artifact": {
            "reference": artifact_reference,
            "version": artifact["format_version"],
        },
        "scope": {
            "kind": "observedSample",
            "description": "Fields observed in the supplied JSON sample",
            "pathNotation": PATH_NOTATION,
        },
        "assessment": {"method": METHOD, "assessedAt": report["timestamp"]},
        "process": {"context": context, "phases": phases},
        "fields": final_fields,
        "metrics": metrics,
    }
    schema = json.loads(
        (Path(__file__).parent / "data" / "assessment-report.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(
        schema, format_checker=require_format_checker()
    ).validate(result)
    return result
