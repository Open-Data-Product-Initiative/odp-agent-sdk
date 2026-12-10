"""Check benchmark denominators and exclusion of uncertain mappings."""
from summarize import summarize


def test_precision_excludes_unresolved_and_uncertain():
    def field(path, uri=None, state='proposed', candidates=()):
        return {'path': path, 'search': {'status': 'complete'},
                'mapping': {'status': state, **({'conceptUri': uri} if uri else {})},
                'candidates': list(candidates)}
    report = {'fields': [field('/a', 'urn:a', candidates=[{}, {}]),
                         field('/b', 'urn:b'), field('/c', state='unresolved'),
                         field('/d', 'urn:d'), field('/unreferenced', 'urn:e')]}
    reference = {'fields': {'/a': 'a', '/b': 'b', '/c': 'c', '/d': 'd'}}
    judgments = {'/a': {'urn:a': 'correct'}, '/b': {'urn:b': 'incorrect'},
                 '/d': {'urn:d': 'uncertain'}}
    result = summarize(report, {}, reference, judgments)
    assert result['selected_precision'] == 0.5
    assert result['reference_selected_judged'] == 2
    assert result['reference_selected_unjudged'] == 1
    assert result['reference_unselected'] == 1
    assert result['candidate_count']['sum_per_field'] == 2


def test_precision_null_without_reviewed_selected_mapping():
    report = {'fields': [{'path': '/a', 'search': {'status': 'failed'},
                          'mapping': {'status': 'notEvaluated'}, 'candidates': []}]}
    result = summarize(report, {}, {'fields': {'/a': 'a'}}, {})
    assert result['selected_precision'] is None
    assert result['search_states'] == {'failed': 1}


def test_partial_search_does_not_count_as_verified():
    report = {'fields': [{'path': '/a', 'search': {'status': 'partial'},
                          'mapping': {'status': 'proposed', 'conceptUri': 'urn:a'},
                          'candidates': [{}]}]}
    result = summarize(report, {}, {'fields': {'/a': 'a'}}, {'/a': {'urn:a': 'correct'}})
    assert result['selected_precision'] is None
    assert result['reference_selected_unjudged'] == 1
