"""Compile the completed individual searches into a Semantics analysis report."""
import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(Path.cwd() / 'plugins/semantics'))
from open_data_products.integrations.config import load_integration_config
from open_data_products_semantics.cache import CredentialSnapshot, OfflineCacheMiss, VocabularyCache
from open_data_products_semantics.core import analyze_two_stage, export_semantics, load_json

root = Path('output/semantics-weather-retest-2026-12-09')
failed = set(json.loads((root / 'failed-searches.json').read_text()))
profile = load_integration_config(root / 'connections.yaml').select('semantics')
sparql = replace(profile, base_url=profile.sparql_url, token_source=profile.sparql_token_source,
    token_env=profile.sparql_token_env, keychain_service=profile.sparql_keychain_service,
    keychain_account=profile.sparql_keychain_account, token_required=True)
cache = VocabularyCache(root / 'cache', mode='offline')
def cached(term, connection, kind):
    try:
        return cache.search(term, CredentialSnapshot(connection), 'en', 'normalized-levenshtein', kind, lambda: None)
    except OfflineCacheMiss:
        if term in failed:
            raise ValueError('Vocabulary service search failed') from None
        raise

def exact(term):
    return cached(term, sparql, 'exact')
def broad(term, endpoint):
    return cached(term, profile, 'broad')

report = analyze_two_stage(load_json('/Users/jarkkomoilanen/Downloads/weather_station.json'), profile.base_url, exact, broad)
report['exact_service'] = sparql.base_url
report['exact_language'] = 'en'
_, draft = export_semantics(report, inline=True, format='application/json')
report['odps_semantics'] = draft['product']['semantics']
report['test_execution'] = {'searches': 'bounded concurrent cache warm-up; compiled from cache', 'failed_search_terms': sorted(failed)}
(root / 'report-full.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'summary': report['summary'], 'partial': report['partial'], 'limitations': report['limitations'], 'failed_terms': len(failed)}))
