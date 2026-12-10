"""Bounded vocabulary search, sample analysis and reviewed draft export."""

import datetime
import concurrent.futures
import copy
import json
import os
import re
import ssl
import time
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import jsonschema
import certifi
import yaml
from .cache import OfflineCacheMiss
from ._retry import retry_once

# Base revision; the bundled draft additionally proposes semantics.generatedAt.
SCHEMA_REVISION = "c190c4cd7a6c8d93638d60601a897e89d4dc9714"
MAX_INPUT = 2 * 1024 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
MAX_DEPTH = 30
MAX_ARRAY = 100
MAX_FIELDS = 200
MAX_CANDIDATES = 50
SEMANTIC_FORMATS = (
    "text/turtle",
    "application/rdf+xml",
    "application/ld+json",
    "application/n-triples",
    "application/trig",
    "application/n-quads",
    "application/json",
    "application/yaml",
)
TIMEOUT = 60


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("JSON contains duplicate object keys")
        out[key] = value
    return out


def load_json(path):
    """Load bounded JSON while rejecting duplicate keys and non-finite numbers."""
    with open(path, "rb") as handle:
        data = handle.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError("JSON input exceeds 2 MiB")

    def invalid_constant(value):
        raise ValueError("JSON contains a non-finite number")

    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=invalid_constant,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid or excessively nested JSON") from exc


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


CONFIDENCE_METHODS = ("exact", "normalized-levenshtein", "jaro-winkler", "jaccard")


def _jaro_winkler(left, right):
    if left == right:
        return 100
    if not left or not right:
        return 0
    window = max(0, max(len(left), len(right)) // 2 - 1)
    left_matches = [False] * len(left)
    right_matches = [False] * len(right)
    for i, char in enumerate(left):
        for j in range(max(0, i - window), min(i + window + 1, len(right))):
            if not right_matches[j] and char == right[j]:
                left_matches[i] = True
                right_matches[j] = True
                break
    matched = sum(left_matches)
    if not matched:
        return 0
    left_chars = [c for c, matched_flag in zip(left, left_matches) if matched_flag]
    right_chars = [c for c, matched_flag in zip(right, right_matches) if matched_flag]
    transpositions = sum(a != b for a, b in zip(left_chars, right_chars)) / 2
    jaro = (
        matched / len(left)
        + matched / len(right)
        + (matched - transpositions) / matched
    ) / 3
    prefix = 0
    for a, b in zip(left[:4], right[:4]):
        if a != b:
            break
        prefix += 1
    return round(100 * (jaro + prefix * 0.1 * (1 - jaro) if jaro > 0.7 else jaro))


def _jaccard(left, right):
    a, b = set(left.split()), set(right.split())
    return round(100 * len(a & b) / len(a | b)) if a or b else 100


def _match_assessment(term, evidence, method="normalized-levenshtein"):
    """Measure label similarity without claiming semantic confidence."""

    def normalize(value):
        return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

    query = normalize(term)
    labels = [
        normalize(item["label"])
        for item in evidence
        if isinstance(item.get("label"), str)
        and item["label"].strip()
        and len(item["label"]) <= 512
    ]

    def similarity(label):
        previous = list(range(len(label) + 1))
        for index, character in enumerate(query, 1):
            current = [index]
            for position, other in enumerate(label, 1):
                current.append(
                    min(
                        current[-1] + 1,
                        previous[position] + 1,
                        previous[position - 1] + (character != other),
                    )
                )
            previous = current
        length = max(len(query), len(label))
        return 100 if length == 0 else round(100 * (1 - previous[-1] / length))

    if method == "exact":
        score = max((100 if query == label else 0 for label in labels), default=None)
    elif method == "normalized-levenshtein":
        score = max((similarity(label) for label in labels), default=None)
    elif method == "jaro-winkler":
        score = max((_jaro_winkler(query, label) for label in labels), default=None)
    elif method == "jaccard":
        score = max((_jaccard(query, label) for label in labels), default=None)
    else:
        raise ValueError("Unsupported label matching method")
    method_id = {
        "exact": "normalized-exact-label-v1",
        "normalized-levenshtein": "normalized-levenshtein-similarity-v1",
        "jaro-winkler": "jaro-winkler-similarity-v1",
        "jaccard": "token-jaccard-similarity-v1",
    }
    return {
        "label_similarity": score,
        "scale": "0-100",
        "method": method_id[method],
        "semantic_confidence": None,
        "semantic_confidence_status": "not_assessed",
    }


def _search_concepts_once(
    term,
    endpoint,
    limit=MAX_CANDIDATES,
    profile=None,
    match_method="normalized-levenshtein",
):
    """Search an explicitly configured /search service without redirects."""
    if not isinstance(term, str) or not term.strip() or len(term) > 200:
        raise ValueError("Search term must contain 1–200 characters")
    if not isinstance(limit, int) or not 1 <= limit <= MAX_CANDIDATES:
        raise ValueError("Candidate limit must be between 1 and 50")
    if match_method not in CONFIDENCE_METHODS:
        raise ValueError("Unsupported label matching method")
    parsed = urllib.parse.urlsplit(endpoint)
    if (
        parsed.scheme not in ("https", "http")
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme == "http"
            and (profile is None or not profile.allow_insecure_http)
        )
    ):
        raise ValueError(
            "Endpoint must be an HTTP(S) base URL without credentials, query or fragment"
        )
    url = (
        endpoint.rstrip("/")
        + "/search?"
        + urllib.parse.urlencode({"term": term.strip()})
    )
    headers = {"Accept": "application/json"}
    if (
        profile is not None
        and profile.token_source != "none"
        and not (
            profile.token_source == "env"
            and not profile.token_required
            and not os.environ.get(profile.token_env)
        )
    ):
        headers["Authorization"] = "Bearer " + profile.token()
    request = urllib.request.Request(url, headers=headers)
    context = ssl.create_default_context(
        cafile=profile.ca_bundle if profile and profile.ca_bundle else certifi.where()
    )
    if profile is not None and not profile.verify_tls:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    try:
        opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPSHandler(context=context)
        )
        with opener.open(
            request,
            timeout=profile.timeout_seconds if profile else TIMEOUT,
        ) as response:
            data = response.read(MAX_RESPONSE + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError("Vocabulary service request failed") from exc
    if len(data) > MAX_RESPONSE:
        raise ValueError("Vocabulary service response exceeds 2 MiB")
    try:
        rows = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("Vocabulary service returned invalid JSON") from exc
    if not isinstance(rows, list):
        raise ValueError("Vocabulary service returned an invalid result")
    candidates = []
    by_uri = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("uri"), str)
            or not row["uri"]
            or not isinstance(row.get("label"), str)
        ):
            raise ValueError("Vocabulary service returned an invalid concept")
        uri = row["uri"]
        evidence = {
            key: row.get(key)
            for key in (
                "graph",
                "label",
                "label_language",
                "definition",
                "definition_language",
                "match_type",
                "score",
            )
        }
        if uri in by_uri:
            by_uri[uri]["evidence"].append(evidence)
        elif len(candidates) < limit:
            item = {
                "uri": uri,
                "evidence": [evidence],
                "reason": "Returned by the vocabulary service for the submitted term; review meaning in context.",
            }
            candidates.append(item)
            by_uri[uri] = item
    for item in candidates:
        item["match_assessment"] = _match_assessment(
            term.strip(), item["evidence"], match_method
        )
    return {
        "operation": "search",
        "term": term.strip(),
        "service": endpoint.rstrip("/"),
        "retrieved_at": _now(),
        "vocabulary_version": None,
        "candidates": candidates,
        "truncated": len({row["uri"] for row in rows}) > limit,
    }


def search_concepts(
    term,
    endpoint,
    limit=MAX_CANDIDATES,
    profile=None,
    match_method="normalized-levenshtein",
):
    """Search a vocabulary service, retrying a transient failure once."""
    delay = getattr(profile, "retry_delay_seconds", 1) if profile else 1
    return retry_once(
        lambda: _search_concepts_once(term, endpoint, limit, profile, match_method),
        delay,
        lambda exc: str(exc).startswith("Vocabulary service"),
    )


def _kind(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    return "object"


def _escape(key):
    return key.replace("~", "~0").replace("/", "~1")


def _struct_key(key):
    return _escape(key).replace("*", "~2")


def _query(name):
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return re.sub(r"[_\-]+", " ", name).strip().lower()


def _valid_suggested_terms(terms):
    """Validate bounded search terms at the model and search boundaries."""
    return (
        isinstance(terms, list)
        and len(terms) <= 2
        and all(
            isinstance(term, str)
            and bool(term.strip())
            and len(term) <= 200
            and not any(ord(char) < 32 for char in term)
            for term in terms
        )
    )


def _discovery(candidate, method, query):
    """Record the query and its original label score for a candidate."""
    discovery = {"method": method, "query": query}
    if candidate.get("match_assessment") is not None:
        discovery["match_assessment"] = copy.deepcopy(candidate["match_assessment"])
    return discovery


def analyze_payload(
    payload,
    endpoint,
    search=search_concepts,
    record_trace=False,
    search_time_limit=None,
    _search_cache=None,
    _search_stages=None,
    match_method="normalized-levenshtein",
):
    """Analyze observed JSON fields without transmitting example values or paths."""
    if match_method not in CONFIDENCE_METHODS:
        raise ValueError("Unsupported label matching method")
    if not isinstance(payload, (dict, list)):
        raise ValueError("Payload root must be an object or array")
    if search_time_limit is not None and (
        not isinstance(search_time_limit, int)
        or isinstance(search_time_limit, bool)
        or search_time_limit <= 0
    ):
        raise ValueError("Search time limit must be a positive number of seconds")
    fields, containers, limitations = {}, [], set()

    def walk(value, pointer, structural, name, depth):
        if depth > MAX_DEPTH:
            limitations.add("depth limit reached")
            return
        if isinstance(value, dict):
            if not value:
                containers.append(
                    {
                        "pointer": pointer,
                        "structural_path": structural,
                        "type": "object",
                        "status": "not_assessed",
                    }
                )
            for key, child in value.items():
                walk(
                    child,
                    pointer + "/" + _escape(key),
                    structural + "/" + _struct_key(key),
                    key,
                    depth + 1,
                )
        elif isinstance(value, list):
            if not value:
                containers.append(
                    {
                        "pointer": pointer,
                        "structural_path": structural,
                        "type": "array",
                        "status": "not_assessed",
                    }
                )
                return
            if len(value) > MAX_ARRAY:
                limitations.add("array observation limit reached")
            for index, child in enumerate(value[:MAX_ARRAY]):
                if isinstance(child, (dict, list)):
                    walk(
                        child,
                        pointer + "/" + str(index),
                        structural + "/*",
                        name,
                        depth + 1,
                    )
                else:
                    # Scalars in an array belong to its property, not numbered fields.
                    record(pointer, structural, name, _kind(child), array=True)
        else:
            record(pointer, structural, name, _kind(value))

    def record(pointer, structural, name, kind, array=False):
        if structural not in fields:
            if len(fields) >= MAX_FIELDS:
                limitations.add("field limit reached")
                return
            fields[structural] = {
                "pointer": pointer,
                "structural_path": structural,
                "types": [],
                "array_element_types": [],
                "query": _query(name) if name else "",
                "status": "not_searched",
                "candidates": [],
            }
        field = fields[structural]
        types = field["array_element_types"] if array else field["types"]
        if kind not in types:
            types.append(kind)
        if array and "array" not in field["types"]:
            field["types"].append("array")

    walk(payload, "", "", "", 0)
    cache = _search_cache if _search_cache is not None else {}
    deadline = (
        time.monotonic() + search_time_limit if search_time_limit is not None else None
    )
    for field in fields.values():
        term = field["query"]
        if not term or len(term) > 200:
            if record_trace:
                field["search_skip_reason"] = "invalid_search_term"
            continue
        if deadline is not None and time.monotonic() >= deadline and term not in cache:
            limitations.add("search time limit reached")
            if record_trace:
                field["search_skip_reason"] = "search_time_limit_reached"
            continue
        reused = term in cache
        if term not in cache:
            try:
                cache[term] = (search(term, endpoint), None)
            except OfflineCacheMiss as exc:
                cache[term] = (None, exc)
            except (ValueError, OSError):
                cache[term] = (None, "Vocabulary search failed")
        result, error = cache[term]
        if record_trace and reused:
            field["run_cache_hit"] = True
        if error:
            if isinstance(error, OfflineCacheMiss):
                field["status"] = "not_searched"
                field["error"] = str(error)
                field["cache"] = error.cache_info
            else:
                field["status"] = "search_failed"
                field["error"] = error
        else:
            field["candidates"] = copy.deepcopy(result["candidates"])
            stage = (_search_stages or {}).get(term, {}).get("search_stage", "broad")
            for candidate in field["candidates"]:
                candidate["discovery"] = [
                    _discovery(candidate, "direct_" + stage, term)
                ]
            field["status"] = (
                "needs_review" if result["candidates"] else "no_candidates"
            )
            field["retrieved_at"] = result.get("retrieved_at")
            if "cache" in result:
                field["cache"] = result["cache"]
            field["search_truncated"] = result.get("truncated", False)
            if field["search_truncated"]:
                limitations.add("candidate limit reached")
    summary = {
        status: sum(f["status"] == status for f in fields.values())
        for status in ("needs_review", "no_candidates", "not_searched", "search_failed")
    }
    return {
        "report_version": "1.0",
        "operation": "analyze",
        "confidence_method": match_method,
        "plugin_version": "0.1.0",
        "timestamp": _now(),
        "scope": "observed_sample_only",
        "service": endpoint.rstrip("/"),
        "vocabulary_version": None,
        "fields": list(fields.values()),
        "containers": containers,
        "summary": summary,
        "limitations": sorted(limitations),
        "partial": bool(
            limitations or summary["search_failed"] or summary["not_searched"]
        ),
    }


def _single_flight(search_once):
    """Share simultaneous identical searches within one analysis."""
    in_flight = {}
    in_flight_lock = threading.Lock()

    def search(term, base_url):
        key = (term, base_url)
        with in_flight_lock:
            future = in_flight.get(key)
            if future is None:
                future = concurrent.futures.Future()
                in_flight[key] = future
                owner = True
            else:
                owner = False
        if not owner:
            return copy.deepcopy(future.result())
        try:
            result = search_once(term, base_url)
            future.set_result(result)
            return result
        except Exception as exc:
            if isinstance(exc, OfflineCacheMiss):
                shared_error = OfflineCacheMiss(exc.cache_info["status"])
            elif isinstance(exc, ValueError):
                shared_error = ValueError(str(exc))
            elif isinstance(exc, OSError):
                shared_error = OSError(str(exc))
            else:
                shared_error = RuntimeError("Vocabulary search failed")
            future.set_exception(shared_error)
            raise
        finally:
            with in_flight_lock:
                del in_flight[key]

    return search


def analyze_two_stage(
    payload,
    endpoint,
    exact_search,
    broad_search,
    review=None,
    context=None,
    suggest=None,
    record_trace=False,
    search_time_limit=None,
    exact_batch=None,
    match_method="normalized-levenshtein",
):
    """Search exact labels before fallback, then assess only ambiguous fields."""
    stages = {}
    run_cache = {}
    prepared_exact = {}

    def search_once(term, base_url):
        if term in run_cache and run_cache[term][1] is None:
            result = copy.deepcopy(run_cache[term][0])
            result["cache"] = {
                "source": "cache",
                "status": "run_hit",
                "retrieved_at": result.get("retrieved_at"),
            }
            stage = copy.deepcopy(stages[term])
            if "exact_cache" in stage:
                stage["exact_cache"] = dict(
                    stage["exact_cache"], source="cache", status="run_hit"
                )
            if "broad_result" in stage:
                stage["broad_result"]["cache"] = result["cache"]
            stages[term] = stage
            return result
        try:
            if term in prepared_exact:
                exact = prepared_exact.pop(term)
                if isinstance(exact, Exception):
                    raise exact
            else:
                exact = exact_search(term)
            exact_status = "truncated" if exact.get("truncated") else "completed"
            exact_cache = exact.get("cache")
        except OfflineCacheMiss as exc:
            exact, exact_status = {"candidates": [], "truncated": False}, "offline_miss"
            exact_cache = exc.cache_info
        except (ValueError, OSError):
            exact, exact_status = {"candidates": [], "truncated": False}, "failed"
            exact_cache = None
        found_exact = bool(exact.get("candidates", []))
        stages[term] = {
            "search_stage": "exact" if found_exact else "broad",
            "exact_search_status": exact_status,
        }
        if record_trace:
            stages[term]["exact_result"] = copy.deepcopy(exact)
        if exact_cache:
            stages[term]["exact_cache"] = exact_cache
        if found_exact:
            run_cache[term] = (copy.deepcopy(exact), None)
            return exact
        try:
            result = broad_search(term, base_url)
        except OfflineCacheMiss:
            if record_trace:
                stages[term]["broad_offline_miss"] = True
            raise
        except (ValueError, OSError):
            if record_trace:
                stages[term]["broad_failed"] = True
            raise
        if record_trace:
            stages[term]["broad_result"] = copy.deepcopy(result)
        run_cache[term] = (copy.deepcopy(result), None)
        return result

    search = _single_flight(search_once)

    def prepare_exact(terms):
        missing = [term for term in terms if term not in run_cache]
        if exact_batch and missing:
            prepared_exact.update(exact_batch(missing))

    report = analyze_payload(
        payload,
        endpoint,
        search=search,
        record_trace=record_trace,
        search_time_limit=search_time_limit,
        _search_cache=run_cache,
        _search_stages=stages,
        match_method=match_method,
    )
    if review or suggest:
        context, context_info = _payload_llm_context(report["fields"], context)
        report["llm_context"] = context_info
        if context_info["truncated"]:
            report["partial"] = True
            report["limitations"].append("LLM payload context truncated")
    pending = []
    for field in report["fields"]:
        stage = stages.get(field["query"])
        if not stage:
            continue
        stage = copy.deepcopy(stage)
        if field.get("run_cache_hit"):
            if stage.get("exact_search_status") in ("completed", "truncated"):
                stage.setdefault("exact_cache", {})["source"] = "cache"
            if "broad_result" in stage:
                stage["broad_result"]["cache"] = {
                    "source": "cache",
                    "status": "run_hit",
                    "retrieved_at": stage["broad_result"].get("retrieved_at"),
                }
        field.update(stage)
        if stage["exact_search_status"] in ("failed", "offline_miss"):
            report["partial"] = True
            limitation = (
                "exact search unavailable offline"
                if stage["exact_search_status"] == "offline_miss"
                else "exact search failed"
            )
            if limitation not in report["limitations"]:
                report["limitations"].append(limitation)
        if field["status"] == "needs_review" and (
            stage["search_stage"] == "broad"
            or len(field["candidates"]) != 1
            or stage["exact_search_status"] != "completed"
        ):
            pending.append(field)
    _review_candidates(report, pending, review, context, record_trace)
    if suggest:
        _expand_queries(
            report,
            endpoint,
            search,
            stages,
            review,
            suggest,
            context,
            record_trace,
            prepare_exact=prepare_exact,
        )
    report["workflow"] = "exact_then_broad"
    report["llm_requested"] = bool(review)
    return report


def _review_candidates(report, fields, review, context, record_trace, expanded=False):
    """Assess candidate batches and retain per-field failures and history."""
    if not review or not fields:
        return
    if record_trace and not expanded:
        for field in fields:
            field["initial_review_candidates"] = [c["uri"] for c in field["candidates"]]
    try:
        assessments = review(fields, context)
    except Exception:
        assessments = {}
    for field in fields:
        if record_trace and expanded:
            field["expanded_review_candidates"] = [
                c["uri"] for c in field["candidates"]
            ]
        if expanded and "llm_assessment" in field:
            field["initial_llm_assessment"] = copy.deepcopy(field["llm_assessment"])
        result = assessments.get(field["structural_path"], {"status": "failed"})
        if result.get("status") == "failed":
            report["partial"] = True
            if "LLM assessment failed" not in report["limitations"]:
                report["limitations"].append("LLM assessment failed")
        else:
            result = dict(result, calibrated=False)
            if not expanded:
                result.setdefault("status", "suggested")
        field["llm_assessment"] = result


def _payload_llm_context(fields, context):
    """Build bounded domain-neutral model context from observed structure only."""
    if context is not None and (not isinstance(context, str) or len(context) > 4000):
        raise ValueError("LLM context must contain at most 4000 characters")
    supplied = bool(context and context.strip())
    prefix = (
        context.strip()
        if supplied
        else "No domain description was provided. Infer only what is supported by the observed field names, structure and types; do not assume units or meanings."
    )
    marker = "\nObserved payload fields (paths and types only): "
    items = []
    for field in fields:
        item = {"path": field["structural_path"], "types": field["types"]}
        if field.get("array_element_types"):
            item["array_element_types"] = field["array_element_types"]
        proposed = json.dumps(items + [item], ensure_ascii=False, separators=(",", ":"))
        if len(prefix) + len(marker) + len(proposed) > 4000:
            break
        items.append(item)
    if items:
        prefix += marker + json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    return prefix, {
        "source": "provided_and_payload_structure" if supplied else "payload_structure",
        "fields_included": len(items),
        "fields_total": len(fields),
        "truncated": len(items) < len(fields),
    }


def _expand_queries(
    report,
    endpoint,
    search,
    stages,
    review,
    suggest,
    context,
    record_trace=False,
    prepare_exact=None,
):
    """Search bounded model-suggested alternatives and assess real candidates."""
    fields = [
        f
        for f in report["fields"]
        if f["status"] == "no_candidates"
        or (f.get("llm_assessment") or {}).get("status") == "no_suitable_candidate"
    ]
    if not fields:
        return
    try:
        suggestions = suggest(fields, context)
    except Exception:
        suggestions = {}
    if not isinstance(suggestions, dict):
        suggestions = {}
    jobs = {}
    for field in fields:
        proposal = suggestions.get(field["structural_path"], {"status": "failed"})
        terms = proposal.get("terms", []) if isinstance(proposal, dict) else None
        if (
            not isinstance(proposal, dict)
            or proposal.get("status")
            not in (
                "suggested",
                "no_suggestions",
            )
            or not _valid_suggested_terms(terms)
        ):
            field["llm_query_suggestions"] = {"status": "failed"}
            report["partial"] = True
            if "LLM query suggestion failed" not in report["limitations"]:
                report["limitations"].append("LLM query suggestion failed")
            continue
        field["llm_query_suggestions"] = proposal
        field["alternative_searches"] = []
        used = set()
        for term in terms:
            term = " ".join(term.split())
            normalized = unicodedata.normalize("NFKC", term).casefold()
            if (
                normalized == unicodedata.normalize("NFKC", field["query"]).casefold()
                or normalized in used
            ):
                continue
            used.add(normalized)
            jobs.setdefault(term, []).append(field)

    def lookup(term):
        try:
            return search(term, endpoint), None
        except (ValueError, OSError):
            return None, "Vocabulary search failed"

    if prepare_exact:
        prepare_exact(list(jobs))
    fields_to_review = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for term, (result, error) in zip(jobs, pool.map(lookup, jobs)):
            stage = stages.get(term, {})
            for field in jobs[term]:
                details = {
                    "query": term,
                    "status": "failed" if error else "completed",
                    "candidate_uris": [],
                }
                details.update(stage)
                field["alternative_searches"].append(details)
                if error:
                    if not field["candidates"]:
                        field["status"] = "search_failed"
                    report["partial"] = True
                    if (
                        "alternative vocabulary search failed"
                        not in report["limitations"]
                    ):
                        report["limitations"].append(
                            "alternative vocabulary search failed"
                        )
                    continue
                if stage.get("exact_search_status") == "failed":
                    report["partial"] = True
                    if "alternative exact search failed" not in report["limitations"]:
                        report["limitations"].append("alternative exact search failed")
                details["candidate_uris"] = [c["uri"] for c in result["candidates"]]
                details["retrieved_at"] = result.get("retrieved_at")
                if "cache" in result:
                    details["cache"] = result["cache"]
                details["search_truncated"] = result.get("truncated", False)
                if details["search_truncated"]:
                    field["search_truncated"] = True
                    report["partial"] = True
                    if "candidate limit reached" not in report["limitations"]:
                        report["limitations"].append("candidate limit reached")
                found = []
                for original in result["candidates"]:
                    candidate = copy.deepcopy(original)
                    candidate["discovery"] = [
                        _discovery(
                            candidate,
                            "llm_suggested_" + stage.get("search_stage", "broad"),
                            term,
                        )
                    ]
                    existing = next(
                        (
                            c
                            for c in field["candidates"]
                            if c["uri"] == candidate["uri"]
                        ),
                        None,
                    )
                    if existing is not None:
                        for provenance in candidate["discovery"]:
                            if provenance not in existing.setdefault("discovery", []):
                                existing["discovery"].append(provenance)
                        for evidence in candidate.get("evidence", []):
                            if evidence not in existing["evidence"]:
                                existing["evidence"].append(evidence)
                    else:
                        found.append(candidate)
                if found:
                    combined = field["candidates"] + found

                    def priority(candidate):
                        methods = {
                            item.get("method")
                            for item in candidate.get("discovery", [])
                        }
                        if "llm_suggested_exact" in methods:
                            return 0
                        if "llm_suggested_broad" in methods:
                            return 1
                        return 2

                    combined.sort(key=priority)
                    if len(combined) > MAX_CANDIDATES:
                        field["search_truncated"] = True
                        report["partial"] = True
                        if "candidate limit reached" not in report["limitations"]:
                            report["limitations"].append("candidate limit reached")
                    field["candidates"] = combined[:MAX_CANDIDATES]
                if result["candidates"]:
                    field["status"] = "needs_review"
                    fields_to_review[field["structural_path"]] = field
    _review_candidates(
        report,
        list(fields_to_review.values()),
        review,
        context,
        record_trace,
        expanded=True,
    )
    report["summary"] = {
        status: sum(f["status"] == status for f in report["fields"])
        for status in ("needs_review", "no_candidates", "not_searched", "search_failed")
    }


def serialize_semantics(artifact, format):
    """Serialize the extension's payload mapping model in an ODPS format."""
    if format == "application/json":
        return json.dumps(artifact, ensure_ascii=False, indent=2) + "\n"
    if format == "application/yaml":
        return yaml.safe_dump(artifact, sort_keys=False, allow_unicode=True)
    serializers = {
        "text/turtle": "turtle",
        "application/rdf+xml": "xml",
        "application/ld+json": "json-ld",
        "application/n-triples": "nt",
        "application/trig": "trig",
        "application/n-quads": "nquads",
    }
    if format not in serializers:
        raise ValueError("Unsupported semantic document format")
    from rdflib import BNode, Dataset, Graph, Literal, Namespace, RDF, URIRef, XSD

    vocab = Namespace("urn:odp-sdk:semantics:v1:")
    dataset = (
        Dataset() if format in ("application/trig", "application/n-quads") else None
    )
    graph = dataset.default_context if dataset is not None else Graph()
    graph.bind("odpsem", vocab)
    root = BNode()
    graph.add((root, RDF.type, vocab.PayloadSemantics))
    for key in (
        "format_version",
        "scope",
        "path_notation",
        "service",
        "generated_at",
        "confidenceMethod",
    ):
        value = artifact.get(key)
        if value is not None:
            graph.add(
                (
                    root,
                    vocab[key],
                    (
                        Literal(value, datatype=XSD.dateTime)
                        if key == "generated_at"
                        else Literal(value)
                    ),
                )
            )
    for path in artifact["unresolved_paths"]:
        graph.add((root, vocab.unresolvedPath, Literal(path)))
    for mapping in artifact["mappings"]:
        node = BNode()
        graph.add((root, vocab.mapping, node))
        graph.add((node, RDF.type, vocab.FieldMapping))
        if not urllib.parse.urlsplit(mapping["concept_uri"]).scheme or any(
            c.isspace() for c in mapping["concept_uri"]
        ):
            raise ValueError("RDF mapping requires an absolute concept URI")
        graph.add((node, vocab.concept, URIRef(mapping["concept_uri"])))
        if mapping.get("confidence") is not None:
            graph.add((node, vocab.confidence, Literal(mapping["confidence"])))
        for key in ("structural_path", "observed_pointer", "decision", "selection"):
            graph.add((node, vocab[key], Literal(mapping[key])))
        for key in ("discovery",):
            if mapping.get(key) is not None:
                graph.add(
                    (
                        node,
                        vocab[key],
                        Literal(
                            json.dumps(mapping[key], ensure_ascii=False, sort_keys=True)
                        ),
                    )
                )
    return (dataset if dataset is not None else graph).serialize(
        format=serializers[format]
    )


def _semantic_snippet(artifact, artifact_reference, inline, format, serialized=None):
    """Wrap a validated semantic document in an ODPS semantics snippet."""
    if format not in SEMANTIC_FORMATS:
        raise ValueError("Unsupported semantic document format")
    if not inline and (
        not isinstance(artifact_reference, str)
        or not artifact_reference
        or "#" in artifact_reference
        or urllib.parse.urlsplit(artifact_reference).scheme
        or artifact_reference.startswith("/")
    ):
        raise ValueError(
            "Artifact reference must be a relative path without a fragment"
        )
    profile = (
        {
            "format": format,
            "spec": (
                serialized
                if serialized is not None
                else serialize_semantics(artifact, format)
            ),
        }
        if inline
        else {"$ref": artifact_reference}
    )
    snippet = {
        "product": {
            "semantics": {
                "generatedAt": artifact["generated_at"],
                "payloads": {"default": profile},
            }
        }
    }
    schema = json.loads(
        (Path(__file__).parent / "data" / "odps-4.3-development.json").read_text(
            encoding="utf-8"
        )
    )
    check = {
        "$schema": schema["$schema"],
        "$defs": schema["$defs"],
        "$ref": "#/$defs/Semantics",
    }
    jsonschema.Draft202012Validator(check).validate(snippet["product"]["semantics"])
    return snippet


def _semantic_document(report, decisions=None, generated_at=None):
    """Produce a semantic document from analysis and optional decisions."""
    if (
        report.get("report_version") != "1.0"
        or report.get("operation") != "analyze"
        or not isinstance(report.get("fields"), list)
    ):
        raise ValueError("Expected an analysis report version 1.0")
    if decisions is not None and (
        not isinstance(decisions, dict)
        or decisions.get("version") != "1.0"
        or not isinstance(decisions.get("decisions"), list)
    ):
        raise ValueError("Expected review decisions version 1.0")
    contracts = [("analysis-report.schema.json", report)]
    if decisions is not None:
        contracts.append(("review-decisions.schema.json", decisions))
    for filename, instance in contracts:
        contract = json.loads(
            (Path(__file__).parent / "data" / filename).read_text(encoding="utf-8")
        )
        try:
            jsonschema.Draft202012Validator(contract).validate(instance)
        except jsonschema.ValidationError as exc:
            raise ValueError("Invalid report or review decisions") from exc
    confidence_method = report.get("confidence_method", "normalized-levenshtein")
    if confidence_method not in CONFIDENCE_METHODS:
        raise ValueError("Unsupported label matching method")
    by_path = {}
    for field in report["fields"]:
        path = field.get("structural_path")
        if not isinstance(path, str) or path in by_path:
            raise ValueError("Invalid or duplicate report field")
        by_path[path] = field
    automatic = decisions is None
    if automatic:
        entries = []
        for path, field in by_path.items():
            candidates = field.get("candidates", [])
            llm = field.get("llm_assessment") or {}
            uri = llm.get("candidate_uri") if llm.get("status") == "suggested" else None
            exact = [
                item
                for item in candidates
                if any(e.get("match_type") == "exact" for e in item.get("evidence", []))
                and (
                    not item.get("discovery")
                    or any(
                        d.get("method") in ("direct_exact", "direct_broad")
                        for d in item["discovery"]
                    )
                )
            ]
            if (
                uri is None
                and not llm
                and len(exact) == 1
                and not field.get("search_truncated")
                and field.get("exact_search_status") not in ("failed", "offline_miss")
            ):
                uri = exact[0]["uri"]
            if uri is not None:
                entries.append(
                    {"structural_path": path, "decision": "accept", "uri": uri}
                )
    else:
        entries = decisions["decisions"]
    mappings, seen = [], set()
    for decision in entries:
        if not isinstance(decision, dict):
            raise ValueError("Invalid review decision")
        path, status = decision.get("structural_path"), decision.get("decision")
        if (
            path not in by_path
            or path in seen
            or status not in ("accept", "reject", "unresolved")
        ):
            raise ValueError(
                "Review decision has an unknown or duplicate path or status"
            )
        seen.add(path)
        if status == "accept":
            uri = decision.get("uri")
            matches = [
                c for c in by_path[path].get("candidates", []) if c.get("uri") == uri
            ]
            if len(matches) != 1:
                raise ValueError("Accepted URI must identify a reported candidate")
            mapping = {
                "structural_path": path,
                "observed_pointer": by_path[path]["pointer"],
                "concept_uri": uri,
                "confidence": _match_assessment(
                    by_path[path].get("query", ""),
                    matches[0]["evidence"],
                    confidence_method,
                )["label_similarity"],
                "decision": "proposed" if automatic else "accepted",
                "selection": (
                    "explicit"
                    if not automatic
                    else (
                        "llm"
                        if (by_path[path].get("llm_assessment") or {}).get(
                            "candidate_uri"
                        )
                        == uri
                        else "automatic"
                    )
                ),
            }
            if matches[0].get("discovery"):
                mapping["discovery"] = [
                    {"method": method}
                    for method in dict.fromkeys(
                        d["method"] for d in matches[0]["discovery"]
                    )
                ]
            mappings.append(mapping)
    unresolved = sorted(set(by_path) - {m["structural_path"] for m in mappings})
    artifact = {
        "format_version": "1.0",
        "kind": "payload_semantic_mappings",
        "scope": "observed_sample_only",
        "path_notation": "JSON Pointer with array indices replaced by *; object-key * escaped as ~2",
        "service": report.get("service"),
        "generated_at": generated_at or _now(),
        "confidenceMethod": confidence_method,
        "mappings": mappings,
        "unresolved_paths": unresolved,
    }
    artifact_schema = json.loads(
        (Path(__file__).parent / "data" / "semantic-document.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(artifact_schema).validate(artifact)
    return artifact


def export_semantics(
    report,
    decisions=None,
    artifact_reference=None,
    *,
    inline=False,
    format="application/json",
    generated_at=None,
):
    """Produce a semantic document and an ODPS 4.3 development snippet."""
    artifact = _semantic_document(report, decisions, generated_at)
    return artifact, _semantic_snippet(artifact, artifact_reference, inline, format)
