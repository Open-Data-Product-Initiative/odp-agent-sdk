"""Summarize benchmark reports and independently supplied URI judgments."""
import argparse
import json
from pathlib import Path


def summarize(report, measurement, references, judgments):
    fields = report['fields']
    expected = references['fields']
    candidate_counts = [len(field.get('candidates', [])) for field in fields]
    evaluated = []
    for field in fields:
        path = field['path']
        if path not in expected:
            continue
        mapping = field.get('mapping', {})
        uri = mapping.get('conceptUri')
        state = mapping.get('status')
        judgment = judgments.get(path, {}).get(uri, 'not_reviewed') if uri else None
        evaluated.append({'path': path, 'search_status': field['search']['status'],
                          'mapping_status': state, 'concept_uri': uri,
                          'judgment': judgment})
    selected = [f for f in evaluated if f['concept_uri']]
    determinate = [f for f in selected if f['search_status'] == 'complete'
                   and f['judgment'] in ('correct', 'incorrect')]
    correct = sum(f['judgment'] == 'correct' for f in determinate)
    return {
        'instrumentation': measurement,
        'observed_fields': len(fields),
        'reference_fields': len(expected),
        'search_states': {state: sum(f['search']['status'] == state for f in fields)
                          for state in sorted({f['search']['status'] for f in fields})},
        'candidate_count': {'sum_per_field': sum(candidate_counts),
                            'max_per_field': max(candidate_counts, default=0),
                            'fields_at_least_one': sum(n > 0 for n in candidate_counts)},
        'proposed_mappings_all_fields': sum(bool(f.get('mapping', {}).get('conceptUri')) for f in fields),
        'reference_selected': len(selected),
        'reference_unselected': len(evaluated) - len(selected),
        'reference_selected_judged': len(determinate),
        'reference_selected_correct': correct,
        'reference_selected_incorrect': len(determinate) - correct,
        'reference_selected_unjudged': len(selected) - len(determinate),
        'selected_precision': round(correct / len(determinate), 4) if determinate else None,
        'judgments': evaluated,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('results', type=Path)
    parser.add_argument('--reference', type=Path, default=Path(__file__).with_name('reference.json'))
    parser.add_argument('--judgments', type=Path, default=Path(__file__).with_name('judgments.json'))
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text())['cases']
    judgments = json.loads(args.judgments.read_text())['cases'] if args.judgments.exists() else {}
    result = {}
    for case in reference:
        for mode in ('no-llm', 'llm'):
            directory = args.results / (case + '-' + mode)
            report, measurement = directory / 'report.json', directory / 'instrumentation.json'
            if report.exists() and measurement.exists():
                result[case + '-' + mode] = summarize(json.loads(report.read_text()), json.loads(measurement.read_text()), reference[case], judgments.get(case, {}))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
