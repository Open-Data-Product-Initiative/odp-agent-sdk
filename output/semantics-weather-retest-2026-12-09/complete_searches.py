"""Warm the plugin cache for the observed terms using bounded concurrency."""
import concurrent.futures
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(Path.cwd() / 'plugins/semantics'))
from open_data_products.integrations.config import load_integration_config
from open_data_products_semantics.cache import CredentialSnapshot, VocabularyCache
from open_data_products_semantics.core import search_concepts
from open_data_products_semantics.sparql import search_exact

root = Path('output/semantics-weather-retest-2026-12-09')
report = json.loads((root / 'report-first.json').read_text())
terms = list(dict.fromkeys(f['query'] for f in report['fields'] if f['query']))
profile = load_integration_config(root / 'connections.yaml').select('semantics')
sparql = replace(profile, base_url=profile.sparql_url,
    token_source=profile.sparql_token_source, token_env=profile.sparql_token_env,
    keychain_service=profile.sparql_keychain_service,
    keychain_account=profile.sparql_keychain_account, token_required=True)
cache = VocabularyCache(root / 'cache')

def run(term):
    exact_profile = CredentialSnapshot(sparql)
    exact_failed = False
    try:
        exact = cache.search(term, exact_profile, 'en', 'normalized-levenshtein', 'exact',
            lambda: search_exact(term, profile=exact_profile, language='en', match_method='normalized-levenshtein'))
    except (ValueError, OSError):
        exact_failed = True
        exact = {'candidates': []}
    if not exact['candidates']:
        broad_profile = CredentialSnapshot(profile)
        cache.search(term, broad_profile, 'en', 'normalized-levenshtein', 'broad',
            lambda: search_concepts(term, profile.base_url, profile=broad_profile, match_method='normalized-levenshtein'))
    if exact_failed:
        raise ValueError('Exact search failed')
    return term

pending = terms
for attempt in range(1, 2):
    failed = []
    print('Attempt {}: {} terms'.format(attempt, len(pending)), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {pool.submit(run, term): term for term in pending}
        for n, future in enumerate(concurrent.futures.as_completed(tasks), 1):
            try:
                future.result()
            except Exception as exc:
                failed.append(tasks[future])
                print('Search failed: {} ({})'.format(tasks[future], str(exc)), flush=True)
            if n % 10 == 0 or n == len(pending):
                print('Processed {}/{}; failed {}'.format(n, len(pending), len(failed)), flush=True)
    if not failed:
        break
    pending = failed
    time.sleep(1)
(root / 'failed-searches.json').write_text(json.dumps(failed, indent=2) + '\n')
print('Remaining failures: {}'.format(len(failed)), flush=True)
