"""Real HTTP/SQLite execution queries over synthetic stored evidence, not -84."""
import json
import time
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest

from api.execution_models import WaferTiles
from storage import encode_json
from storage.database import UnitOfWork
from storage import StorageError
from test_profiles_api import running, profile, error, CONTRACT, MODULE

JOB = '/api/jobs/j1'


def seed(runtime, day, *, job='j1', status='completed', alarm=True, mode='full'):
    value = profile(); value['status'] = 'approved'
    root = {'path_template': str(day.parent / '{날짜}'), 'source_type': 'SYNTHETIC', 'masking_scope': 'synthetic'}
    config = {'mode': mode, 'equipment_id': 'EQ1', 'pm': 'Module1', 'roots': {'Module1': root, **({'alarm': root} if alarm else {})},
              'pm_aliases': {}, 'baselines': [], 'policy': runtime.settings.get()[0].defaults.model_dump(mode='json'),
              'observation_start': '2026-10-06T00:00:00', 'observation_end': '2026-10-07T00:00:00',
              'allow_alarm_unavailable': False, '_lifecycle': {'catalog_complete': True, 'unknown_files': ['20261006/notes.txt']}}
    def save(unit):
        if not unit.scalar('SELECT count(*) FROM parsing_profile'):
            unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)', ('synthetic-v1', encode_json(value)))
        unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,progress,config_json,created_at,started_at,finished_at)
                        VALUES (?,'synthetic-v1',?,'20261006',?,?,?,'2026-10-28T00:00:00Z',?,?)''',
                     (job, MODULE, status, 100 if status == 'completed' else 0, encode_json(config),
                      None if status == 'queued' else '2026-10-28T00:00:01Z',
                      None if status in ('queued', 'parsing', 'analyzing') else '2026-10-28T00:00:02Z'))
        unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime,read_offset,line_count,parse_stats_json)
            VALUES (?,'f','Module1','20261006/sequence.log','sequence',100000,0,100000,20,?)''',
            (job, encode_json({'state': 'parsed', 'stats': {'ok': 20, 'partial': 0, 'unparsed': 0}, 'error': None})))
    runtime.database.write(save)


def event(unit, *, job='j1', owner=None, kind='info', ts='2026-10-06T18:00:00.5', status=None, process_type=None, attrs=None, function=None):
    line = unit.scalar('SELECT count(*)+1 FROM parsed_event WHERE job_id=?', (job,))
    key = 'Module1/20261006/sequence.log:' + str(line)
    unit.execute('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,event_type,status,process_type,attrs_json,function,parse_status,message)
                    VALUES (?,?,'f',?,?,?,?,?,?,?,?, 'ok','synthetic')''',
                 (job, key, owner, line * 10, ts, kind, status, process_type, encode_json(attrs or {}), function))
    return key


def run(unit, key='p1', *, job='j1', group='w1', parent=None, execution_type='process', ordinal=1,
        process_type='PROC', pairing='paired', end_status='SUCCESS', start='2026-10-06T18:00:00.5',
        end='2026-10-06T18:00:00.500001', attrs=None, metrics=None):
    attrs = {'recipe': 'R1', 'lot': 'L1', 'wafer': group or 'unknown', 'slot': '01'} if attrs is None else attrs
    first = event(unit, job=job, kind='process_run' if execution_type == 'process' else 'function_run', ts=start,
                  process_type=process_type if execution_type == 'process' else None, attrs=attrs, function='function-A') if start else None
    last = event(unit, job=job, kind='process_end' if execution_type == 'process' else 'function_end', ts=end,
                 status=end_status, process_type=process_type if execution_type == 'process' else None, function='function-A') if end else None
    unit.execute('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,wafer_run_id,start_event_id,end_event_id,pairing_status,metrics_json)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''', (job, key, parent, execution_type, ordinal, group if execution_type == 'process' else None, first, last, pairing,
                    encode_json(metrics if metrics is not None else {'expected_process_types': ['PROC', 'POST']})))
    unit.execute('UPDATE parsed_event SET execution_id=? WHERE job_id=? AND event_id IN (?,?)', (key, job, first, last))
    return first, last


def valid(response, schema):
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    result = response.json()
    Draft202012Validator({'$ref': '#/components/schemas/' + schema, 'components': CONTRACT['components']}).validate(result)
    return result


@pytest.fixture
def prepared(running):
    client, runtime, day = running
    seed(runtime, day)
    runtime.database.write(lambda u: run(u))
    return client, runtime, day


def test_detail_supports_source_derived_execution_ids(prepared):
    client, runtime, _ = prepared
    key = 'process:Module1/20261006/sequence.log:11'
    runtime.database.write(lambda unit: run(unit, key, ordinal=2))
    result = valid(client.get(JOB + '/executions/' + key), 'Execution')
    assert result['execution_id'] == key


def test_detail_exact_microseconds_raw_times_metadata_and_child_inheritance(prepared):
    client, runtime, day = prepared
    def save(unit):
        run(unit, 'step', parent='p1', execution_type='step', attrs={'step_name': 'Etch', 'recipe': 'must-not-inherit'})
        event(unit, owner='p1', attrs={'wafer': 'W1'})
    runtime.database.write(save)
    (day / 'sequence.log').unlink()
    result = valid(client.get(JOB + '/executions/p1'), 'Execution')
    assert result['duration'] == {'value_ms': .001, 'method': 'run_end', 'reason': None}
    assert result['start_ts'].endswith('.5') and result['end_ts'].endswith('.500001')
    assert result['attributes']['slot']['value'] == '01'
    assert result['attributes']['wafer']['state'] == 'conflict'
    child = valid(client.get(JOB + '/executions/step'), 'Execution')
    assert child['name'] == 'Etch' and child['process_type'] == 'PROC'
    assert child['wafer_run_id'] == 'w1'
    assert child['attributes']['recipe']['value'] == 'R1'
    assert child['attributes']['wafer'] == result['attributes']['wafer']
    assert 'children' not in child


@pytest.mark.parametrize('structured', [False, True])
def test_explicit_metadata_refs_allow_shared_but_reject_another_process(prepared, structured):
    client, runtime, _ = prepared
    def refs(event_id):
        return {'recipe': {'status': 'confirmed', 'event_ids': [event_id]}} if structured else [event_id]
    def save(unit):
        shared = event(unit, attrs={'recipe': 'R2'})
        unit.execute('UPDATE execution SET metrics_json=? WHERE execution_id=?', (encode_json({'metadata_refs': refs(shared)}), 'p1'))
    runtime.database.write(save)
    result = valid(client.get(JOB + '/executions/p1'), 'Execution')
    assert result['attributes']['recipe']['state'] == 'conflict'
    assert valid(client.get(JOB + '/executions', params={'recipe': 'R1'}), 'ExecutionPage')['items'] == []
    def foreign(unit):
        first, _ = run(unit, 'p2', ordinal=2)
        unit.execute('UPDATE execution SET metrics_json=? WHERE execution_id=?', (encode_json({'metadata_refs': refs(first)}), 'p1'))
    runtime.database.write(foreign)
    error(client.get(JOB + '/executions/p1'), 500, 'EXECUTION_METADATA_INVALID')


@pytest.mark.parametrize('pairing,start,end,reason', [
    ('paired', '2026-10-06T18:00:01', '2026-10-06T18:00:00', 'negative_duration'),
    ('range_cut', '2026-10-06T18:00:00', None, 'range_cut'),
    ('orphan_end', None, '2026-10-06T18:00:00', 'orphan_end'),
    ('missing_end', '2026-10-06T18:00:00', None, 'missing_end'),
    ('boundary_only', '2026-10-06T18:00:00', None, 'unverified_boundary'),
])
def test_missing_or_negative_duration_never_becomes_zero_or_success(prepared, pairing, start, end, reason):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: run(u, 'edge', pairing=pairing, start=start, end=end))
    result = valid(client.get(JOB + '/executions/edge'), 'Execution')
    assert result['duration'] == {'value_ms': None, 'method': 'unavailable', 'reason': reason}
    if end is None:
        assert result['end_ts'] is None and result['end_status'] is None


@pytest.mark.parametrize('boundary_key', ['boundary_end_event_id', 'boundary_event_id'])
def test_boundary_only_uses_actual_ancestor_end_without_fabricating_end(prepared, boundary_key):
    client, runtime, _ = prepared
    def save(unit):
        boundary = unit.scalar("SELECT end_event_id FROM execution WHERE execution_id='p1'")
        run(unit, 'step', parent='p1', execution_type='step', pairing='boundary_only', end=None,
            attrs={'step_name': 'Boundary step'}, metrics={boundary_key: boundary})
    runtime.database.write(save)
    result = valid(client.get(JOB + '/executions/step'), 'Execution')
    assert result['duration']['method'] == 'boundary_only' and result['duration']['value_ms'] == .001
    assert result['end_event_id'] is result['end_ts'] is result['end_status'] is None


def test_keyset_pages_previous_ties_filters_and_cross_job_isolation(prepared):
    client, runtime, day = prepared
    runtime.database.write(lambda u: [run(u, f'p{i}', ordinal=1, group='w' + str(i)) for i in range(2, 8)])
    runtime.database.write(lambda u: run(u, 'child', parent='p1', execution_type='step'))
    first = valid(client.get(JOB + '/executions', params={'limit': 2}), 'ExecutionPage')
    second = valid(client.get(JOB + '/executions', params={'limit': 2, 'cursor': first['page']['next_cursor']}), 'ExecutionPage')
    previous = valid(client.get(JOB + '/executions', params={'limit': 2, 'cursor': second['page']['previous_cursor']}), 'ExecutionPage')
    assert previous['items'] == first['items']
    ids, current = [], first
    while True:
        ids += [x['execution_id'] for x in current['items']]
        if not current['page']['next_cursor']: break
        current = valid(client.get(JOB + '/executions', params={'limit': 2, 'cursor': current['page']['next_cursor']}), 'ExecutionPage')
    assert ids == [f'p{i}' for i in range(1, 8)]
    children = valid(client.get(JOB + '/executions', params={'execution_type': 'step', 'parent_execution_id': 'p1'}), 'ExecutionPage')
    assert [i['execution_id'] for i in children['items']] == ['child']
    children = valid(client.get(JOB + '/executions', params={'execution_type': 'step', 'wafer_run_id': 'w1'}), 'ExecutionPage')
    assert [i['execution_id'] for i in children['items']] == ['child']
    token = first['page']['next_cursor']
    for extra in ({'limit': 3}, {'limit': 2, 'recipe': 'R1'}):
        error(client.get(JOB + '/executions', params={**extra, 'cursor': token}), 400, 'INVALID_CURSOR')
    seed(runtime, day, job='other')
    error(client.get('/api/jobs/other/executions/p1'), 404, 'RESOURCE_NOT_FOUND')
    error(client.get('/api/jobs/other/executions', params={'limit': 2, 'cursor': token}), 400, 'INVALID_CURSOR')
    runtime.executions.ttl = -1
    error(client.get(JOB + '/executions', params={'limit': 2, 'cursor': token}), 409, 'CURSOR_STALE')


@pytest.mark.parametrize('query', ['limit=0', 'limit=501', 'limit=1.0', 'limit=%2B1', 'limit=1&limit=2',
                                  'execution_type=other', 'unknown=x', 'parent_execution_id=', 'cursor=', 'process_type=NONE'])
def test_invalid_queries_are_rejected(prepared, query):
    client, _, _ = prepared
    assert client.get(JOB + '/executions?' + query).status_code == 422


def test_progress_first_page_is_provisional_and_summary_does_not_aggregate(prepared, monkeypatch):
    client, runtime, day = prepared
    seed(runtime, day, job='active', status='parsing')
    runtime.database.write(lambda u: [run(u, f'a{i}', job='active', ordinal=i + 1) for i in range(4)])
    result = valid(client.get('/api/jobs/active/executions', params={'limit': 1}), 'ExecutionPage')
    assert result['page'] == {'next_cursor': None, 'previous_cursor': None, 'provisional': True}
    monkeypatch.setattr(runtime.executions, '_summary', lambda *a: pytest.fail('Active summary must not aggregate'))
    error(client.get('/api/jobs/active/summary'), 409, 'JOB_NOT_TERMINAL')
    assert client.get(JOB + '/summary?limit=1').status_code == 422
    assert client.request('GET', JOB + '/executions/p1', content=b'body').status_code == 422


def test_summary_coverage_day_unknown_files_histogram_and_scope(prepared):
    client, runtime, day = prepared
    seed(runtime, day, job='other')
    def save(unit):
        event(unit, kind='alarm_act', ts='2026-10-06T23:59:59.999999')
        event(unit, job='other', kind='alarm_act', ts='2026-10-06T23:59:59.999999')
        event(unit, job='other', kind='process_run', ts='2026-10-06T00:00:00', process_type='PROC')
        event(unit, kind='alarm_act', ts='2026-10-06T23:59:59')
        event(unit, kind='alarm_act', ts='2026-10-07T00:00:00')
        event(unit, kind='alarm_act', ts=None)
        event(unit, kind='alarm_clr', ts='2026-10-07T00:01:00')
    runtime.database.write(save)
    result = valid(client.get(JOB + '/summary'), 'JobSummary')
    assert result['day']['file_count'] == 1 and result['day']['unknown_files'] == ['20261006/notes.txt']
    assert result['day']['first_ts'].endswith('.5') and result['day']['last_ts'].endswith('.500001')
    assert result['day']['recipes'] == ['R1']
    assert [(b['start'], b['end'], b['count']) for b in result['alarm_histogram']] == [
        ('2026-10-06T23:59:00', '2026-10-07T00:00:00', 2), ('2026-10-07T00:00:00', '2026-10-07T00:01:00', 1)]
    coverage = {c['source_root']: c for c in result['coverage']}
    assert coverage['Module1']['state'] == 'observed' and coverage['Module1']['stats']['ok'] == 20
    assert coverage['alarm']['state'] == 'no_files' and coverage['alarm']['stats'] is None
    assert result['wafer_tiles']['unknown'] == 1  # Missing required POST stays unknown.


def test_summary_stops_at_the_analysis_span_end(prepared):
    """-330: next-day lines read for a run crossing midnight are the next day's job, not this day's alarms or range."""
    client, runtime, _ = prepared  # seed: observation_end 2026-10-07T00:00:00
    def save(unit):
        event(unit, kind='alarm_act', ts='2026-10-06T23:30:00')
        event(unit, kind='alarm_act', ts='2026-10-07T00:00:00.000001')
        event(unit, kind='alarm_act', ts='2026-10-07T00:58:00')
        event(unit, kind='process_end', ts='2026-10-07T23:58:33', status='SUCCESS', process_type='PROC')
    runtime.database.write(save)
    result = valid(client.get(JOB + '/summary'), 'JobSummary')
    assert [(b['start'], b['count']) for b in result['alarm_histogram']] == [('2026-10-06T23:30:00', 1)]
    assert result['day']['last_ts'] < '2026-10-07'


def test_process_key_and_day_counts_leave_start_less_process_apart(prepared):
    """-318: the Run PROCESS token names a process; an END without its start line is counted apart."""
    client, runtime, _ = prepared
    def save(unit):
        run(unit, 'p2', ordinal=2, group=None, process_type='POST', attrs={'pj': 'PJ1', 'job_time': '261006180001', 'recipe': 'R9'})
        run(unit, 'p3', ordinal=3, attrs={'lot': 'L7', 'pj': 'PJ2', 'job_time': '261006180002', 'recipe': 'R1'})
        run(unit, 'p4', ordinal=4, group=None, pairing='orphan_end', start=None)
    runtime.database.write(save)
    keys = {row['execution_id']: row['attributes']['process_key'] for row in valid(client.get(JOB + '/executions'), 'ExecutionPage')['items']}
    assert keys['p2']['value'] == 'PJ1@261006180001' and keys['p3']['value'] == 'L7_PJ2@261006180002'
    assert keys['p1']['state'] == keys['p4']['state'] == 'missing'  # no PJ token: never invented
    assert valid(client.get(JOB + '/summary'), 'JobSummary')['process_counts'] == {'proc': 2, 'post': 1, 'orphan_end': 1}


def test_process_key_uses_validated_recipe_prefix_from_ai_profile(prepared):
    client, runtime, _ = prepared
    def save(unit):
        run(unit, 'proc-prefix', ordinal=2, attrs={
            'lot': 'L7', 'recipe_reference_prefix': 'L7_PJ2@261006180002/Module1/RUN/Process/'})
        run(unit, 'post-prefix', ordinal=3, group=None, process_type='POST', attrs={
            'recipe_reference_prefix': 'PJ3@261006180003/Module1/RUN/Post/'})
        run(unit, 'wrong-lot', ordinal=4, attrs={
            'lot': 'L8', 'recipe_reference_prefix': 'L9_PJ4@261006180004/Module1/RUN/Process/'})
        run(unit, 'unknown-format', ordinal=5, attrs={
            'recipe_reference_prefix': 'L10@time/Module1/RUN/Process/'})
    runtime.database.write(save)
    keys = {row['execution_id']: row['attributes']['process_key'] for row in
            valid(client.get(JOB + '/executions'), 'ExecutionPage')['items']}
    assert keys['proc-prefix']['value'] == 'L7_PJ2@261006180002'
    assert keys['post-prefix']['value'] == 'PJ3@261006180003'
    assert keys['wrong-lot']['state'] == 'missing'
    assert keys['unknown-format']['state'] == 'missing'


@pytest.mark.parametrize('kind,stamps', [
    ('process_run', ['2026-10-06T18:00:00.5'] * 4),
    ('alarm_act', [f'2026-10-06T23:{minute:02d}:00' for minute in range(4)]),
])
def test_summary_preserves_independent_evidence_limits(prepared, monkeypatch, kind, stamps):
    client, runtime, _ = prepared
    monkeypatch.setattr('api.execution_service.MAX_EVIDENCE', 3)
    process_type = 'PROC' if kind == 'process_run' else None
    runtime.database.write(lambda unit: [event(unit, kind=kind, ts=stamp, process_type=process_type) for stamp in stamps])
    error(client.get(JOB + '/summary'), 503, 'QUERY_BUDGET_EXCEEDED')


def test_d04_tiles_are_exclusive_child_abort_does_not_interrupt_wafer(prepared):
    client, runtime, day = prepared
    seed(runtime, day, job='tiles')
    def save(unit):
        for n in range(4):
            run(unit, f'proc{n}', job='tiles', group=f'w{n}', end_status='ABORTED' if n == 0 else 'SUCCESS')
            run(unit, f'post{n}', job='tiles', group=f'w{n}', process_type='POST', ordinal=2,
                pairing='range_cut' if n < 2 else 'paired', end=None if n < 2 else '2026-10-06T18:00:02')
        run(unit, 'child', job='tiles', group='w2', parent='proc2', execution_type='function', end_status='ABORTED')
        for key, owner in [('i1', 'proc1'), ('i2', 'child'), ('i3', 'post2')]:
            unit.execute("INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json) VALUES ('tiles',?,?,'structure','{}')", (key, owner))
        run(unit, 'unlinked', job='tiles', group=None)
        run(unit, 'post-alone', job='tiles', group=None, process_type='POST')  # POST alone is not a warning (D03)
    runtime.database.write(save)
    result = valid(client.get('/api/jobs/tiles/summary'), 'JobSummary')
    assert result['wafer_tiles'] == {'total': 4, 'interrupted': 1, 'attention': 1, 'clear': 1, 'unknown': 1}
    # -582: the per-wafer state the screen filters by is the one each tile counted (attention = a candidate on the wafer)
    assert result['wafer_states'] == {'w0': 'interrupted', 'w1': 'unknown', 'w2': 'attention', 'w3': 'clear'}
    assert result['unlinked_execution_count'] == 1 and result['incident_count'] == 3
    assert result['execution_count'] == 11


@pytest.mark.parametrize('state,stats,offset,expected', [
    ('failed', None, 0, 'unavailable'), ('cancelled', {'ok': 1, 'partial': 0, 'unparsed': 0}, 10, 'partial'),
    ('parsed', {'ok': 0, 'partial': 0, 'unparsed': 0}, 100000, 'observed')])
def test_partial_or_unavailable_never_becomes_observed_zero(prepared, state, stats, offset, expected):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: u.execute('UPDATE log_file SET parse_stats_json=?,read_offset=?',
                           (encode_json({'state': state, 'stats': stats, 'error': None}), offset)))
    result = valid(client.get(JOB + '/summary'), 'JobSummary')
    c = next(c for c in result['coverage'] if c['source_root'] == 'Module1')
    assert c['state'] == expected
    assert (c['stats'] is None) == (stats is None)


def test_terminal_cache_is_bounded_ignores_feedback_and_checks_job_exists(prepared, monkeypatch):
    client, runtime, day = prepared
    service = runtime.executions
    calls = []
    original = service._summary
    monkeypatch.setattr(service, '_summary', lambda *args: (calls.append(1), original(*args))[1])
    runtime.database.write(lambda u: u.execute("INSERT INTO incident(job_id,incident_id,candidate_type,metrics_json) VALUES ('j1','i1','error','{}')"))
    first = valid(client.get(JOB + '/summary'), 'JobSummary')
    # Only permitted post-terminal records change; code evidence is unchanged.
    runtime.database.write(lambda u: u.execute("UPDATE incident SET feedback_json='[{\"note\":\"synthetic\"}]'"))
    runtime.database.write(lambda u: u.execute("INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,requested_at) VALUES ('j1','a1','i1','selection','queued','{}','2026-10-28T00:01:00Z')"))
    assert valid(client.get(JOB + '/summary'), 'JobSummary') == first
    assert len(calls) == 1
    service.cache_max_entries = 1
    seed(runtime, day, job='second')
    valid(client.get('/api/jobs/second/summary'), 'JobSummary')
    assert len(service.cache) == 1 and 'j1' not in service.cache
    error(client.get('/api/jobs/missing/summary'), 404, 'RESOURCE_NOT_FOUND')


def test_bulk_page_avoids_n_plus_one_and_query_budget_recovers(prepared, monkeypatch):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: [run(u, f'p{i}', ordinal=i) for i in range(2, 102)])
    calls, original = [], UnitOfWork._run
    def trace(self, sql, *args, **kwargs):
        calls.append(sql)
        return original(self, sql, *args, **kwargs)
    monkeypatch.setattr(UnitOfWork, '_run', trace)
    result = valid(client.get(JOB + '/executions', params={'limit': 100}), 'ExecutionPage')
    assert len(result['items']) == 100 and len(calls) <= 8
    runtime.executions.query_seconds = 0
    error(client.get(JOB + '/summary'), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.executions.query_seconds = 2
    runtime.executions.max_response_bytes = 10
    error(client.get(JOB + '/executions/p1'), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.executions.max_response_bytes = 1024 * 1024
    valid(client.get(JOB + '/executions/p1'), 'Execution')


def test_process_candidate_counts_ignore_unrelated_descendants_within_a_fixed_sql_work_budget(prepared, monkeypatch):
    client, runtime, day = prepared
    seed(runtime, day, job='other')
    def save(unit):
        run(unit, 'p2', ordinal=2, attrs={'recipe': 'R2'})
        run(unit, 'p3', ordinal=3)
        run(unit, 'step', parent='p1', execution_type='step')
        run(unit, 'function', parent='step', execution_type='function')
        run(unit, 'orphan', execution_type='function')
        run(unit, 'p1', job='other')
        unit.executemany('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,pairing_status,metrics_json)
            VALUES ('j1',?,'p1','function',?,'missing_end','{}')''',
            [(f'no-incident-{index}', index + 10) for index in range(12000)])
        unit.executemany('''INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json)
            VALUES (?,?,?,'error','{}')''', [('j1', 'direct-1', 'p1'), ('j1', 'direct-2', 'p1'),
            ('j1', 'child-1', 'function'), ('j1', 'child-2', 'function'), ('j1', 'child-3', 'function'),
            ('j1', 'second', 'p2'), ('j1', 'unlinked', None), ('j1', 'outside', 'orphan'), ('other', 'direct-1', 'p1')])
    runtime.database.write(save)
    original = UnitOfWork._run
    def bounded_work(self, sql, *args, **kwargs):
        if 'WITH RECURSIVE' not in sql or 'candidate_count' not in sql:
            return original(self, sql, *args, **kwargs)
        # Deterministic VM work bound: no machine-speed timing assertion. Sparse
        # incidents must not require visiting all 12,000 unrelated descendants.
        steps = 0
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
    first = valid(client.get(JOB + '/executions', params={'limit': 1}), 'ExecutionPage')
    assert [(item['execution_id'], item['metrics']['candidate_count']) for item in first['items']] == [('p1', 5)]
    second = valid(client.get(JOB + '/executions', params={'limit': 1, 'cursor': first['page']['next_cursor']}), 'ExecutionPage')
    assert [(item['execution_id'], item['metrics']['candidate_count']) for item in second['items']] == [('p2', 1)]
    previous = valid(client.get(JOB + '/executions', params={'limit': 1, 'cursor': second['page']['previous_cursor']}), 'ExecutionPage')
    assert previous['items'] == first['items']
    filtered = valid(client.get(JOB + '/executions', params={'recipe': 'R2', 'limit': 20}), 'ExecutionPage')
    assert [(item['execution_id'], item['metrics']['candidate_count']) for item in filtered['items']] == [('p2', 1)]
    all_items = valid(client.get(JOB + '/executions'), 'ExecutionPage')['items']
    assert {item['execution_id']: item['metrics']['candidate_count'] for item in all_items} == {'p1': 5, 'p2': 1, 'p3': 0}


def test_wafer_tile_model_rejects_overlapping_counts():
    with pytest.raises(ValueError):
        WaferTiles(total=1, interrupted=1, attention=1, clear=0, unknown=0)


@pytest.mark.parametrize('change,expected', [('proof', 'unknown'), ('parse-gap', 'unknown'), ('index', 'unknown'),
                                          ('out-of-scope', 'clear'), ('extra-post', 'unknown'),
                                          ('raw-gap', 'clear'), ('error-gap', 'unknown'), ('alarm-raw-gap', 'unknown')])
def test_complete_group_requires_explicit_parts_and_observation(prepared, change, expected):
    # parse-gap은 incomplete_errors가 없는 예전 통계라 지금처럼 판단 불가다. -568: 못 읽은 줄이 있어도 오류처럼 보이는 줄이
    # 없으면(raw-gap) 판정하고, 있으면(error-gap) 판단 불가다. 알람 줄은 하나라도 못 읽으면 판단 불가다(alarm-raw-gap)
    client, runtime, day = prepared
    seed(runtime, day, job='quality', alarm=change == 'alarm-raw-gap', mode='process_index' if change == 'index' else 'full')
    gap = {'raw-gap': 0, 'error-gap': 1}
    def save(unit):
        for kind in ('PROC', 'POST'):
            run(unit, kind, job='quality', process_type=kind, metrics={} if change == 'proof' else None)
        if change == 'extra-post': run(unit, 'extra', job='quality', process_type='POST')
        if change == 'parse-gap':
            unit.execute("UPDATE log_file SET parse_stats_json=json_set(parse_stats_json,'$.stats.unparsed',1) WHERE job_id='quality'")
        if change in gap:
            unit.execute("UPDATE log_file SET parse_stats_json=json_set(parse_stats_json,'$.stats.unparsed',2,'$.stats.incomplete_errors',?) WHERE job_id='quality'", (gap[change],))
        if change == 'alarm-raw-gap':
            unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime,read_offset,line_count,parse_stats_json)
                VALUES ('quality','a','alarm','20261006/alarm.log','alarm',10,0,10,2,?)''',
                (encode_json({'state': 'parsed', 'stats': {'ok': 1, 'partial': 0, 'unparsed': 1, 'incomplete_errors': 0}, 'error': None}),))
    runtime.database.write(save)
    result = valid(client.get('/api/jobs/quality/summary'), 'JobSummary')
    assert result['wafer_tiles'][expected] == 1


def test_detail_named_executions_cannot_accept_list_queries(prepared):
    client, runtime, _ = prepared
    runtime.database.write(lambda u: run(u, 'executions'))
    assert client.get(JOB + '/executions/executions?limit=1').status_code == 422


def test_sqlite_vm_budget_interrupts_real_query_then_new_reader_recovers(prepared):
    _, runtime, _ = prepared
    with pytest.raises(StorageError) as failure:
        with runtime.database.reader() as unit, unit.query_budget(.01):
            unit.scalar('WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM n WHERE x<100000000) SELECT sum(x) FROM n')
    assert failure.value.code == 'DB_QUERY_TIMEOUT'
    with runtime.database.reader() as unit:
        assert unit.scalar('SELECT 1') == 1


def test_completion_stores_day_event_summary_so_summary_does_not_rescan(prepared, monkeypatch):
    # -511: 공정 첫·끝 시각과 분당 알람 수는 그날 이벤트 전체를 훑어야 나온다(349만 줄이면 1.6초). 결과 조회 한도(2초)를
    # 넘지 않게 완료 때 한 번 저장한다. 저장한 값은 다시 훑은 값과 같아야 한다
    from functools import partial
    from api.job_repository import JobRepository
    client, runtime, day = prepared
    seed(runtime, day, job='done', status='analyzing')
    def save(unit):
        event(unit, job='done', kind='process_run', ts='2026-10-06T08:00:00.25', process_type='PROC')
        event(unit, job='done', kind='process_end', ts='2026-10-06T09:00:00', process_type='PROC')
        event(unit, job='done', kind='alarm_act', ts='2026-10-06T08:30:10')
        event(unit, job='done', kind='alarm_act', ts='2026-10-06T08:30:50')
        event(unit, job='done', kind='alarm_act', ts='2026-10-07T00:00:01')  # 분석 범위 뒤
    runtime.database.write(save)
    with runtime.database.reader() as unit:
        scanned = runtime.executions._event_summary(unit, 'done', '2026-10-07T00:00:00')
    client.portal.call(partial(JobRepository(runtime.database).complete, 'done', required_ok=True))
    with runtime.database.reader() as unit:
        config = json.loads(unit.scalar("SELECT config_json FROM analysis_job WHERE job_id='done'"))
    stored = config['_lifecycle']['event_summary']
    assert (stored['first_ts'], stored['last_ts'], stored['alarm_histogram']) == scanned
    monkeypatch.setattr(runtime.executions, '_event_summary', lambda *a: pytest.fail('completed job must not rescan its events'))
    result = valid(client.get('/api/jobs/done/summary'), 'JobSummary')
    assert (result['day']['first_ts'], result['day']['last_ts']) == ('2026-10-06T08:00:00.25', '2026-10-06T09:00:00')
    assert [(b['start'], b['count']) for b in result['alarm_histogram']] == [('2026-10-06T08:30:00', 2)]


def test_executor_preserves_unknown_file_list_in_terminal_summary(prepared):
    from functools import partial
    from api.job_repository import JobRepository
    client, runtime, day = prepared
    seed(runtime, day, job='port', status='parsing')
    client.portal.call(partial(JobRepository(runtime.database).catalog_complete, 'port',
                               unknown_files=['20261006/new-format.log', '20261006/new-format.log']))
    client.portal.call(JobRepository(runtime.database).fail, 'port')
    result = valid(client.get('/api/jobs/port/summary'), 'JobSummary')
    assert result['day']['unknown_files'] == ['20261006/new-format.log']
