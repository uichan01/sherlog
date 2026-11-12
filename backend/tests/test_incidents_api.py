"""Stored synthetic candidates/AI are fixtures; no -77/-84/provider success implied."""
import json
import time

import pytest

from api.incident_service import IncidentService
from storage import StorageError, encode_json
from storage.database import UnitOfWork
from test_profiles_api import running, error
from test_executions_api import seed, run, event, valid

BASE = '/api/jobs/j1/incidents'


def candidate(unit, key='i1', *, job='j1', execution='p1', kind='error', ts='2026-10-06T18:00:00.5', feedback=None, evidence=True):
    unit.execute('INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json,feedback_json) VALUES (?,?,?,?,?,?)',
                 (job, key, execution, kind, encode_json({'rule_version': 'synthetic-v1', 'count': 2}), encode_json(feedback or [])))
    if evidence:
        eid = event(unit, job=job, owner=execution, kind='error', ts=ts)
        unit.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', (job, key, eid, 'trigger'))
        return eid


def analysis(unit, key, *, incident='i1', job='j1', purpose='selection', status='completed', classification='core_error',
             validation=None, requested='2026-10-28T00:00:00Z'):
    unit.execute('''INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,response_json,validation_json,requested_at,finished_at)
        VALUES (?,?,?,?,?,'{}',?,?,?,?)''', (job, key, incident, purpose, status,
        encode_json({'classification': classification}), encode_json({'schema': 'passed', 'citations': 'passed', 'numbers': 'passed', 'claims': 'passed', 'evidence_version': 'evidence-v1'} if validation is None else validation),
        requested, None if status in ('queued', 'running') else '2026-10-28T00:01:00Z'))


@pytest.fixture
def prepared(running):
    client, runtime, day = running
    seed(runtime, day)
    runtime.database.write(lambda u: run(u))
    runtime.database.write(candidate)
    return client, runtime, day


def test_before_ai_light_list_and_evidence_navigation_without_source_read(prepared):
    client, runtime, day = prepared
    (day / 'sequence.log').unlink()
    page = valid(client.get(BASE), 'IncidentSummaryPage')
    item = page['items'][0]
    assert item['classification'] is item['classification_analysis_id'] is None
    assert item['title'] == 'error: synthetic'
    assert item['start_ts'] == item['end_ts'] == '2026-10-06T18:00:00.5'
    assert not {'metrics', 'feedback', 'response', 'evidence'} & item.keys()
    result = valid(client.get(BASE + '/i1'), 'IncidentDetail')
    assert result['incident']['metrics'] == {'rule_version': 'synthetic-v1', 'count': 2}
    assert result['latest_analysis_id'] is None
    record = result['evidence'][0]['record']
    original = client.get('/api/jobs/j1/event', params={'event_id': record['event']['event_id']})
    assert original.status_code == 200 and original.json()['record'] == record
    assert record['event']['source_file'] == '20261006/sequence.log' and record['event']['line_no'] == 3


@pytest.mark.parametrize('purpose,status,validation,classification', [
    ('explanation', 'completed', None, 'anomaly'),
    ('selection', 'failed', None, 'anomaly'),
    ('selection', 'cancelled', None, 'anomaly'),
    ('selection', 'running', None, 'anomaly'),
    ('selection', 'completed', {}, 'anomaly'),
    ('selection', 'completed', {'schema': 'passed', 'citations': 'failed'}, 'anomaly'),
    ('selection', 'completed', {'schema': True, 'citations': True}, 'anomaly'),
    ('selection', 'completed', None, 'unknown'),
    ('selection', 'completed', None, None),
])
def test_unqualified_latest_does_not_hide_prior_valid_selection(prepared, purpose, status, validation, classification):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: analysis(u, 'old'))
    runtime.database.write(lambda u: analysis(u, 'new', purpose=purpose, status=status, validation=validation,
                                            classification=classification, requested='2026-10-28T00:00:00.1Z'))
    detail = valid(client.get(BASE + '/i1'), 'IncidentDetail')
    assert detail['latest_analysis_id'] == 'new'
    assert detail['incident']['classification'] == 'core_error'
    assert detail['incident']['classification_analysis_id'] == 'old'
    filtered = valid(client.get(BASE, params={'classification': 'core_error'}), 'IncidentSummaryPage')
    assert len(filtered['items']) == 1
    assert client.get(BASE, params={'classification': 'anomaly'}).json()['items'] == []


def test_explanation_only_remains_unclassified_and_valid_combined_wins_tie(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: analysis(u, 'explain', purpose='explanation'))
    assert client.get(BASE).json()['items'][0]['classification'] is None
    runtime.database.write(lambda u: analysis(u, 'a', requested='2026-10-28T00:00:00.100Z'))
    runtime.database.write(lambda u: analysis(u, 'z', purpose='selection_and_explanation', classification='anomaly', requested='2026-10-28T00:00:00.1Z'))
    item = client.get(BASE).json()['items'][0]
    assert (item['classification'], item['classification_analysis_id']) == ('anomaly', 'z')


def test_feedback_is_read_only_and_does_not_replace_ai(prepared):
    client, runtime, _ = prepared
    feedback = [dict(action='classification_override', note='synthetic judgement', analysis_id='a', before='core_error', after='reference_alarm', created_at='2026-10-28T00:02:00Z')]
    runtime.database.write(lambda u: analysis(u, 'a'))
    runtime.database.write(lambda u: u.execute('UPDATE incident SET feedback_json=? WHERE job_id=?', (encode_json(feedback), 'j1')))
    for _ in range(2):
        detail = valid(client.get(BASE + '/i1'), 'IncidentDetail')
        assert detail['incident']['classification'] == 'core_error'
        assert detail['incident']['feedback'] == feedback
    with runtime.database.reader() as u:
        assert json.loads(u.scalar('SELECT feedback_json FROM incident WHERE job_id=?', ('j1',))) == feedback


def test_job_scoping_and_execution_filter(prepared):
    client, runtime, day = prepared
    seed(runtime, day, job='other')
    runtime.database.write(lambda u: run(u, 'private', job='other'))
    runtime.database.write(lambda u: candidate(u, 'private', job='other', execution='private'))
    runtime.database.write(lambda u: analysis(u, 'a', job='other', incident='private'))
    for path, params in [(BASE + '/private', {}), ('/api/jobs/missing/incidents', {}), (BASE, {'execution_id': 'private'})]:
        error(client.get(path, params=params), 404, 'RESOURCE_NOT_FOUND')
    assert len(client.get(BASE, params={'execution_id': 'p1', 'candidate_type': 'error'}).json()['items']) == 1
    assert client.get(BASE, params={'candidate_type': 'alarm'}).json()['items'] == []
    assert client.get(BASE).json()['items'][0]['classification'] is None
    with pytest.raises(StorageError):
        runtime.database.write(lambda u: u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', ('j1', 'i1', 'private-event:1', 'related')))


def test_process_filter_includes_child_execution_incidents_only(prepared):
    client, runtime, _ = prepared
    def save(u):
        run(u, 'step1', parent='p1', execution_type='step')
        run(u, 'function1', parent='step1', execution_type='function')
        run(u, 'p2', group='w2')
        candidate(u, 'child', execution='function1')
        candidate(u, 'other', execution='p2')
    runtime.database.write(save)
    items = valid(client.get(BASE, params={'execution_id': 'p1'}), 'IncidentSummaryPage')['items']
    assert {item['incident_id'] for item in items} == {'i1', 'child'}
    child = valid(client.get(BASE, params={'execution_id': 'function1'}), 'IncidentSummaryPage')['items']
    assert [item['incident_id'] for item in child] == ['child']
    processes = valid(client.get('/api/jobs/j1/executions', params={'execution_type': 'process'}), 'ExecutionPage')['items']
    assert {item['execution_id']: item['metrics']['candidate_count'] for item in processes} == {'p1': 2, 'p2': 1}


def test_process_filter_does_not_rescan_the_job_per_descendant(prepared, monkeypatch):
    """-563: the mentor PC got 503 from the per-process list. The descendant walk must look executions up by
    parent, not rescan all 12,000 unrelated executions of the job for each descendant."""
    client, runtime, _ = prepared
    def save(u):
        run(u, 'step1', parent='p1', execution_type='step')
        run(u, 'function1', parent='step1', execution_type='function')
        run(u, 'p2', group='w2')
        u.executemany('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,pairing_status,metrics_json)
            VALUES ('j1',?,'p2','function',?,'paired','{}')''', [(f'unrelated-{i}', i + 10) for i in range(12000)])
        candidate(u, 'child', execution='function1')
    runtime.database.write(save)
    original = UnitOfWork._run
    def bounded_work(self, sql, *args, **kwargs):
        if 'WITH RECURSIVE related' not in sql:
            return original(self, sql, *args, **kwargs)
        steps = 0  # Deterministic SQLite VM work bound, not a wall-clock assertion.
        def progress():
            nonlocal steps
            steps += 1000
            return int(steps > 50000)
        self._connection.set_progress_handler(progress, 1000)
        try:
            return original(self, sql, *args, **kwargs)
        finally:
            self._connection.set_progress_handler(lambda: int(time.monotonic() >= self._deadline), 1000)
    monkeypatch.setattr(UnitOfWork, '_run', bounded_work)
    items = valid(client.get(BASE, params={'execution_id': 'p1'}), 'IncidentSummaryPage')['items']
    assert {item['incident_id'] for item in items} == {'i1', 'child'}


def test_paging_previous_ties_undated_and_changed_classification(prepared):
    client, runtime, _ = prepared
    def save(u):
        for i in range(2, 8):
            candidate(u, f'i{i}', ts=None if i == 7 else '2026-10-06T18:00:00.500000')
    runtime.database.write(save)
    first = valid(client.get(BASE, params={'limit': 2}), 'IncidentSummaryPage')
    second = valid(client.get(BASE, params={'limit': 2, 'cursor': first['page']['next_cursor']}), 'IncidentSummaryPage')
    previous = client.get(BASE, params={'limit': 2, 'cursor': second['page']['previous_cursor']}).json()
    assert first['items'] == previous['items']
    ids, current = [], first
    while True:
        ids += [i['incident_id'] for i in current['items']]
        if not current['page']['next_cursor']: break
        current = client.get(BASE, params={'limit': 2, 'cursor': current['page']['next_cursor']}).json()
    assert ids == [f'i{i}' for i in range(1, 8)]
    token = first['page']['next_cursor']
    error(client.get(BASE, params={'limit': 3, 'cursor': token}), 400, 'INVALID_CURSOR')
    error(client.get(BASE, params={'limit': 2, 'cursor': token + 'x'}), 400, 'INVALID_CURSOR')
    runtime.database.write(lambda u: analysis(u, 'a', classification='anomaly'))
    error(client.get(BASE, params={'limit': 2, 'cursor': token}), 409, 'CURSOR_STALE')


def test_cursor_expiry_and_runtime_restart(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: candidate(u, 'i2'))
    token = client.get(BASE, params={'limit': 1}).json()['page']['next_cursor']
    runtime.incidents.budget.ttl = 0
    error(client.get(BASE, params={'limit': 1, 'cursor': token}), 409, 'CURSOR_STALE')
    runtime.incidents = IncidentService(runtime.database)
    error(client.get(BASE, params={'limit': 1, 'cursor': token}), 400, 'INVALID_CURSOR')


def test_empty_and_incomplete_observation_are_explicit(running):
    client, runtime, day = running
    seed(runtime, day, status='parsing')
    page = valid(client.get(BASE), 'IncidentSummaryPage')
    assert page['items'] == [] and page['page']['provisional']
    assert page['page']['next_cursor'] is None
    runtime.database.write(lambda u: u.execute("UPDATE log_file SET read_offset=0,parse_stats_json='{}' WHERE job_id='j1'"))
    page = client.get(BASE).json()
    assert next(c for c in page['coverage'] if c['source_root'] == 'Module1')['state'] == 'unavailable'


@pytest.mark.parametrize('suffix', ['', '/i1'])
def test_missing_evidence_is_never_success(prepared, suffix):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: u.execute('DELETE FROM incident_evidence WHERE job_id=?', ('j1',)))
    error(client.get(BASE + suffix), 500, 'INCIDENT_EVIDENCE_INVALID')


def test_bounds_and_constant_query_count_without_metrics_payload(prepared, monkeypatch):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: [candidate(u, f'i{i}') for i in range(2, 60)])
    runtime.database.write(lambda u: u.execute('UPDATE incident SET metrics_json=?', (encode_json({'large': 'x' * 100000}),)))
    queries = []
    original = UnitOfWork.fetchall
    def track(self, sql, *a, **kw):
        queries.append(sql)
        return original(self, sql, *a, **kw)
    monkeypatch.setattr(UnitOfWork, 'fetchall', track)
    result = client.get(BASE, params={'limit': 100})
    assert result.status_code == 200 and len(result.json()['items']) == 59
    assert len(queries) <= 4 and len(result.content) < 40000
    runtime.incidents.max_candidates = 3
    error(client.get(BASE), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.incidents.max_candidates = 5000
    runtime.incidents.budget.max_response_bytes = 100
    error(client.get(BASE + '/i1'), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.incidents.budget.query_seconds = 0
    error(client.get(BASE), 503, 'QUERY_BUDGET_EXCEEDED')


@pytest.mark.parametrize('query', ['?limit=1.0', '?limit=501', '?limit=0', '?limit=1&limit=2', '?foo=x', '?classification=null', '?execution_id='])
def test_strict_query_validation(prepared, query):
    error(prepared[0].get(BASE + query), 422, 'VALIDATION_ERROR')


def test_security_and_get_body(prepared):
    client, _, _ = prepared
    error(client.get(BASE, headers={'X-Sherlog-Session': 'wrong'}), 401, 'SESSION_REQUIRED')
    error(client.request('GET', BASE, content=b'{}'), 422, 'VALIDATION_ERROR')
    error(client.get(BASE + '/i1?limit=1'), 422, 'VALIDATION_ERROR')


def test_detail_is_scoped_even_when_other_candidate_is_invalid(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: candidate(u, 'broken', evidence=False))
    assert client.get(BASE + '/i1').status_code == 200
    error(client.get(BASE + '/broken'), 500, 'INCIDENT_EVIDENCE_INVALID')


def test_evidence_roles_range_and_untimed_events(prepared):
    client, runtime, _ = prepared
    def save(u):
        earlier = event(u, ts='2026-10-06T17:00:00', owner='p1')
        later = event(u, ts='2026-10-06T19:00:00.000001', owner='p1')
        untimed = event(u, ts=None, owner='p1')
        for eid, role in [(earlier, 'preceding'), (later, 'related'), (untimed, 'boundary')]:
            u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)', ('j1', 'i1', eid, role))
        u.execute("UPDATE parsed_event SET message='trigger title' WHERE job_id='j1' AND event_id LIKE '%:3'")
    runtime.database.write(save)
    result = valid(client.get(BASE + '/i1'), 'IncidentDetail')
    assert result['incident']['title'] == 'error: trigger title'
    assert result['incident']['start_ts'] == '2026-10-06T17:00:00'
    assert result['incident']['end_ts'] == '2026-10-06T19:00:00.000001'
    assert {x['role'] for x in result['evidence']} == {'trigger', 'preceding', 'related', 'boundary'}
    runtime.incidents.max_evidence = 2
    error(client.get(BASE + '/i1'), 503, 'QUERY_BUDGET_EXCEEDED')


def test_candidate_insertion_invalidates_cursor_and_active_page_has_no_cursor(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: candidate(u, 'i2'))
    token = client.get(BASE, params={'limit': 1}).json()['page']['next_cursor']
    runtime.database.write(lambda u: candidate(u, 'i3', ts='2026-10-06T16:00:00'))
    error(client.get(BASE, params={'limit': 1, 'cursor': token}), 409, 'CURSOR_STALE')
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET status='analyzing',finished_at=NULL WHERE job_id='j1'"))
    page = client.get(BASE, params={'limit': 1}).json()['page']
    assert page == dict(provisional=True, next_cursor=None, previous_cursor=None)


def test_invalid_feedback_is_a_safe_error_and_list_does_not_load_it(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: u.execute("UPDATE incident SET feedback_json='[{\"unexpected\":true}]' WHERE job_id='j1'"))
    assert client.get(BASE).status_code == 200
    error(client.get(BASE + '/i1'), 500, 'INCIDENT_EVIDENCE_INVALID')


def test_ai_write_during_read_keeps_one_snapshot_then_invalidates_cursor(prepared, monkeypatch):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: candidate(u, 'i2'))
    original = runtime.incidents._summaries
    changed = False
    def concurrent(unit, job_id, incident_id=None):
        nonlocal changed
        result = original(unit, job_id, incident_id)
        if not changed:
            changed = True
            runtime.database.write(lambda u: analysis(u, 'new', classification='anomaly'))
        return result
    monkeypatch.setattr(runtime.incidents, '_summaries', concurrent)
    first = valid(client.get(BASE, params={'limit': 1}), 'IncidentSummaryPage')
    assert first['items'][0]['classification'] is None
    error(client.get(BASE, params={'limit': 1, 'cursor': first['page']['next_cursor']}), 409, 'CURSOR_STALE')
    assert client.get(BASE).json()['items'][0]['classification'] == 'anomaly'
