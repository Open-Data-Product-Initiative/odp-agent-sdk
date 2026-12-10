"""Exact SKOS prefLabel lookup using an explicitly configured SPARQL endpoint."""

import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

import certifi

from ._retry import retry_once

from .core import (
    MAX_CANDIDATES,
    MAX_RESPONSE,
    _NoRedirect,
    _match_assessment,
    _professional_scorer,
)


def _validate(term, language):
    if (
        not isinstance(term, str)
        or not term.strip()
        or len(term) > 200
        or any(ord(c) < 32 for c in term)
    ):
        raise ValueError("Invalid exact search term")
    if not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", language):
        raise ValueError("Invalid language tag")


def _result(term, rows, language, match_method):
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


def _query(query, profile):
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
            timeout=profile.timeout_seconds,
        ) as response:
            data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ValueError("SPARQL response exceeds 2 MiB")
        rows = json.loads(data.decode("utf-8"))["results"]["bindings"]
        if not isinstance(rows, list):
            raise ValueError("Invalid SPARQL response")
        return rows
    except (
        urllib.error.URLError,
        OSError,
        UnicodeError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
    ) as exc:
        raise ValueError("SPARQL exact search failed") from exc


def _search_exact_once(
    term, profile, language="en", match_method="normalized-levenshtein"
):
    """Query a named read-only connection for exact preferred labels."""
    _validate(term, language)
    literal = json.dumps(term.strip(), ensure_ascii=False) + "@" + language.lower()
    query = """PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?graph ?uri ?definition WHERE {
 GRAPH ?graph { ?uri skos:prefLabel %s .
 OPTIONAL { ?uri skos:definition ?definition . FILTER(LANG(?definition) = %s) } }
} LIMIT %d""" % (literal, json.dumps(language.lower()), MAX_CANDIDATES + 1)
    try:
        return _result(term, _query(query, profile), language, match_method)
    except (KeyError, TypeError) as exc:
        raise ValueError("SPARQL exact search failed") from exc


def _search_exact_batch_once(
    terms, profile, language="en", match_method="normalized-levenshtein"
):
    """Fetch exact labels together, retaining each term's independent row limit."""
    terms = list(dict.fromkeys(terms))
    if not terms:
        return {}
    for term in terms:
        _validate(term, language)
    parts = []
    for term in terms:
        literal = json.dumps(term.strip(), ensure_ascii=False) + "@" + language.lower()
        marker = json.dumps(term, ensure_ascii=False)
        parts.append(
            """{ { SELECT DISTINCT ?graph ?uri ?definition WHERE {
 GRAPH ?graph { ?uri skos:prefLabel %s .
 OPTIONAL { ?uri skos:definition ?definition . FILTER(LANG(?definition) = %s) } }
} LIMIT %d } BIND(%s AS ?term) }"""
            % (literal, json.dumps(language.lower()), MAX_CANDIDATES + 1, marker)
        )
    query = (
        "PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\nSELECT ?term ?graph ?uri ?definition WHERE { "
        + " UNION ".join(parts)
        + " }"
    )
    grouped = {term: [] for term in terms}
    try:
        for row in _query(query, profile):
            term = row["term"]["value"]
            if term not in grouped:
                raise ValueError("Unexpected term in SPARQL result")
            grouped[term].append(row)
        return {
            term: _result(term, rows, language, match_method)
            for term, rows in grouped.items()
        }
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid batched SPARQL response") from exc


def search_exact(term, profile, language="en", match_method="normalized-levenshtein"):
    """Query an exact label with one retry for service errors."""
    if match_method in ("jaro-winkler", "jaccard"):
        _professional_scorer(match_method)
    return retry_once(
        lambda: _search_exact_once(term, profile, language, match_method),
        getattr(profile, "retry_delay_seconds", 1),
        lambda exc: str(exc).startswith(("SPARQL", "Invalid SPARQL")),
    )


def search_exact_batch(
    terms, profile, language="en", match_method="normalized-levenshtein"
):
    """Query exact labels together with one retry for service errors."""
    if match_method in ("jaro-winkler", "jaccard"):
        _professional_scorer(match_method)
    return retry_once(
        lambda: _search_exact_batch_once(terms, profile, language, match_method),
        getattr(profile, "retry_delay_seconds", 1),
        lambda exc: str(exc).startswith(
            ("SPARQL", "Invalid SPARQL", "Invalid batched SPARQL", "Unexpected term")
        ),
    )
