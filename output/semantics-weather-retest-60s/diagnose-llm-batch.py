"""Inspect a repeated model-batch failure while preserving original field IDs."""
import json
import sys
from pathlib import Path
sys.path[:0] = [str(Path.cwd() / 'plugins/semantics'), str(Path.cwd())]
from open_data_products._guided_handoff import _default_env_file, _load_env_file
from open_data_products.generation import create_generation_client, resolve_generation_settings
from open_data_products_semantics.llm import assess_fields

root = Path('output/semantics-weather-retest-60s')
p = json.loads((root / 'report-llm-retry.json').read_text())
wanted = {'ts', 'bar', 'hum in', 'wind speed', 'wind dir'}
fields = [f for f in p['fields'] if f['query'] in wanted]
_load_env_file(_default_env_file(None))
settings = resolve_generation_settings(config_path='generation.config.yaml')
client = create_generation_client(settings)
context = 'Weather station observations: timestamps, air pressure, indoor and outdoor temperature and humidity, wind speed and direction, precipitation, UV, solar radiation and dew point. Identify concepts only when supported by the field name and candidate definition; units and abbreviations may be ambiguous.'
observations = []
def generate(prompt, model):
    data = json.loads(prompt.split('\nDATA:\n', 1)[1])
    ids = [x['field_id'] for x in data['fields']]
    if ids[0] in ('F1', 'F2'):
        return json.dumps({'assessments': [{'field_id': ids[0], 'candidate_id': None, 'confidence': None, 'reason': 'Placeholder for diagnostic.'}]})
    try:
        response = client(prompt, model)
        entry = {'requested_ids': ids, 'response': response}
        try:
            payload = json.loads(response)
            entry['returned_ids'] = [x.get('field_id') for x in payload.get('assessments', [])]
        except (ValueError, TypeError):
            entry['returned_ids'] = None
        observations.append(entry)
        print(json.dumps({'requested_ids': ids, 'returned_ids': entry['returned_ids']}, ensure_ascii=False), flush=True)
        return response
    except Exception as e:
        observations.append({'requested_ids': ids, 'exception_type': type(e).__name__})
        print(json.dumps(observations[-1]), flush=True)
        raise
result = assess_fields(fields, context, generate, settings.model)
(root / 'llm-batch-diagnostics.json').write_text(json.dumps({'observations': observations, 'assessments': result}, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'statuses': {k:v['status'] for k,v in result.items()}}, ensure_ascii=False), flush=True)
