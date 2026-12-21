"""Reproduce vocabulary failures without logging tokens or payload values."""
import concurrent.futures
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path[:0] = [str(Path.cwd() / 'plugins/semantics'), str(Path.cwd())]
from open_data_products.integrations.config import load_integration_config
from open_data_products_semantics.core import search_concepts

profile = load_integration_config('output/semantics-weather-retest-2026-12-09/connections.yaml').select('semantics')
terms = ['temp in', 'wind speed 10 min avg', 'rain day mm', 'wheat']

def check(term):
    started = time.monotonic()
    record = {'term': term}
    try:
        response = search_concepts(term, profile.base_url, profile=profile)
        record.update(status='success', candidates=len(response['candidates']))
    except Exception as exc:
        chain = []
        while exc:
            entry = {'type': type(exc).__name__, 'message': str(exc)}
            if isinstance(exc, urllib.error.HTTPError):
                entry['http_status'] = exc.code
                entry['response_body'] = exc.read(2048).decode('utf-8', 'replace')
            if isinstance(exc, urllib.error.URLError):
                entry['reason_type'] = type(exc.reason).__name__
                entry['reason'] = str(exc.reason)
            chain.append(entry)
            exc = exc.__cause__
        record.update(status='error', exception_chain=chain)
    record['elapsed_seconds'] = round(time.monotonic() - started, 3)
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record

with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(check, terms))
Path('output/semantics-weather-retest-2026-12-09/diagnostics.json').write_text(json.dumps(results, indent=2, ensure_ascii=False) + '\n')
