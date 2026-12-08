"""Bounded vocabulary search, sample analysis and reviewed draft export."""

import datetime
import json
import re
import ssl
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import jsonschema
import certifi

SCHEMA_REVISION = "8a5cd0d0c373ff023566b7b4b87f7878858ae03c"
MAX_INPUT = 2 * 1024 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
MAX_DEPTH = 30
MAX_ARRAY = 100
MAX_FIELDS = 200
MAX_CANDIDATES = 20
TIMEOUT = 10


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
    else:
        raise ValueError("Unsupported label matching method")
    return {
        "label_similarity": score,
        "scale": "0-100",
        "method": (
            "normalized-levenshtein-similarity-v1"
            if method == "normalized-levenshtein"
            else "normalized-exact-label-v1"
        ),
        "semantic_confidence": None,
        "semantic_confidence_status": "not_assessed",
    }


def search_concepts(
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
        raise ValueError("Candidate limit must be between 1 and 20")
    if match_method not in ("exact", "normalized-levenshtein"):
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
    if profile is not None and profile.token_source != "none":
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
            timeout=min(profile.timeout_seconds, TIMEOUT) if profile else TIMEOUT,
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


def analyze_payload(payload, endpoint, search=search_concepts):
    """Analyze observed JSON fields without transmitting example values or paths."""
    if not isinstance(payload, (dict, list)):
        raise ValueError("Payload root must be an object or array")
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
    cache = {}
    deadline = time.monotonic() + 30
    for field in fields.values():
        term = field["query"]
        if not term or len(term) > 200:
            continue
        if time.monotonic() >= deadline and term not in cache:
            limitations.add("search time limit reached")
            continue
        if term not in cache:
            try:
                cache[term] = (search(term, endpoint), None)
            except (ValueError, OSError):
                cache[term] = (None, "Vocabulary search failed")
        result, error = cache[term]
        if error:
            field["status"] = "search_failed"
            field["error"] = error
        else:
            field["candidates"] = result["candidates"]
            field["status"] = (
                "needs_review" if result["candidates"] else "no_candidates"
            )
            field["retrieved_at"] = result.get("retrieved_at")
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


def export_semantics(report, decisions, artifact_reference):
    """Produce a reviewed JSON semantic document and ODPS 4.3 draft snippet."""
    if (
        report.get("report_version") != "1.0"
        or report.get("operation") != "analyze"
        or not isinstance(report.get("fields"), list)
    ):
        raise ValueError("Expected an analysis report version 1.0")
    if (
        not isinstance(decisions, dict)
        or decisions.get("version") != "1.0"
        or not isinstance(decisions.get("decisions"), list)
    ):
        raise ValueError("Expected review decisions version 1.0")
    if (
        not isinstance(artifact_reference, str)
        or not artifact_reference
        or "#" in artifact_reference
        or urllib.parse.urlsplit(artifact_reference).scheme
        or artifact_reference.startswith("/")
    ):
        raise ValueError(
            "Artifact reference must be a relative path without a fragment"
        )
    for filename, instance in (
        ("analysis-report.schema.json", report),
        ("review-decisions.schema.json", decisions),
    ):
        contract = json.loads(
            (Path(__file__).parent / "data" / filename).read_text(encoding="utf-8")
        )
        try:
            jsonschema.Draft202012Validator(contract).validate(instance)
        except jsonschema.ValidationError as exc:
            raise ValueError("Invalid report or review decisions") from exc
    by_path = {}
    for field in report["fields"]:
        path = field.get("structural_path")
        if not isinstance(path, str) or path in by_path:
            raise ValueError("Invalid or duplicate report field")
        by_path[path] = field
    mappings, seen = [], set()
    for decision in decisions["decisions"]:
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
            mappings.append(
                {
                    "structural_path": path,
                    "observed_pointer": by_path[path]["pointer"],
                    "concept_uri": uri,
                    "evidence": matches[0]["evidence"],
                    "match_assessment": matches[0].get("match_assessment"),
                    "decision": "accepted",
                }
            )
    unresolved = sorted(set(by_path) - {m["structural_path"] for m in mappings})
    artifact = {
        "format_version": "1.0",
        "kind": "payload_semantic_mappings",
        "scope": "observed_sample_only",
        "path_notation": "JSON Pointer with array indices replaced by *; object-key * escaped as ~2",
        "service": report.get("service"),
        "generated_at": _now(),
        "mappings": mappings,
        "unresolved_paths": unresolved,
    }
    artifact_schema = json.loads(
        (Path(__file__).parent / "data" / "semantic-document.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator(artifact_schema).validate(artifact)
    snippet = {
        "product": {
            "semantics": {"payloads": {"default": {"$ref": artifact_reference}}}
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
    return artifact, snippet
