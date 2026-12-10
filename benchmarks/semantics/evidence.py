"""Fetch vocabulary context for proposed concepts outside measured runs."""
import argparse
from datetime import datetime, timezone
import json
import ssl
from pathlib import Path
from urllib import parse, request

import certifi

parser = argparse.ArgumentParser()
parser.add_argument('results', type=Path)
parser.add_argument('--endpoint', required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
uris = set()
for path in args.results.glob('**/report.json'):
    report = json.loads(path.read_text())
    for field in report['fields']:
        uri = field.get('mapping', {}).get('conceptUri')
        if uri:
            parsed = parse.urlsplit(uri)
            if parsed.scheme in ('http', 'https') and parsed.netloc and not any(c in uri for c in '<> "{}|\\^`'):
                uris.add(uri)
values = ' '.join('<' + uri + '>' for uri in sorted(uris))
query = '''PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?s ?p ?value ?label ?definition WHERE {
 VALUES ?s { %s }
 GRAPH ?g {
  ?s ?p ?value . FILTER(?p IN (skos:prefLabel, skos:definition, skos:scopeNote, skos:broader))
  FILTER(!isLiteral(?value) || LANG(?value) = "en")
  OPTIONAL { ?value skos:prefLabel ?label . FILTER(LANG(?label) = "en") }
  OPTIONAL { ?value <http://www.w3.org/1999/02/22-rdf-syntax-ns#value> ?definition . FILTER(LANG(?definition) = "en") }
 }
}''' % values
req = request.Request(args.endpoint + '?' + parse.urlencode({'query': query}), headers={'Accept': 'application/sparql-results+json'})
with request.urlopen(req, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as response:
    bindings = json.load(response)['results']['bindings']
args.output.write_text(json.dumps({'endpoint': args.endpoint, 'retrieved_at': datetime.now(timezone.utc).isoformat(), 'concept_count': len(uris), 'bindings': bindings}, indent=2) + '\n')
print('Fetched context for', len(uris), 'proposed concepts; this review query is outside run metrics.')
