"""Stored synthetic results: paging, references, atomic delete and retention."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

import pytest

from api.errors import ApiError
from storage import StorageError, encode_json
from test_executions_api import seed, run, event, valid
from test_profiles_api import running, error, MODULE


@pytest.fixture
def stored(running):
    client, runtime, day = running
    # Deterministic explicit pruning tests; automatic maintenance has its own test.
    client.portal.call(runtime.history.close)
    seed(runtime, day)
    runtime.database.write(lambda u: run(u))
    return client, runtime, day


def graph(runtime, job='j1', *, ai_status='completed'):
    def save(u):
        a, b = run(u, 'child', job=job, parent='p1', execution_type='function', ordinal=2)
        u.execute("INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json) VALUES (?,'i','child','error','{}')", (job,))
        u.execute("INSERT INTO incident_evidence VALUES (?,'i',?,'trigger')", (job, a))
        u.execute("INSERT INTO event_link(job_id,from_event_id,to_event_id,link_type,certainty,reason) VALUES (?, ?, ?, 'context','confirmed','synthetic')", (job, a, b))
        u.execute("INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,response_json,requested_at,finished_at) VALUES (?,'a','i','selection',?,'{}',?,'2026-10-29T00:00:00Z',?)",
                  (job, ai_status, '{}' if ai_status == 'completed' else None,
                   None if ai_status in ('queued', 'running') else '2026-10-29T00:00:01Z'))
    runtime.database.write(save)


def baseline(runtime, job='j1', *, included=1, json_only=False):
    def save(u):
        metrics = encode_json({'items': [{'sample_refs': [{'job_id': job, 'event_id': 'synthetic:1'}]}]}) if json_only else '{}'
        u.execute("INSERT INTO normal_baseline VALUES ('b','synthetic-v1','mod-1','R1','PROC',1,?)", (metrics,))
        if not json_only:
            u.execute("INSERT INTO baseline_execution VALUES ('b',?,'p1',?,'synthetic')", (job, included))
    runtime.database.write(save)


def ids(response):
    return [r['job_id'] for r in valid(response, 'JobListPage')['items']]


def test_metadata_filters_modes_order_and_bidirectional_cursor(stored):
    client, runtime, day = stored
    seed(runtime, day, job='j2', status='failed')
    seed(runtime, day, job='j3', status='cancelled')
    seed(runtime, day, job='index', mode='process_index')
    assert ids(client.get('/api/jobs')) == ['j3', 'j2', 'j1']
    assert ids(client.get('/api/jobs', params={'mode': 'process_index'})) == ['index']
    assert ids(client.get('/api/jobs', params={'status': 'failed', 'module_id': MODULE, 'date_from': '20261006', 'date_to': '20261006'})) == ['j2']
    assert ids(client.get('/api/jobs', params={'module_id': 'absent'})) == []
    assert ids(client.get('/api/jobs', params={'date_from': '20261007'})) == []
    first = client.get('/api/jobs', params={'limit': 1}).json()
    second = client.get('/api/jobs', params={'limit': 1, 'cursor': first['page']['next_cursor']})
    assert ids(second) == ['j2']
    previous = second.json()['page']['previous_cursor']
    assert ids(client.get('/api/jobs', params={'limit': 1, 'cursor': previous})) == ['j3']
    assert set(first['items'][0]) == {'job_id','profile_version','module_id','equipment_id','pm','target_date','status','stage','progress','created_at','started_at','finished_at','mode'}
    # No source reads or heavy-table queries are needed to reopen failed results.
    (day / 'sequence.log').unlink()
    assert ids(client.get('/api/jobs', params={'status': 'failed'})) == ['j2']


@pytest.mark.parametrize('query', [
    'date_from=20260229', 'date_to=20261301', 'date_from=20261102&date_to=20261030',
    'status=invalid', 'mode=invalid', 'limit=0', 'limit=501', 'limit=1.0',
    'limit=1&limit=2', 'module_id=a&module_id=b', 'other=1', 'cursor=',
])
def test_invalid_history_queries(stored, query):
    client, _, _ = stored
    error(client.get('/api/jobs?' + query), 422, 'VALIDATION_ERROR')


def test_cursor_binding_tampering_changes_expiry_and_limits(stored):
    client, runtime, day = stored
    seed(runtime, day, job='j2')
    token = client.get('/api/jobs?limit=1').json()['page']['next_cursor']
    error(client.get('/api/jobs', params={'limit': 2, 'cursor': token}), 400, 'INVALID_CURSOR')
    error(client.get('/api/jobs', params={'limit': 1, 'status': 'completed', 'cursor': token}), 400, 'INVALID_CURSOR')
    error(client.get('/api/jobs', params={'limit': 1, 'cursor': token + 'x'}), 400, 'INVALID_CURSOR')
    assert client.delete('/api/jobs/j2').status_code == 204
    error(client.get('/api/jobs', params={'limit': 1, 'cursor': token}), 409, 'CURSOR_STALE')
    seed(runtime, day, job='j3')
    token = client.get('/api/jobs?limit=1').json()['page']['next_cursor']
    runtime.history.paging.ttl = 0
    error(client.get('/api/jobs', params={'limit': 1, 'cursor': token}), 409, 'CURSOR_STALE')
    runtime.history.max_scan = 1
    error(client.get('/api/jobs'), 503, 'QUERY_BUDGET_EXCEEDED')


def test_active_rows_are_provisional_and_status_updates_expire_cursor(stored):
    client, runtime, day = stored
    seed(runtime, day, job='queued', status='queued')
    first = client.get('/api/jobs?limit=1').json()
    assert first['page']['provisional'] is True
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET stage='new' WHERE job_id='queued'"))
    error(client.get('/api/jobs', params={'limit': 1, 'cursor': first['page']['next_cursor']}), 409, 'CURSOR_STALE')


def test_created_at_precision_orders_chronologically_and_prunes_oldest(stored):
    client, runtime, day = stored
    for key in ('j2', 'j3', 'j4'):
        seed(runtime, day, job=key)
    def save(u):
        for key, timestamp in [('j1','2026-10-28T00:00:00Z'),('j2','2026-10-28T00:00:00.9Z'),
                               ('j3','2026-10-28T00:00:00.900000Z'),('j4','2026-10-28T00:00:01Z')]:
            u.execute('UPDATE analysis_job SET created_at=? WHERE job_id=?', (timestamp, key))
    runtime.database.write(save)
    assert ids(client.get('/api/jobs')) == ['j4', 'j3', 'j2', 'j1']
    settings, tag = runtime.settings.get()
    settings.retention_count = 2
    runtime.settings.replace(settings, tag)
    assert runtime.history.prune() == ['j1', 'j2']


def test_delete_entire_graph_and_only_target_caches_preserving_raw_and_other_jobs(stored):
    client, runtime, day = stored
    graph(runtime)
    seed(runtime, day, job='keep')
    runtime.database.write(lambda u: run(u, job='keep'))
    for job in ('j1', 'keep'):
        valid(client.get(f'/api/jobs/{job}/summary'), 'JobSummary')
        assert client.get(f'/api/jobs/{job}/timeline/overview', params={'execution_id': 'p1'}).status_code == 200
    before = (day / 'sequence.log').read_bytes()
    assert set(runtime.executions.cache) == {'j1', 'keep'}
    result = client.delete('/api/jobs/j1')
    assert result.status_code == 204 and result.content == b'' and result.headers['cache-control'] == 'no-store'
    assert (day / 'sequence.log').read_bytes() == before
    assert set(runtime.executions.cache) == {'keep'}
    assert all(value[3] == 'keep' for value in runtime.timeline.overviews.cache.values())
    with runtime.database.reader() as u:
        for table in ('analysis_job','log_file','parsed_event','execution','event_link','incident','incident_evidence','ai_analysis'):
            assert u.scalar('SELECT count(*) FROM ' + table + " WHERE job_id='j1'") == 0
        assert u.scalar('SELECT count(*) FROM parsing_profile') == 1
        assert not u.fetchall('PRAGMA foreign_key_check')
    error(client.get('/api/jobs/j1/summary'), 404, 'RESOURCE_NOT_FOUND')
    error(client.delete('/api/jobs/j1'), 404, 'RESOURCE_NOT_FOUND')


@pytest.mark.parametrize('protection', ['active', 'ai_queued', 'ai_running', 'ai_cleanup', 'executor', 'export', 'sample', 'excluded', 'baseline_json', 'profile_json', 'cross_ai'])
def test_delete_blocks_live_work_and_fk_json_references(stored, protection):
    client, runtime, day = stored
    if protection == 'active':
        seed(runtime, day, job='active', status='queued')
        error(client.delete('/api/jobs/active'), 409, 'JOB_ACTIVE')
        return
    if protection.startswith('ai_') and protection != 'ai_cleanup':
        graph(runtime, ai_status=protection.removeprefix('ai_'))
    elif protection == 'ai_cleanup':
        runtime.analyses.owned[('j1','i','selection')] = object()
    elif protection == 'executor':
        runtime.jobs.tasks['j1'] = object()
    elif protection in ('sample', 'excluded', 'baseline_json'):
        baseline(runtime, included=0 if protection == 'excluded' else 1, json_only=protection == 'baseline_json')
    elif protection == 'profile_json':
        runtime.database.write(lambda u: u.execute("UPDATE parsing_profile SET generation_json=?", (encode_json({'sample': {'job_id': 'j1'}}),)))
    elif protection == 'cross_ai':
        seed(runtime, day, job='other')
        runtime.database.write(lambda u: run(u, job='other'))
        graph(runtime, job='other')
        runtime.database.write(lambda u: u.execute("UPDATE ai_analysis SET input_json=? WHERE job_id='other'", (encode_json({'evidence': [{'job_id': 'j1'}]}),)))
    try:
        if protection == 'export':
            with runtime.database.job_lease('j1'):
                error(client.delete('/api/jobs/j1'), 409, 'RESOURCE_IN_USE')
        else:
            error(client.delete('/api/jobs/j1'), 409, 'RESOURCE_IN_USE')
        with runtime.database.reader() as u:
            assert u.scalar("SELECT 1 FROM analysis_job WHERE job_id='j1'") == 1
    finally:
        if protection == 'ai_cleanup': runtime.analyses.owned.clear()
        if protection == 'executor': runtime.jobs.tasks.clear()


def reasons(response):
    assert response.status_code == 409, response.text
    return [d['reason'] for d in response.json()['error']['details'] if d['field'] == 'job_id']


@pytest.mark.parametrize('kind', ['sample', 'excluded', 'baseline_json'])
def test_baseline_sample_is_named_then_detached_keeping_the_baseline(stored, kind):
    """-372: without the value the 409 names the baselines; with it only the job's sample rows go."""
    client, runtime, _ = stored
    baseline(runtime, included=0 if kind == 'excluded' else 1, json_only=kind == 'baseline_json')
    refused = client.delete('/api/jobs/j1')
    error(refused, 409, 'RESOURCE_IN_USE')
    first, *named = refused.json()['error']['details']
    assert first == {'field': 'job_id', 'reason': 'baseline_sample'}
    assert [(d['field'], json.loads(d['reason'])) for d in named] == [('baseline', {
        'baseline_id': 'b', 'module_id': 'mod-1', 'recipe': 'R1', 'process_type': 'PROC', 'version': 1})]
    error(client.delete('/api/jobs/j1?detach_baselines=maybe'), 422, 'VALIDATION_ERROR')
    assert client.delete('/api/jobs/j1', params={'detach_baselines': 'true'}).status_code == 204
    with runtime.database.reader() as u:
        assert u.scalar("SELECT count(*) FROM analysis_job WHERE job_id='j1'") == 0
        assert u.scalar('SELECT count(*) FROM baseline_execution') == 0
        assert u.scalar("SELECT count(*) FROM normal_baseline WHERE baseline_id='b'") == 1
        assert not u.fetchall('PRAGMA foreign_key_check')


@pytest.mark.parametrize('other', ['ai_running', 'export', 'executor', 'profile_json', 'cross_ai', 'cross_incident'])
def test_other_reasons_come_before_the_baseline_and_still_refuse_a_detach(stored, other):
    client, runtime, day = stored
    baseline(runtime)
    if other == 'ai_running':
        graph(runtime, ai_status='running')
    elif other == 'executor':
        runtime.jobs.tasks['j1'] = object()
    elif other == 'profile_json':
        runtime.database.write(lambda u: u.execute("UPDATE parsing_profile SET generation_json=?", (encode_json({'sample': {'job_id': 'j1'}}),)))
    elif other.startswith('cross_'):
        seed(runtime, day, job='other')
        runtime.database.write(lambda u: run(u, job='other'))
        graph(runtime, job='other')
        table = 'ai_analysis SET input_json' if other == 'cross_ai' else 'incident SET metrics_json'
        runtime.database.write(lambda u: u.execute(f"UPDATE {table}=? WHERE job_id='other'", (encode_json({'evidence': [{'job_id': 'j1'}]}),)))
    expected = {'ai_running': 'active_ai', 'export': 'export_lease', 'executor': 'job_executor', 'profile_json': 'profile_evidence',
                'cross_ai': 'ai_evidence', 'cross_incident': 'incident_evidence'}[other]
    try:
        for path in ('/api/jobs/j1', '/api/jobs/j1?detach_baselines=true'):
            if other == 'export':
                with runtime.database.job_lease('j1'):
                    assert reasons(client.delete(path)) == [expected]
            else:
                assert reasons(client.delete(path)) == [expected]
        with runtime.database.reader() as u:
            assert u.scalar("SELECT count(*) FROM baseline_execution WHERE job_id='j1'") == 1
    finally:
        runtime.jobs.tasks.clear()


def test_ai_input_citing_the_job_only_as_a_baseline_sample_goes_with_the_baseline(stored):
    """-372: another job's AI input cites the sample job through its applied baseline; that is the baseline reason."""
    client, runtime, day = stored
    baseline(runtime)
    seed(runtime, day, job='other')
    runtime.database.write(lambda u: run(u, job='other'))
    graph(runtime, job='other')
    cited = {'context': {'baseline': {'included_samples': [{'job_id': 'j1', 'execution_id': 'p1'}],
                                      'evidence': [{'record': {'job_id': 'j1'}}]}}}
    runtime.database.write(lambda u: u.execute("UPDATE ai_analysis SET input_json=?,response_json=? WHERE job_id='other'",
                                               (encode_json(cited), encode_json({'evidence': [{'job_id': 'j1'}]}))))
    assert reasons(client.delete('/api/jobs/j1')) == ['baseline_sample']
    assert client.delete('/api/jobs/j1', params={'detach_baselines': 'true'}).status_code == 204
    with runtime.database.reader() as u:
        assert u.scalar("SELECT count(*) FROM ai_analysis WHERE job_id='other'") == 1


def test_delete_rolls_back_every_table_on_midway_failure(stored, monkeypatch):
    client, runtime, _ = stored
    graph(runtime)
    original = runtime.history._erase
    def fail(u, job):
        original(u, job)
        raise ApiError(500, 'DELETE_FAILED', '합성 실패')
    monkeypatch.setattr(runtime.history, '_erase', fail)
    error(client.delete('/api/jobs/j1'), 500, 'DELETE_FAILED')
    with runtime.database.reader() as u:
        for table in ('analysis_job','log_file','parsed_event','execution','event_link','incident','incident_evidence','ai_analysis'):
            assert u.scalar('SELECT count(*) FROM ' + table + " WHERE job_id='j1'") > 0
        assert not u.fetchall('PRAGMA foreign_key_check')


def test_concurrent_delete_has_one_success(stored):
    client, _, _ = stored
    barrier = threading.Barrier(2)
    def remove(_):
        barrier.wait(timeout=5)
        return client.delete('/api/jobs/j1').status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(remove, (1, 2))) == [204, 404]


def test_prune_uses_identical_protection_oldest_first_and_keeps_sources(stored):
    client, runtime, day = stored
    baseline(runtime)
    for key in ('j2', 'j3', 'j4'):
        seed(runtime, day, job=key, status='failed')
    seed(runtime, day, job='active', status='queued')
    settings, tag = runtime.settings.get()
    settings.retention_count = 2
    runtime.settings.replace(settings, tag)
    assert runtime.history.prune() == ['j2', 'j3']
    assert ids(client.get('/api/jobs')) == ['j4', 'j1', 'active']
    assert (day / 'sequence.log').exists()
    assert runtime.history.prune() == []
    with runtime.database.reader() as u:  # -372: retention never detaches a sample automatically
        assert u.scalar("SELECT count(*) FROM baseline_execution WHERE job_id='j1'") == 1


def test_prune_failure_rolls_back_all_candidates(stored, monkeypatch):
    _, runtime, day = stored
    seed(runtime, day, job='j2')
    seed(runtime, day, job='j3')
    settings, tag = runtime.settings.get()
    settings.retention_count = 1
    runtime.settings.replace(settings, tag)
    original = runtime.history._erase
    def fail(u, job):
        original(u, job)
        if job == 'j2': raise StorageError('DB_DISK_FULL')
    monkeypatch.setattr(runtime.history, '_erase', fail)
    with pytest.raises(StorageError): runtime.history.prune()
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM analysis_job') == 3


def test_history_and_reference_check_deadlines_leave_evidence_intact(stored):
    client, runtime, _ = stored
    runtime.history.query_seconds = 0
    error(client.get('/api/jobs'), 503, 'QUERY_BUDGET_EXCEEDED')
    error(client.delete('/api/jobs/j1'), 503, 'QUERY_BUDGET_EXCEEDED')
    with runtime.database.reader() as u:
        assert u.scalar("SELECT count(*) FROM analysis_job WHERE job_id='j1'") == 1
        assert u.scalar("SELECT count(*) FROM execution WHERE job_id='j1'") == 1


def test_reference_creation_and_deletion_share_writer_transaction(stored):
    client, runtime, _ = stored
    entered, proceed = threading.Event(), threading.Event()
    def refer(u):
        u.execute("INSERT INTO normal_baseline VALUES ('b','synthetic-v1','mod-1','R1','PROC',1,'{}')")
        u.execute("INSERT INTO baseline_execution VALUES ('b','j1','p1',1,NULL)")
        entered.set()
        assert proceed.wait(5)
    with ThreadPoolExecutor(max_workers=2) as pool:
        created = pool.submit(runtime.database.write, refer)
        assert entered.wait(5)
        deletion = pool.submit(client.delete, '/api/jobs/j1')
        proceed.set()
        created.result(timeout=5)
        error(deletion.result(timeout=5), 409, 'RESOURCE_IN_USE')


def test_automatic_retention_on_settings_change_and_shutdown(running):
    client, runtime, day = running
    for key in ('j1', 'j2', 'j3'):
        seed(runtime, day, job=key)
    settings, tag = runtime.settings.get()
    settings.retention_count = 1
    runtime.settings.replace(settings, tag)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with runtime.database.reader() as u:
            if u.scalar('SELECT count(*) FROM analysis_job') == 1: break
        time.sleep(.01)
    assert ids(client.get('/api/jobs')) == ['j3']
    assert runtime.history.last_error is None
    client.portal.call(runtime.history.close)
    assert runtime.history.task.done()


@pytest.mark.parametrize('method,path', [('get','/api/jobs'), ('delete','/api/jobs/j1')])
def test_history_boundary_rejects_bodies_and_unknown_query(stored, method, path):
    client, _, _ = stored
    error(client.request(method, path, content=b'{}'), 422, 'VALIDATION_ERROR')
    error(client.request(method, path + '?private=1'), 422, 'VALIDATION_ERROR')
