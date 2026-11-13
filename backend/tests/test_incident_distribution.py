"""All-candidate graph and filters over real HTTP/SQLite, without AI or original-log reads."""
import pytest

from test_incidents_api import BASE, analysis, candidate, prepared
from test_executions_api import event, valid
from test_profiles_api import error, running


def total(response):
    graph = response['histogram']
    return sum(row['count'] for row in graph['bins']) + graph['untimed_count']


def test_distribution_uses_all_candidates_and_is_independent_of_page_and_alarm_events(prepared):
    client, runtime, _ = prepared
    def seed(unit):
        for n in range(120):
            candidate(unit, f'error-{n:03}', ts='2026-10-06T19:00:00')
        for kind in ('alarm', 'structure', 'duration', 'parameter'):
            candidate(unit, kind, kind=kind, ts='2026-10-06T20:00:00')
        for _ in range(12):
            event(unit, kind='alarm_act', ts='2026-10-06T21:00:00')
    runtime.database.write(seed)
    page = valid(client.get(BASE), 'IncidentSummaryPage')
    assert len(page['items']) == 100 and page['total_count'] == total(page) == 125
    following = valid(client.get(BASE, params={'cursor': page['page']['next_cursor']}), 'IncidentSummaryPage')
    assert len(following['items']) == 25
    assert following['histogram'] == page['histogram']
    assert following['classification_counts'] == page['classification_counts']
    for kind, count in [('error', 121), ('alarm', 1), ('structure', 1), ('duration', 1), ('parameter', 1)]:
        result = valid(client.get(BASE, params={'candidate_type': kind}), 'IncidentSummaryPage')
        assert result['total_count'] == total(result) == count
        assert result['classification_counts']['all'] == count
        assert all(row['candidate_type'] == kind for row in result['items'])


def test_clicked_range_filters_before_pagination_but_preserves_graph(prepared):
    client, runtime, _ = prepared
    def seed(unit):
        for n in range(110):
            candidate(unit, f'early-{n}', ts='2026-10-06T18:01:00')
        candidate(unit, 'later', ts='2026-10-06T22:00:00.000001')
        candidate(unit, 'at-end', ts='2026-10-06T22:01:00')
    runtime.database.write(seed)
    all_rows = client.get(BASE).json()
    params = {'start': '2026-10-06T22:00:00', 'end': '2026-10-06T22:01:00'}
    selected = valid(client.get(BASE, params=params), 'IncidentSummaryPage')
    assert [r['incident_id'] for r in selected['items']] == ['later']
    assert selected['total_count'] == 1
    assert selected['histogram'] == all_rows['histogram']
    assert selected['page']['next_cursor'] is None
    # A cursor bound to the unfiltered list cannot be reused for a clicked bar.
    error(client.get(BASE, params={**params, 'cursor': all_rows['page']['next_cursor']}), 400, 'INVALID_CURSOR')


def test_classification_and_message_search_are_global_filters(prepared):
    client, runtime, _ = prepared
    def seed(unit):
        analysis(unit, 'classified', classification='core_error')
        for n in range(105):
            eid = candidate(unit, f'needle-{n}', kind='alarm', ts='2026-10-06T20:00:00')
            unit.execute('UPDATE parsed_event SET message=? WHERE job_id=? AND event_id=?', ('Needle 독립 알람', 'j1', eid))
    runtime.database.write(seed)
    unclassified = valid(client.get(BASE, params={'classification': 'unclassified'}), 'IncidentSummaryPage')
    assert unclassified['total_count'] == total(unclassified) == 105
    assert unclassified['classification_counts'] == dict(all=106, unclassified=105, core_error=1, anomaly=0, related_alarm=0, reference_alarm=0)
    classified = client.get(BASE, params={'classification': 'core_error'}).json()
    assert classified['total_count'] == total(classified) == 1
    found = valid(client.get(BASE, params={'search': 'NEEDLE 독립', 'candidate_type': 'alarm', 'limit': 1}), 'IncidentSummaryPage')
    assert len(found['items']) == 1 and found['total_count'] == total(found) == 105
    assert found['classification_counts']['all'] == 105
    missing = client.get(BASE, params={'search': 'absent'}).json()
    assert missing['total_count'] == total(missing) == 0


def test_search_preserves_visible_korean_labels_without_matching_hidden_type_prefixes(prepared):
    client, runtime, _ = prepared
    def seed(unit):
        for kind in ('alarm', 'error', 'structure', 'duration', 'parameter'):
            candidate(unit, kind, kind=kind)
        aborted = candidate(unit, 'aborted', kind='error')
        unit.execute('UPDATE parsed_event SET message=? WHERE job_id=?', ('센서값 확인', 'j1'))
        unit.execute('UPDATE parsed_event SET message=? WHERE job_id=? AND event_id=?', ('End Function', 'j1', aborted))
    runtime.database.write(seed)
    for label, expected in [('알람 관련 후보', {'alarm'}), ('오류 관련 후보', {'error', 'i1'}),
                            ('구조 이상 후보', {'structure'}), ('시간 이상 후보', {'duration'}),
                            ('값 이상 후보', {'parameter'}), ('중단 관련 후보', {'aborted'})]:
        data = valid(client.get(BASE, params={'search': label}), 'IncidentSummaryPage')
        assert {r['incident_id'] for r in data['items']} == expected
        assert data['total_count'] == total(data) == len(expected)
    for prefix in ('alarm', 'error', 'structure', 'duration', 'parameter'):
        data = client.get(BASE, params={'search': prefix}).json()
        assert data['total_count'] == total(data) == 0


def test_untimed_evidence_and_midnight_are_counted_without_inventing_positions(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda unit: (
        candidate(unit, 'unknown', ts=None),
        candidate(unit, 'last-minute', ts='2026-10-06T23:59:59.999999'),
        candidate(unit, 'next-day', ts='2026-10-07T00:00:00'),
    ))
    data = valid(client.get(BASE), 'IncidentSummaryPage')
    assert data['total_count'] == total(data) == 4
    assert data['histogram']['untimed_count'] == 1
    assert data['histogram']['bins'][-2:] == [
        {'start': '2026-10-06T23:59:00', 'end': '2026-10-07T00:00:00', 'count': 1},
        {'start': '2026-10-07T00:00:00', 'end': '2026-10-07T00:01:00', 'count': 1},
    ]


@pytest.mark.parametrize('params', [
    {'start': '2026-10-06T18:00:00'}, {'end': '2026-10-06T18:00:00'},
    {'start': '2026-10-06T19:00:00', 'end': '2026-10-06T18:00:00'},
    {'start': '2026-10-06T18:00:00', 'end': '2026-10-06T18:00:00'},
    {'start': '2026-02-30T18:00:00', 'end': '2026-10-06T18:00:00'},
    {'search': 'x' * 201}, {'classification': 'null'},
])
def test_invalid_distribution_filters_are_rejected(prepared, params):
    client, _, _ = prepared
    error(client.get(BASE, params=params), 422, 'VALIDATION_ERROR')
