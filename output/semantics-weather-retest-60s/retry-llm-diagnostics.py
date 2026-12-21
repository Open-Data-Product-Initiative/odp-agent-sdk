"""Retry failed model batches and record non-secret response diagnostics."""
import json
import sys
import time
from pathlib import Path
sys.path[:0] = [str(Path.cwd() / 'plugins/semantics'), str(Path.cwd())]
from open_data_products._guided_handoff import _default_env_file, _load_env_file
from open_data_products.generation import create_generation_client, resolve_generation_settings
from open_data_products_semantics.llm import assess_fields

root = Path('output/semantics-weather-retest-60s')
report = json.loads((root / 'report-llm.json').read_text())
fields = [f for f in report['fields'] if f.get('llm_assessment', {}).get('status') == 'failed']
_load_env_file(_default_env_file(None))
settings = resolve_generation_settings(config_path='generation.config.yaml')
client = create_generation_client(settings)
observations = []
context = 'Weather station observations: timestamps, air pressure, indoor and outdoor temperature and humidity, wind speed and direction, precipitation, UV, solar radiation and dew point. Identify concepts only when supported by the field name and candidate definition; units and abbreviations may be ambiguous.'

def generate(prompt, model):
    started = time.monotonic()
    try:
        text = client(prompt, model)
        entry = {'elapsed_seconds': round(time.monotonic()-started, 2), 'response_type': type(text).__name__, 'length': len(text) if isinstance(text, str) else None}
        if isinstance(text, str):
            try:
                parsed = json.loads(text)
                entry['json'] = True
                entry['assessment_count'] = len(parsed.get('assessments', [])) if isinstance(parsed, dict) else None
                entry['response'] = parsed
            except json.JSONDecodeError as error:
                entry['json'] = False
                entry['json_error'] = str(error)
                entry['response'] = text[:2000]
        observations.append(entry)
        print('LLM response:', json.dumps({k:v for k,v in entry.items() if k != 'response'}), flush=True)
        return text
    except Exception as error:
        observations.append({'elapsed_seconds': round(time.monotonic()-started, 2), 'exception_type': type(error).__name__})
        print('LLM error type:', type(error).__name__, flush=True)
        raise

result = assess_fields(fields, context, generate, settings.model)
(root / 'llm-retry-diagnostics.json').write_text(json.dumps({'observations': observations, 'assessments': result}, indent=2, ensure_ascii=False) + '\n')
print('Retry result:', json.dumps(result, ensure_ascii=False), flush=True)
