"""Exact SKOS prefLabel lookup using an explicitly configured SPARQL endpoint."""

import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

import certifi

from .core import MAX_CANDIDATES, MAX_RESPONSE, TIMEOUT, _NoRedirect, _match_assessment


def search_exact(term, profile, language="en", match_method="normalized-levenshtein"):
    """Query a named read-only connection for exact preferred labels."""
    if (
        not isinstance(term, str)
        or not term.strip()
        or len(term) > 200
        or any(ord(c) < 32 for c in term)
    ):
        raise ValueError("Invalid exact search term")
    if not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language):
        raise ValueError("Invalid language tag")
    literal = json.dumps(term.strip(), ensure_ascii=False) + "@" + language.lower()
    query = """PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?graph ?uri ?definition WHERE {
 GRAPH ?graph { ?uri skos:prefLabel %s .
 OPTIONAL { ?uri skos:definition ?definition . FILTER(LANG(?definition) = %s) } }
} LIMIT %d""" % (literal, json.dumps(language.lower()), MAX_CANDIDATES + 1)
    url = (
        profile.base_url
        + ("&" if "?" in profile.base_url else "?")
        + urllib.parse.urlencode({"query": query})
    )
    headers = {"Accept": "application/sparql-results+json"}
    if profile.token_source != "none":
        headers["Authorization"] = "Bearer " + profile.token()
    ctx = ssl.create_default_context(cafile=profile.ca_bundle or certifi.where())
    if not profile.verify_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPSHandler(context=ctx)
        )
        with opener.open(
            urllib.request.Request(url, headers=headers),
            timeout=min(profile.timeout_seconds, TIMEOUT),
        ) as response:
            data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ValueError("SPARQL response exceeds 2 MiB")
        rows = json.loads(data.decode("utf-8"))["results"]["bindings"]
        if not isinstance(rows, list):
            raise ValueError("Invalid SPARQL response")
        candidates = {}
        for row in rows[:MAX_CANDIDATES]:
            uri, graph = row["uri"]["value"], row["graph"]["value"]
            if not isinstance(uri, str) or not uri or not isinstance(graph, str):
                raise ValueError("Invalid SPARQL result")
            definition = row.get("definition", {})
            evidence = {
                "graph": graph,
                "label": term.strip(),
                "label_language": language.lower(),
                "definition": definition.get("value"),
                "definition_language": definition.get("xml:lang"),
                "match_type": "exact",
                "score": None,
            }
            candidates.setdefault(
                uri,
                {
                    "uri": uri,
                    "evidence": [],
                    "reason": "Exact SKOS preferred label; meaning requires review.",
                },
            )["evidence"].append(evidence)
        for candidate in candidates.values():
            candidate["match_assessment"] = _match_assessment(
                term, candidate["evidence"], match_method
            )
        return {
            "candidates": list(candidates.values()),
            "truncated": len(rows) > MAX_CANDIDATES,
        }
    except (
        urllib.error.URLError,
        OSError,
        UnicodeError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError("SPARQL exact search failed") from exc


def search_exact_batch(
    terms, profile, language="en", match_method="normalized-levenshtein"
):
    """Search several preferred labels in one bounded SPARQL request."""
    if not isinstance(terms, list) or not 1 <= len(terms) <= 20:
        raise ValueError("Expected one to twenty terms")
    if any(
        not isinstance(t, str)
        or not t.strip()
        or len(t) > 200
        or any(ord(c) < 32 for c in t)
        for t in terms
    ):
        raise ValueError("Invalid exact search term")
    if not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language):
        raise ValueError("Invalid language tag")
    if match_method not in ("exact", "normalized-levenshtein"):
        raise ValueError("Unsupported label matching method")
    language = language.lower()
    unique = list(dict.fromkeys(t.strip() for t in terms))
    values = " ".join(
        json.dumps(t, ensure_ascii=False) + "@" + language for t in unique
    )
    bound = len(unique) * (MAX_CANDIDATES + 1)
    query = """PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?label ?graph ?uri ?definition WHERE {
 VALUES ?label { %s }
 GRAPH ?graph { ?uri skos:prefLabel ?label .
 OPTIONAL { ?uri skos:definition ?definition . FILTER(LANG(?definition) = %s) } }
} LIMIT %d""" % (values, json.dumps(language), bound + 1)
    url = (
        profile.base_url
        + ("&" if "?" in profile.base_url else "?")
        + urllib.parse.urlencode({"query": query})
    )
    headers = {"Accept": "application/sparql-results+json"}
    if profile.token_source != "none":
        headers["Authorization"] = "Bearer " + profile.token()
    ctx = ssl.create_default_context(cafile=profile.ca_bundle or certifi.where())
    if not profile.verify_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPSHandler(context=ctx)
        )
        with opener.open(
            urllib.request.Request(url, headers=headers),
            timeout=min(profile.timeout_seconds, TIMEOUT),
        ) as response:
            data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ValueError("SPARQL response exceeds 2 MiB")
        rows = json.loads(data.decode("utf-8"))["results"]["bindings"]
        if not isinstance(rows, list):
            raise ValueError("Invalid SPARQL response")
        groups = {term: [] for term in unique}
        for row in rows[:bound]:
            label, uri, graph = (
                row["label"]["value"],
                row["uri"]["value"],
                row["graph"]["value"],
            )
            if (
                label not in groups
                or not isinstance(uri, str)
                or not uri
                or not isinstance(graph, str)
            ):
                raise ValueError("Invalid SPARQL result")
            groups[label].append(row)
        results = []
        for term in terms:
            label = term.strip()
            candidates = {}
            for row in groups[label][:MAX_CANDIDATES]:
                uri, graph = row["uri"]["value"], row["graph"]["value"]
                definition = row.get("definition", {})
                evidence = {
                    "graph": graph,
                    "label": label,
                    "label_language": language,
                    "definition": definition.get("value"),
                    "definition_language": definition.get("xml:lang"),
                    "match_type": "exact",
                    "score": None,
                }
                candidates.setdefault(
                    uri,
                    {
                        "uri": uri,
                        "evidence": [],
                        "reason": "Exact SKOS preferred label; meaning requires review.",
                    },
                )["evidence"].append(evidence)
            for candidate in candidates.values():
                candidate["match_assessment"] = _match_assessment(
                    label, candidate["evidence"], match_method
                )
            results.append(
                {
                    "term": term,
                    "result": {
                        "candidates": list(candidates.values()),
                        "truncated": len(rows) > bound
                        or len(groups[label]) > MAX_CANDIDATES,
                    },
                }
            )
        return {"results": results}
    except (
        urllib.error.URLError,
        OSError,
        UnicodeError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError("SPARQL exact batch search failed") from exc
