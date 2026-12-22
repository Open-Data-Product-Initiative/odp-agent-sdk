"""Bounded vocabulary search, sample analysis and reviewed draft export."""

import datetime
from collections import Counter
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

# The bundled schemas are a snapshot of the unpublished ODPS 4.3 draft.
SCHEMA_REVISION = "c5bb79f + local semantics alignment"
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


def _professional_scorer(method, fresh=False):
    """Load and authorize the separately installed professional method."""
    try:
        import professional_semantics
    except ImportError as exc:
        if exc.name == "professional_semantics":
            raise ValueError(
                "Method %s requires the professional-semantics extension" % method
            ) from None
        raise ValueError(
            "Cannot load professional-semantics; check its installation and dependencies"
        ) from None
    if fresh:
        professional_semantics.clear_authorization()
    return professional_semantics.get_scorer(method)


def _professional_workflow(fresh=False):
    """Load and authorize the optional LLM workflow."""
    try:
        import professional_semantics
    except ImportError as exc:
        if exc.name == "professional_semantics":
            raise ValueError(
                "--llm requires the professional-semantics extension"
            ) from None
        raise ValueError(
            "Cannot load professional-semantics; check its installation and dependencies"
        ) from None
    if not callable(getattr(professional_semantics, "get_llm_workflow", None)):
        raise ValueError("Upgrade professional-semantics to use --llm")
    if fresh:
        professional_semantics.clear_authorization()
    return professional_semantics.get_llm_workflow()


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
    elif method in ("jaro-winkler", "jaccard"):
        scorer = _professional_scorer(method)
        score = max((scorer(query, label) for label in labels), default=None)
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
    if match_method in ("jaro-winkler", "jaccard"):
        _professional_scorer(match_method)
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


def _discovery(candidate, method, query):
    """Record the query and its original label score for a candidate."""
    discovery = {"method": method, "query": query}
    if candidate.get("match_assessment") is not None:
        discovery["match_assessment"] = copy.deepcopy(candidate["match_assessment"])
    return discovery


class _SearchTimeLimit(Exception):
    """An additional search was not started after the deadline."""


def analyze_payload(
    payload,
    endpoint,
    search=search_concepts,
    record_trace=False,
    search_time_limit=None,
    _search_cache=None,
    _search_stages=None,
    match_method="normalized-levenshtein",
    _prefetch=None,
    _parallel_workers=1,
):
    """Analyze observed JSON fields without transmitting example values or paths."""
    if match_method not in CONFIDENCE_METHODS:
        raise ValueError("Unsupported label matching method")
    if match_method in ("jaro-winkler", "jaccard"):
        _professional_scorer(match_method)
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
    prefetched = set()
    if _prefetch:
        terms = list(
            dict.fromkeys(
                f["query"]
                for f in fields.values()
                if f["query"]
                and len(f["query"]) <= 200
                and not any(ord(c) < 32 for c in f["query"])
            )
        )
        prefetched = set(_prefetch(terms, deadline) or ())
    parallel_results = {}
    if _parallel_workers > 1:
        terms = iter(
            dict.fromkeys(
                f["query"]
                for f in fields.values()
                if f["query"] and len(f["query"]) <= 200
            )
        )

        def perform(term):
            try:
                return search(term, endpoint), None
            except (OfflineCacheMiss, _SearchTimeLimit) as exc:
                return None, exc
            except (ValueError, OSError):
                return None, "Vocabulary search failed"

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=_parallel_workers
        ) as pool:
            active = {}

            def fill():
                while len(active) < _parallel_workers and (
                    deadline is None or time.monotonic() < deadline
                ):
                    try:
                        term = next(terms)
                    except StopIteration:
                        break
                    active[pool.submit(perform, term)] = term

            fill()
            while active:
                done, _ = concurrent.futures.wait(
                    active, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for future in done:
                    term = active.pop(future)
                    parallel_results[term] = future.result()
                fill()
    seen = set()
    for field in fields.values():
        term = field["query"]
        if not term or len(term) > 200:
            if record_trace:
                field["search_skip_reason"] = "invalid_search_term"
            continue
        if (
            deadline is not None
            and time.monotonic() >= deadline
            and term not in cache
            and term not in prefetched
            and term not in parallel_results
        ):
            limitations.add("search time limit reached")
            if record_trace:
                field["search_skip_reason"] = "search_time_limit_reached"
            continue
        reused = term in seen or (term in cache and term not in parallel_results)
        seen.add(term)
        if term in parallel_results:
            cache[term] = parallel_results[term]
        if term not in cache:
            try:
                cache[term] = (search(term, endpoint), None)
            except (OfflineCacheMiss, _SearchTimeLimit) as exc:
                cache[term] = (None, exc)
            except (ValueError, OSError):
                cache[term] = (None, "Vocabulary search failed")
        result, error = cache[term]
        if record_trace and reused:
            field["run_cache_hit"] = True
        if error:
            if isinstance(error, _SearchTimeLimit):
                field["status"] = "not_searched"
                limitations.add("search time limit reached")
                if record_trace:
                    field["search_skip_reason"] = "search_time_limit_reached"
            elif isinstance(error, OfflineCacheMiss):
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
        "plugin_version": "0.1.2.dev0",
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
    initial_exact_prefetch=None,
    parallel_workers=1,
):
    """Search exact labels before fallback, then assess only ambiguous fields."""
    workflow = _professional_workflow() if review or suggest else None
    stages = {}
    run_cache = {}
    prepared_exact = {}
    deadline_ref, initial = [None], [True]

    def prefetch_initial(terms, deadline):
        deadline_ref[0] = deadline
        values = initial_exact_prefetch(terms, deadline)
        prepared_exact.update(values)
        return set(values)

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
        if (
            initial[0]
            and deadline_ref[0] is not None
            and time.monotonic() >= deadline_ref[0]
        ):
            raise _SearchTimeLimit()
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
        _prefetch=prefetch_initial if initial_exact_prefetch else None,
        _parallel_workers=parallel_workers,
    )
    initial[0] = False
    has_context = bool(context and context.strip())
    if review or suggest:
        context, context_info = workflow._payload_llm_context(report["fields"], context)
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
            has_context
            or stage["search_stage"] == "broad"
            or len(field["candidates"]) != 1
            or stage["exact_search_status"] != "completed"
        ):
            pending.append(field)
    if review:
        workflow._review_candidates(report, pending, review, context, record_trace)
    if suggest:
        workflow._expand_queries(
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


def _review_candidates(*args, **kwargs):
    """Delegate compatibility calls to the authorized professional workflow."""
    return _professional_workflow()._review_candidates(*args, **kwargs)


def _payload_llm_context(*args, **kwargs):
    """Delegate compatibility calls to the authorized professional workflow."""
    return _professional_workflow()._payload_llm_context(*args, **kwargs)


def _expand_queries(*args, **kwargs):
    """Delegate compatibility calls to the authorized professional workflow."""
    return _professional_workflow()._expand_queries(*args, **kwargs)


def _selected_confidence(field, uri):
    if not uri:
        return None
    model = field.get("llm_assessment") or {}
    if model.get("candidate_uri") == uri and model.get("status") == "suggested":
        return model.get("confidence")
    for candidate in field.get("candidates", []):
        if candidate.get("conceptUri") != uri:
            continue
        for score in candidate.get("scores", []):
            if score["kind"] == "modelEstimate":
                low, high = score["scale"]["minimum"], score["scale"]["maximum"]
                value = score["value"]
                if low <= value <= high and high > low:
                    return (
                        value
                        if (low, high) == (0, 100)
                        else round(100 * (value - low) / (high - low), 2)
                    )
    return None


def field_meanings(artifact, report):
    """Render payload meanings with candidate-specific model confidence."""
    counts = Counter(field["payload_field"] for field in artifact["fields"])
    evidence = {
        field.get("path", field.get("structural_path")): field
        for field in report["fields"]
    }
    reasons = {
        (result["path"], result["outcome"]["conceptUri"]): result["reason"]
        for phase in report.get("process", {}).get("phases", [])
        if phase["kind"] == "candidateAssessment" and phase.get("model")
        for result in phase.get("fieldResults", [])
        if result.get("outcome", {}).get("conceptUri") and result.get("reason")
    }
    rows = []
    for field in artifact["fields"]:
        term, path = field["payload_field"], field["payload_path"]
        concept = field["matched_concept"] or {}
        label = concept.get("label")
        uri = concept.get("uri")
        source = evidence.get(path, {})
        model = source.get("llm_assessment") or {}
        texts = [field.get("payload_description")]
        texts.extend(d["definition"] for d in concept.get("vocabulary_definitions", []))
        description = " ".join(
            dict.fromkeys(t.strip() for t in texts if t and t.strip())
        )
        if not description and uri:
            description = reasons.get((path, uri))
            if not description and model.get("candidate_uri") == uri:
                description = model.get("reason")
        row = {
            "source_term": term,
            "found_semantic_term": label or None,
            "description": description or "No description is documented.",
            "url": uri,
            "confidence": _selected_confidence(source, uri),
        }
        if counts[term] > 1:
            row["source_path"] = path
        rows.append(row)
    return rows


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
    if artifact.get("fields"):
        from rdflib.namespace import DCTERMS

        graph.add((root, DCTERMS.description, Literal(_payload_description(artifact))))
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
    from .assessment import require_format_checker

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
    if inline and artifact.get("fields"):
        profile = {"description": _payload_description(artifact), **profile}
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
    jsonschema.Draft202012Validator(
        check, format_checker=require_format_checker()
    ).validate(snippet["product"]["semantics"])
    return snippet


def _schema_description(schema, path):
    """Read description annotations on inline JSON Schema properties and array items."""
    node = schema
    for token in path.split("/")[1:]:
        if not isinstance(node, dict):
            return None
        name = token.replace("~2", "*").replace("~1", "/").replace("~0", "~")
        properties = node.get("properties", {})
        if not isinstance(properties, dict):
            raise ValueError("Invalid properties in payload schema")
        node = node.get("items") if token == "*" else properties.get(name)
    return node.get("description") if isinstance(node, dict) else None


def _matched_concept(mapping, field):
    candidate = next(
        (
            c
            for c in field.get("candidates", [])
            if c.get("uri", c.get("conceptUri")) == mapping["concept_uri"]
        ),
        {},
    )
    evidence = [e for e in candidate.get("evidence", []) if isinstance(e, dict)]
    label = candidate.get("label") or next(
        (
            e["label"]
            for e in evidence
            if isinstance(e.get("label"), str) and e["label"]
        ),
        None,
    )
    definitions = []
    for entry in evidence:
        if isinstance(entry.get("definition"), str) and entry["definition"].strip():
            item = {
                k: entry[k]
                for k in ("definition", "definition_language", "graph")
                if isinstance(entry.get(k), str) and entry[k]
            }
            if item not in definitions:
                definitions.append(item)
    return {
        "label": label,
        "uri": mapping["concept_uri"],
        "definition_status": "provided" if definitions else "none_returned",
        "vocabulary_definitions": definitions,
    }


def _described_document(document, report, payload_schema=None):
    """Explain the payload and vocabulary decisions using their separate evidence."""
    previous = {
        f["payload_path"]: f["payload_description"] for f in document.get("fields", [])
    }
    if payload_schema is not None and not isinstance(payload_schema, dict):
        raise ValueError("Expected a JSON Schema object for the payload")
    description = (payload_schema or {}).get("description", document.get("description"))
    fields = []
    mappings = {m["structural_path"]: m for m in document["mappings"]}
    for field in report["fields"]:
        path = field.get("structural_path", field.get("path"))
        token = path.rsplit("/", 1)[-1]
        name = (
            None
            if token == "*"
            else token.replace("~2", "*").replace("~1", "/").replace("~0", "~")
        )
        annotation = _schema_description(payload_schema, path)
        mapping = mappings.get(path)
        fields.append(
            {
                "payload_field": name,
                "payload_path": path,
                "payload_description": (
                    annotation
                    if isinstance(annotation, str) and annotation.strip()
                    else previous.get(path)
                ),
                "mapping_status": mapping["decision"] if mapping else "unresolved",
                "matched_concept": (
                    _matched_concept(mapping, field) if mapping else None
                ),
            }
        )
    technical = {
        k: v
        for k, v in document.items()
        if k not in ("description", "fields", "format_version")
    }
    overview = (
        {"description": description}
        if isinstance(description, str) and description.strip()
        else {}
    )
    return {**overview, "fields": fields, "format_version": "1.1", **technical}


def _payload_description(document):
    sections = [document["description"]] if document.get("description") else []
    for field in document["fields"]:
        term = (
            field["payload_field"]
            if field["payload_field"] is not None
            else "Array item"
        )
        lines = [
            f"{term} ({field['payload_path']})",
            "Dataset meaning: " + (field["payload_description"] or "Undocumented."),
        ]
        concept = field["matched_concept"]
        if concept is None:
            lines.append("Vocabulary match: unresolved.")
        else:
            label, uri = concept["label"], concept["uri"]
            target = f"{label} ({uri})" if label else uri
            lines.append(f"{field['mapping_status'].capitalize()} concept: {target}")
            definitions = dict.fromkeys(
                e["definition"] for e in concept["vocabulary_definitions"]
            )
            lines.extend(
                "Vocabulary definition: " + text
                for text in definitions or ["none returned."]
            )
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


def _semantic_document(report, decisions=None, generated_at=None, payload_schema=None):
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
    artifact = _described_document(artifact, report, payload_schema)
    artifact_schema = json.loads(
        (Path(__file__).parent / "data" / "semantic-document.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(artifact_schema).validate(artifact)
    return artifact


def _vocabulary_endpoints(report):
    """Yield vocabulary operations whose source can be identified."""
    if "process" in report:
        for phase in report["process"].get("phases", []):
            for field in phase.get("fieldResults", []):
                for search in field.get("searches", []):
                    if search.get("source") and search["status"] != "notRun":
                        yield search.get("searchMethod"), search["source"]
        return
    for field in report.get("fields", []):
        if field.get("status") == "not_searched":
            continue
        for search in (field, *field.get("alternative_searches", [])):
            if report.get("exact_service") and search.get("exact_search_status") in (
                "completed",
                "truncated",
                "failed",
            ):
                yield "exactLabel", report["exact_service"]
            if (
                report.get("service")
                and not search.get("broad_offline_miss")
                and (
                    report.get("workflow") != "exact_then_broad"
                    or search.get("search_stage") == "broad"
                )
            ):
                yield "broad", report["service"]


def _add_vocabulary_sources(semantics, report, artifact):
    """Link recorded vocabulary endpoints to the generated payload."""
    sources = semantics.get("sources", [])
    used = []
    for method, endpoint in dict.fromkeys(_vocabulary_endpoints(report)):
        if method == "exactLabel":
            base, name = "skos", "SKOS preferred-label lookup (SPARQL)"
        elif method == "broad":
            base, name = "vocabularySearch", "Vocabulary search API"
            endpoint = endpoint.rstrip("/") + "/search"
        else:
            continue
        match = next((s for s in sources if s.get("apiURL") == endpoint), None)
        if match is None:
            ids = {s["id"] for s in sources}
            source_id = base
            suffix = 2
            while source_id in ids:
                source_id = f"{base}{suffix}"
                suffix += 1
            match = {
                "id": source_id,
                "name": name,
                "type": "vocabulary-service",
                "apiURL": endpoint,
            }
            sources.append(match)
        if match["id"] not in used:
            used.append(match["id"])
    if used:
        semantics["sources"] = sources
        if "$ref" not in artifact:
            artifact["sources"] = used


def export_semantics(
    report,
    decisions=None,
    artifact_reference=None,
    *,
    inline=False,
    format="application/json",
    generated_at=None,
    payload_schema=None,
    json_layout="detailed",
):
    """Produce a semantic document and an ODPS 4.3 development snippet."""
    artifact = _semantic_document(report, decisions, generated_at, payload_schema)
    if json_layout not in ("detailed", "fields"):
        raise ValueError("Unsupported JSON export layout")
    if json_layout == "fields" and format != "application/json":
        raise ValueError("Field meanings require application/json")
    content = field_meanings(artifact, report) if json_layout == "fields" else artifact
    serialized = serialize_semantics(content, format) if inline else None
    snippet = _semantic_snippet(artifact, artifact_reference, inline, format, serialized)
    semantics = snippet["product"]["semantics"]
    _add_vocabulary_sources(semantics, report, semantics["payloads"]["default"])
    return content, snippet
