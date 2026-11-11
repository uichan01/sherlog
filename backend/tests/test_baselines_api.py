"""Real HTTP/SQLite sample validation, immutable versions and reference protection."""
from concurrent.futures import ThreadPoolExecutor
import json

from jsonschema import Draft202012Validator
import pytest

from api.baseline_models import BaselineCreate
from storage import StorageError, encode_json
from storage.database import UnitOfWork
from test_profiles_api import running, error, profile, CONTRACT, MODULE
from test_executions_api import seed, run, event

URL = '/api/normal-baselines'


def request(samples=None, items=None):
    return dict(profile_version='synthetic-v1', module_id=MODULE, recipe='R1', process_type='PROC',
        samples=samples or [dict(job_id='j1', execution_id='p1', included=True, reason=None)],
        items=items or [dict(key='process', occurrence=1, kind='duration', unit='ms', range=dict(mode='mean_3sigma'))])


@pytest.fixture
def prepared(running):
    client, runtime, day = running
    seed(runtime, day)
    def save(u):
        first, end = run(u, start='2026-10-06T18:00:00', end='2026-10-06T18:00:00.100')
        u.execute('UPDATE parsed_event SET pm=?', ('Module1',))
    runtime.database.write(save)
    return client, runtime, day


def valid(response, name, status=200):
    assert response.status_code == status, response.text
    assert response.headers['cache-control'] == 'no-store'
    value = response.json()
    Draft202012Validator({'$ref': '#/components/schemas/' + name, 'components': CONTRACT['components']}).validate(value)
    return value


def test_preview_no_writes_create_recomputes_and_keeps_old_version(prepared):
    c, runtime, _ = prepared
    value = valid(c.post(URL + '/preview', json=request()), 'BaselinePreview')
    assert value['items'][0]['mean'] == 100
    assert value['warnings'] == ['low_sample_count:process#1', 'zero_stddev:process#1']
    assert value['items'][0]['sample_refs'][0]['line_no'] == 1
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 0
    # A preview is not a reservation: the create uses current stored evidence.
    runtime.database.write(lambda u: u.execute("UPDATE parsed_event SET ts='2026-10-06T18:00:00.200' WHERE event_type='process_end'"))
    response = c.post(URL, json=request())
    first = valid(response, 'Baseline', 201)
    assert first['version'] == 1 and first['items'][0]['mean'] == 200
    assert valid(c.get(response.headers['location']), 'Baseline') == first
    second = valid(c.post(URL, json=request()), 'Baseline', 201)
    assert second['version'] == 2 and second['baseline_id'] != first['baseline_id']
    assert valid(c.get(URL + '/' + first['baseline_id']), 'Baseline') == first
    with pytest.raises(StorageError):
        runtime.database.write(lambda u: u.execute('UPDATE normal_baseline SET version=4'))


@pytest.mark.parametrize('change', ['duplicate_sample', 'duplicate_item', 'zero_included', 'forged_id', 'forged_stats',
    'bool_occurrence', 'bad_range', 'null_percent', 'extra_range', 'bad_manual', 'too_many_samples'])
def test_reject_forged_duplicate_or_invalid_requests(prepared, change):
    c, _, _ = prepared
    body = request()
    if change == 'duplicate_sample': body['samples'] *= 2
    if change == 'duplicate_item': body['items'] *= 2
    if change == 'zero_included': body['samples'][0]['included'] = False
    if change == 'forged_id': body['baseline_id'] = 'client-id'
    if change == 'forged_stats': body['items'][0]['mean'] = 1
    if change == 'bool_occurrence': body['items'][0]['occurrence'] = True
    if change == 'bad_range': body['items'][0]['range'] = dict(mode='percent', percent=51)
    if change == 'null_percent': body['items'][0]['range'] = dict(mode='percent', percent=None)
    if change == 'extra_range': body['items'][0]['range'] = dict(mode='min_max', percent=3)
    if change == 'bad_manual': body['items'][0]['range'] = dict(mode='manual', lower=2, upper=1)
    if change == 'too_many_samples': body['samples'] *= 201
    error(c.post(URL + '/preview', json=body), 422, 'VALIDATION_ERROR')


@pytest.mark.parametrize('change,code', [('module', 'BASELINE_SCOPE_MISMATCH'), ('recipe', 'BASELINE_SCOPE_MISMATCH'),
    ('profile', 'BASELINE_SCOPE_MISMATCH'), ('process_type', 'BASELINE_SCOPE_MISMATCH'),
    ('queued', 'BASELINE_SAMPLE_INVALID'), ('index', 'BASELINE_SAMPLE_INVALID'), ('aborted', 'BASELINE_SAMPLE_INVALID'),
    ('range_cut', 'BASELINE_SAMPLE_INVALID'), ('unobserved', 'BASELINE_SAMPLE_INVALID'), ('partial_file', 'BASELINE_SAMPLE_INVALID')])
def test_sample_scope_and_forced_exclusions(prepared, change, code):
    c, runtime, _ = prepared
    body = request()
    def mutate(u):
        if change == 'module': u.execute("UPDATE analysis_job SET module_id='other'")
        if change == 'recipe': body['recipe'] = 'R2'
        if change == 'profile': u.execute("UPDATE analysis_job SET profile_version='other-v1'")
        if change == 'process_type': body['process_type'] = 'POST'
        if change == 'queued': u.execute("UPDATE analysis_job SET status='queued',progress=0,started_at=NULL,finished_at=NULL")
        if change == 'index': u.execute("UPDATE analysis_job SET config_json=json_set(config_json,'$.mode','process_index')")
        if change == 'aborted': u.execute("UPDATE parsed_event SET status='ABORTED' WHERE event_type='process_end'")
        if change == 'range_cut': u.execute("UPDATE execution SET pairing_status='range_cut'")
        if change == 'unobserved': u.execute("UPDATE analysis_job SET config_json=json_set(config_json,'$.observation_end',NULL)")
        if change == 'partial_file': u.execute("UPDATE log_file SET read_offset=10")
    if change == 'profile':
        # Keep FK valid while deliberately changing the job's profile scope.
        other = profile('other'); other['status'] = 'approved'
        runtime.database.write(lambda u: u.execute("INSERT INTO parsing_profile(profile_version,profile_json) VALUES ('other-v1',?)", (encode_json(other),)))
    runtime.database.write(mutate)
    error(c.post(URL + '/preview', json=body), 409, code)


def test_excluded_samples_retained_and_job_deletion_blocked(prepared):
    c, runtime, _ = prepared
    def save(u):
        run(u, 'p2', ordinal=2, end_status='ABORTED')
        u.execute('UPDATE parsed_event SET pm=?', ('Module1',))
    runtime.database.write(save)
    body = request(samples=[*request()['samples'], dict(job_id='j1', execution_id='p2', included=False, reason='operator excluded')])
    result = valid(c.post(URL, json=body), 'Baseline', 201)
    assert result['items'][0]['sample_count'] == 1
    assert result['samples'][1]['reason'] == 'operator excluded'
    error(c.delete('/api/jobs/j1'), 409, 'RESOURCE_IN_USE')
    assert valid(c.get(URL + '/' + result['baseline_id']), 'Baseline')['samples'] == result['samples']


def test_candidate_requires_recorded_manual_inclusion_reason(prepared):
    c, runtime, _ = prepared
    runtime.database.write(lambda u: u.execute("UPDATE parsed_event SET level='ERROR',level_source='log' WHERE event_type='process_run'"))
    error(c.post(URL + '/preview', json=request()), 422, 'BASELINE_SAMPLE_REVIEW_REQUIRED')
    body = request(); body['samples'][0]['reason'] = 'recovered error reviewed'
    valid(c.post(URL + '/preview', json=body), 'BaselinePreview')


@pytest.mark.parametrize('step_name', ['Etch', '식각' * 60], ids=['ascii', 'utf8'])
def test_storage_budget_includes_item_exclusions_and_utf8(prepared, step_name):
    c, runtime, _ = prepared
    def save(u):
        first = event(u, kind='step_run', process_type='PROC',
                      ts='2026-10-06T18:00:00.010', attrs={'step_name': step_name})
        boundary = event(u, owner='p1', kind='info', ts='2026-10-06T18:00:00.060')
        u.execute('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,
            ordinal,step_no,start_event_id,pairing_status,metrics_json)
            VALUES ('j1','s1','p1','step',2,1,?,'boundary_only',?)''',
            (first, encode_json({'boundary_event_id': boundary})))
        u.execute("UPDATE parsed_event SET execution_id='s1' WHERE event_id=?", (first,))
        for index in range(2, 21):
            run(u, 'p' + str(index), ordinal=index + 1)
        u.execute("UPDATE parsed_event SET pm='Module1'")
    runtime.database.write(save)
    body = request(samples=[dict(job_id='j1', execution_id='p' + str(i), included=True, reason=None)
                            for i in range(1, 21)],
        items=[dict(key='step:1:' + step_name, occurrence=1, kind='duration', unit='ms', range=dict(mode='min_max'))])
    preview = c.post(URL + '/preview', json=body)
    first = c.post(URL, json=body)
    valid(first, 'Baseline', 201)
    with runtime.database.reader() as u:
        metrics = u.scalar('SELECT metrics_json FROM normal_baseline')
    # A genuine exclusion-heavy result, without mocking the calculation engine.
    response_size = max(len(preview.content), len(first.content))
    lower = max(response_size, len(metrics)) if step_name != 'Etch' else response_size
    runtime.baselines.max_response_bytes = (lower + len(metrics.encode('utf-8'))) // 2
    assert response_size < runtime.baselines.max_response_bytes < len(metrics.encode('utf-8'))
    if step_name != 'Etch':
        assert len(metrics) < runtime.baselines.max_response_bytes  # characters fit; bytes do not
    error(c.post(URL, json=body), 503, 'QUERY_BUDGET_EXCEEDED')
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 1
        assert u.scalar('SELECT count(*) FROM baseline_execution') == 20
    error(c.get(first.headers['location']), 503, 'QUERY_BUDGET_EXCEEDED')
    # Exactly the full stored UTF-8 size is accepted, and is readable afterward.
    runtime.baselines.max_response_bytes = len(metrics.encode('utf-8'))
    second = c.post(URL, json=body)
    assert valid(second, 'Baseline', 201)['version'] == 2
    assert valid(c.get(second.headers['location']), 'Baseline') == second.json()


def test_item_exclusions_and_real_step_boundary_citations(prepared):
    c, runtime, _ = prepared
    def save(u):
        first = event(u, kind='step_run', process_type='PROC', ts='2026-10-06T18:00:00.010', attrs={'step_name': 'Etch'})
        boundary = event(u, owner='p1', kind='info', ts='2026-10-06T18:00:00.060')
        u.execute('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,step_no,start_event_id,pairing_status,metrics_json)
            VALUES ('j1','s1','p1','step',2,1,?,'boundary_only',?)''', (first, encode_json({'boundary_event_id': boundary})))
        u.execute("UPDATE parsed_event SET execution_id='s1' WHERE event_id=?", (first,))
        run(u, 'p2', ordinal=3, start='2026-10-06T18:00:01', end='2026-10-06T18:00:01.200')
        u.execute("UPDATE parsed_event SET pm='Module1'")
    runtime.database.write(save)
    body = request(samples=[*request()['samples'], dict(job_id='j1', execution_id='p2', included=True, reason=None)],
        items=[dict(key='step:1:Etch', occurrence=1, kind='duration', unit='ms', range=dict(mode='min_max'))])
    result = valid(c.post(URL, json=body), 'Baseline', 201)
    assert result['items'][0]['mean'] == 50 and result['items'][0]['sample_count'] == 1
    assert len(result['items'][0]['sample_refs']) == 2
    with runtime.database.reader() as u:
        saved = json.loads(u.scalar('SELECT metrics_json FROM normal_baseline'))
        assert saved['excluded_items'] == [dict(key='step:1:Etch', occurrence=1, job_id='j1', execution_id='p2', reason='missing_item')]
    body['items'][0]['unit'] = 's'
    error(c.post(URL, json=body), 422, 'BASELINE_ITEMS_INVALID')


def test_serialized_versions_and_mid_insert_rollback(prepared, monkeypatch):
    c, runtime, _ = prepared
    body = BaselineCreate.model_validate(request())
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: runtime.baselines.create(body), range(4)))
    assert sorted(r.version for r in results) == [1, 2, 3, 4]
    original = UnitOfWork.executemany
    def fail(self, sql, values):
        if sql.startswith('INSERT INTO baseline_execution'):
            values = list(values)
            broken = (values[0][0], 'missing-job', *values[0][2:])
            return original(self, sql, [values[0], broken])
        return original(self, sql, values)
    monkeypatch.setattr(UnitOfWork, 'executemany', fail)
    with pytest.raises(StorageError): runtime.baselines.create(body)
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 4
        assert u.scalar('SELECT count(*) FROM baseline_execution') == 4


def test_create_revalidates_after_preview_and_delete(prepared):
    c, runtime, _ = prepared
    valid(c.post(URL + '/preview', json=request()), 'BaselinePreview')
    assert c.delete('/api/jobs/j1').status_code == 204
    error(c.post(URL, json=request()), 404, 'RESOURCE_NOT_FOUND')
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 0
        assert u.scalar('SELECT count(*) FROM baseline_execution') == 0


def test_recipe_recorded_after_run_and_metadata_map_are_supported(prepared):
    c, runtime, _ = prepared
    def save(u):
        u.execute("UPDATE parsed_event SET attrs_json=json_remove(attrs_json,'$.recipe')")
        evidence = event(u, owner='p1', attrs={'recipe': 'R1'})
        u.execute("UPDATE execution SET metrics_json=? WHERE execution_id='p1'", (encode_json({
            'metadata_refs': {'recipe': {'status': 'confirmed', 'event_ids': [evidence]}}}),))
    runtime.database.write(save)
    valid(c.post(URL + '/preview', json=request()), 'BaselinePreview')


def test_more_than_one_hundred_duration_samples_keep_all_ai_statistic_citations(prepared):
    from api.evidence_models import BaselineStatistic
    c, runtime, _ = prepared
    def save(u):
        for i in range(2, 102):
            run(u, f'p{i}', ordinal=i)
        u.execute("UPDATE parsed_event SET pm='Module1'")
        u.execute('UPDATE log_file SET line_count=(SELECT count(*) FROM parsed_event)')
    runtime.database.write(save)
    samples = [dict(job_id='j1', execution_id=f'p{i}', included=True, reason=None) for i in range(1, 102)]
    baseline = valid(c.post(URL, json=request(samples=samples)), 'Baseline', 201)
    item = BaselineStatistic.model_validate(baseline['items'][0])
    assert item.sample_count == 101 and len(item.sample_refs) == 202


def test_process_type_conflict_is_not_a_normal_sample(prepared):
    c, runtime, _ = prepared
    runtime.database.write(lambda u: u.execute("UPDATE parsed_event SET process_type='POST' WHERE event_type='process_end'"))
    error(c.post(URL, json=request()), 409, 'BASELINE_SCOPE_MISMATCH')


def test_sample_order_is_canonical_in_create_detail_and_preview(prepared):
    c, runtime, _ = prepared
    runtime.database.write(lambda u: (run(u, 'p2', ordinal=2), u.execute("UPDATE parsed_event SET pm='Module1'")))
    body = request(samples=[dict(job_id='j1', execution_id='p2', included=True, reason=None), *request()['samples']])
    preview = valid(c.post(URL + '/preview', json=body), 'BaselinePreview')
    saved = valid(c.post(URL, json=body), 'Baseline', 201)
    assert saved['samples'] == preview['samples']
    assert valid(c.get(URL + '/' + saved['baseline_id']), 'Baseline') == saved


@pytest.mark.parametrize('constraint', ['query_seconds', 'max_response_bytes'])
def test_calculation_budget_failure_never_commits_a_partial_version(prepared, constraint):
    c, runtime, _ = prepared
    setattr(runtime.baselines, constraint, 0)
    error(c.post(URL, json=request()), 503, 'QUERY_BUDGET_EXCEEDED')
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM normal_baseline') == 0
        assert u.scalar('SELECT count(*) FROM baseline_execution') == 0


def test_summary_filter_paging_staleness_and_detail_errors(prepared):
    c, runtime, _ = prepared
    for _ in range(3): valid(c.post(URL, json=request()), 'Baseline', 201)
    first = valid(c.get(URL, params=dict(limit=1, module_id=MODULE)), 'BaselineSummaryPage')
    assert first['items'][0]['version'] == 3 and 'items' not in first['items'][0]
    nxt = valid(c.get(URL, params=dict(limit=1, module_id=MODULE, cursor=first['page']['next_cursor'])), 'BaselineSummaryPage')
    assert nxt['items'][0]['version'] == 2
    back = valid(c.get(URL, params=dict(limit=1, module_id=MODULE, cursor=nxt['page']['previous_cursor'])), 'BaselineSummaryPage')
    assert back['items'] == first['items']
    error(c.get(URL, params=dict(limit=2, cursor=first['page']['next_cursor'])), 400, 'INVALID_CURSOR')
    valid(c.post(URL, json=request()), 'Baseline', 201)
    error(c.get(URL, params=dict(limit=1, module_id=MODULE, cursor=first['page']['next_cursor'])), 409, 'CURSOR_STALE')
    assert valid(c.get(URL, params=dict(recipe='other')), 'BaselineSummaryPage')['items'] == []
    error(c.get(URL + '/missing'), 404, 'RESOURCE_NOT_FOUND')
    for query in ('limit=1&limit=2', 'limit=1.0', 'bogus=1'):
        error(c.get(URL + '?' + query), 422, 'VALIDATION_ERROR')
    error(c.request('GET', URL, content=b'{}'), 422, 'VALIDATION_ERROR')


def test_deleted_sample_analyses_leave_the_baseline_values_and_comparisons(prepared):
    """-372: sample analyses deleted after the warning. Values stay; detail/list name them; compare still works."""
    c, runtime, day = prepared
    for job, end in (('j2', '2026-10-06T18:00:00.300'), ('j3', '2026-10-06T18:00:00.200')):
        seed(runtime, day, job=job)
        runtime.database.write(lambda u: (run(u, job=job, start='2026-10-06T18:00:00', end=end),
                                          u.execute('UPDATE parsed_event SET pm=?', ('Module1',))))
    created = valid(c.post(URL, json=request(samples=[dict(job_id=j, execution_id='p1', included=True, reason=None)
                                                      for j in ('j1', 'j2')])), 'Baseline', 201)
    url, stats = URL + '/' + created['baseline_id'], ('sample_count', 'mean', 'stddev', 'lower', 'upper')
    assert c.delete('/api/jobs/j1', params=dict(detach_baselines='true')).status_code == 204
    detail = valid(c.get(url), 'Baseline')
    assert (detail['deleted_sample_jobs'], [s['job_id'] for s in detail['samples']]) == (['j1'], ['j2'])
    assert {r['job_id'] for r in detail['items'][0]['sample_refs']} == {'j2'}
    assert {k: detail['items'][0][k] for k in stats} == {k: created['items'][0][k] for k in stats}
    (row,) = valid(c.get(URL), 'BaselineSummaryPage')['items']
    assert (row['included_samples'], row['deleted_sample_jobs']) == (1, 1)
    assert c.delete('/api/jobs/j2', params=dict(detach_baselines='true')).status_code == 204
    detail = valid(c.get(url), 'Baseline')
    assert (detail['samples'], detail['deleted_sample_jobs'], detail['items'][0]['sample_refs']) == ([], ['j1', 'j2'], [])
    assert {k: detail['items'][0][k] for k in stats} == {k: created['items'][0][k] for k in stats}
    (cell,) = valid(c.post(url + '/compare', json=dict(executions=[dict(job_id='j3', execution_id='p1')])),
                    'BaselineComparison')['cells']
    assert cell['value'] == 200 and cell['reason'] is None


def test_delete_removes_an_unused_baseline_and_refuses_one_in_use(prepared):
    """-471: an unused baseline goes with its sample rows; the training analysis stays. An analysis that chose it or
    a module default refuses with 409 BASELINE_IN_USE and one reason each; nothing changes."""
    c, runtime, _ = prepared
    kept, wrong = (valid(c.post(URL, json=request()), 'Baseline', 201) for _ in range(2))
    response = c.delete(URL + '/' + wrong['baseline_id'])
    assert response.status_code == 204 and response.headers['cache-control'] == 'no-store'
    error(c.get(URL + '/' + wrong['baseline_id']), 404, 'RESOURCE_NOT_FOUND')
    error(c.delete(URL + '/' + wrong['baseline_id']), 404, 'RESOURCE_NOT_FOUND')
    assert [r['baseline_id'] for r in valid(c.get(URL), 'BaselineSummaryPage')['items']] == [kept['baseline_id']]
    with runtime.database.reader() as u:
        assert u.scalar('SELECT count(*) FROM baseline_execution WHERE baseline_id=?', (wrong['baseline_id'],)) == 0
        assert u.scalar("SELECT count(*) FROM analysis_job WHERE job_id='j1'") == 1
    settings, tag = runtime.settings.get()
    data = settings.model_dump(mode='json'); data['modules'][0]['default_baselines'] = [kept['baseline_id']]
    data['modules'][0]['default_profile_version'] = 'synthetic-v1'
    assert c.put('/api/settings', headers={'If-Match': tag}, json=data).status_code == 200
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET config_json=json_set(config_json,'$.baselines',json(?))",
        (encode_json([dict(recipe='R1', process_type='PROC', baseline_id=kept['baseline_id'])]),)))
    response = c.delete(URL + '/' + kept['baseline_id'])
    error(response, 409, 'BASELINE_IN_USE')
    assert [d['field'] for d in response.json()['error']['details']] == ['analysis_job', 'modules']
    assert '1건' in response.json()['error']['details'][0]['reason']
    assert valid(c.get(URL + '/' + kept['baseline_id']), 'Baseline') == kept


def test_new_version_does_not_change_settings_or_job_snapshot(prepared):
    c, runtime, _ = prepared
    old = valid(c.post(URL, json=request()), 'Baseline', 201)
    settings, tag = runtime.settings.get()
    data = settings.model_dump(mode='json'); data['modules'][0]['default_baselines'] = [old['baseline_id']]
    data['modules'][0]['default_profile_version'] = 'synthetic-v1'
    assert c.put('/api/settings', headers={'If-Match': tag}, json=data).status_code == 200
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET config_json=json_set(config_json,'$.baselines',json(?))",
        (encode_json([dict(recipe='R1', process_type='PROC', baseline_id=old['baseline_id'])]),)))
    valid(c.post(URL, json=request()), 'Baseline', 201)
    assert runtime.settings.get()[0].modules[0].default_baselines == [old['baseline_id']]
    with runtime.database.reader() as u:
        assert json.loads(u.scalar('SELECT config_json FROM analysis_job'))['baselines'][0]['baseline_id'] == old['baseline_id']


def test_compare_returns_value_sigma_and_reasons_per_execution_and_item(prepared):
    """-82: cells in reference order x item order; σ=0, missing items and scope errors are never 0 deviations."""
    c, runtime, _ = prepared
    def save(u):
        run(u, 'p2', ordinal=2, start='2026-10-06T18:00:01', end='2026-10-06T18:00:01.300')   # 300 ms
        step = event(u, kind='step_run', process_type='PROC', ts='2026-10-06T18:00:01.010', attrs={'step_name': 'Etch'})
        edge = event(u, owner='p2', kind='info', ts='2026-10-06T18:00:01.060')
        u.execute('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,step_no,start_event_id,pairing_status,metrics_json)
            VALUES ('j1','s2','p2','step',1,1,?,'boundary_only',?)''', (step, encode_json({'boundary_event_id': edge})))
        u.execute("UPDATE parsed_event SET execution_id='s2' WHERE event_id=?", (step,))
        run(u, 'p3', ordinal=3, start='2026-10-06T18:00:02', end='2026-10-06T18:00:02.400')   # 400 ms
        run(u, 'p4', ordinal=4, start='2026-10-06T18:00:03', end='2026-10-06T18:00:03.050',
            attrs={'recipe': 'R2', 'lot': 'L1', 'wafer': 'w1', 'slot': '01'})
        u.execute("UPDATE parsed_event SET pm='Module1'")
    runtime.database.write(save)
    items = [dict(key='process', occurrence=1, kind='duration', unit='ms', range=dict(mode='mean_3sigma')),
             dict(key='step:1:Etch', occurrence=1, kind='duration', unit='ms', range=dict(mode='min_max'))]
    two = [dict(job_id='j1', execution_id=k, included=True, reason=None) for k in ('p1', 'p2')]
    base = valid(c.post(URL, json=request(samples=two, items=items)), 'Baseline', 201)  # 100, 300 -> μ 200, σ 100; Etch only in p2
    url = URL + '/' + base['baseline_id'] + '/compare'

    refs = [dict(job_id='j1', execution_id=k) for k in ('p3', 'p1')]
    got = valid(c.post(url, json=dict(executions=refs)), 'BaselineComparison')
    assert got['baseline_id'] == base['baseline_id'] and 'low_sample_count:process#1' in got['warnings']
    assert [(x['execution']['execution_id'], x['key'], x['value'], x['sigma'], x['reason']) for x in got['cells']] == [
        ('p3', 'process', 400.0, 2.0, None), ('p3', 'step:1:Etch', None, None, 'missing_item'),
        ('p1', 'process', 100.0, -1.0, None), ('p1', 'step:1:Etch', None, None, 'missing_item')]
    # -494: a cell names the lines its value was read from (start and end of the process); an unobserved item has none
    with runtime.database.reader() as u:
        starts = {r['execution_id']: r['start_event_id'] for r in u.fetchall(
            "SELECT execution_id,start_event_id FROM execution WHERE job_id='j1' AND execution_id IN ('p1','p3')")}
    process = [x for x in got['cells'] if x['key'] == 'process']
    assert all(len(x['event_ids']) == 2 and x['event_ids'][0] == starts[x['execution']['execution_id']] for x in process)
    assert all(x['event_ids'] == [] for x in got['cells'] if x['reason'] == 'missing_item')

    single = valid(c.post(URL, json=request(items=items[:1])), 'Baseline', 201)  # p1 only: σ=0
    got = valid(c.post(URL + '/' + single['baseline_id'] + '/compare', json=dict(executions=refs[:1])), 'BaselineComparison')
    assert [(x['key'], x['value'], x['sigma'], x['reason']) for x in got['cells']] == [('process', 400.0, None, 'zero_stddev')]

    error(c.post(url, json=dict(executions=[refs[0], refs[0]])), 422, 'VALIDATION_ERROR')
    error(c.post(url, json=dict(executions=[])), 422, 'VALIDATION_ERROR')
    error(c.post(url, json=dict(executions=[dict(job_id='j1', execution_id=f'x{i}') for i in range(201)])), 422, 'VALIDATION_ERROR')
    error(c.post(url, json=dict(executions=[dict(job_id='j1', execution_id='p4')])), 409, 'BASELINE_SCOPE_MISMATCH')
    error(c.post(url, json=dict(executions=[dict(job_id='j1', execution_id='nope')])), 409, 'BASELINE_SAMPLE_INVALID')
    error(c.post(URL + '/missing/compare', json=dict(executions=refs)), 404, 'RESOURCE_NOT_FOUND')


def test_compare_modules_groups_picked_processes_and_rejects_bad_groups(prepared, monkeypatch):
    """-83/-279: groups of picked processes (any jobs); only paired SUCCESS ones enter the means; scope, duplicates,
    unknown processes and groups with nothing usable refused."""
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    seed(runtime, day, job='j3', status='failed')
    def save(u):
        run(u, 'p2', ordinal=2, start='2026-10-06T18:00:01', end='2026-10-06T18:00:01.300')            # j1: 100, 300
        run(u, 'p3', ordinal=3, start='2026-10-06T18:00:02', end='2026-10-06T18:00:02.900', end_status='ABORTED')  # not counted
        run(u, 'q1', job='j2', start='2026-10-06T19:00:00', end='2026-10-06T19:00:00.220')            # j2: 220
        run(u, 'q2', job='j2', ordinal=2, start='2026-10-06T19:00:01', end='2026-10-06T19:00:01.050',
            attrs={'recipe': 'R2', 'lot': 'L1', 'wafer': 'w1', 'slot': '01'})                           # other recipe
        u.execute("UPDATE parsed_event SET pm='Module1'")
    runtime.database.write(save)
    url = '/api/comparisons/modules'
    group = lambda *refs: dict(executions=[dict(job_id=r.split(':')[0], execution_id=r.split(':')[1]) for r in refs])
    compare = lambda *groups: c.post(url, json=dict(groups=list(groups), reference='first'))
    cells = lambda got: [(x['group_index'], x['sample_count'], x['mean_ms'], x['delta_ms'], x['delta_percent'], x['band'])
                         for x in got['cells'] if x['key'] == 'process']

    # The day's whole R1 PROC set (the FE default) gives the former per-day result; the aborted p3 is picked but not used
    got = valid(compare(group('j1:p1', 'j1:p2', 'j1:p3'), group('j2:q1')), 'ModuleComparison')
    assert cells(got) == [(0, 2, 200.0, 0.0, 0.0, 'none'), (1, 1, 220.0, 20.0, 10.0, 'red')]
    assert (got['recipe'], got['process_type'], got['top_items']) == ('R1', 'PROC', [{'key': 'process', 'occurrence': 1}])
    assert got['groups'] == [dict(selected_count=3, used_count=2), dict(selected_count=1, used_count=1)]
    # Only the picked processes count, and one group may span jobs (days)
    assert cells(valid(compare(group('j1:p1'), group('j2:q1')), 'ModuleComparison'))[1][2:5] == (220.0, 120.0, 120.0)
    assert [x[2] for x in cells(valid(compare(group('j1:p1', 'j2:q1'), group('j1:p2')), 'ModuleComparison'))] == [160.0, 300.0]

    error(compare(group('j1:p1')), 422, 'VALIDATION_ERROR')                                           # one group
    error(compare(*[group(f'j1:p{i}') for i in range(7)]), 422, 'VALIDATION_ERROR')                    # seven groups
    error(compare(group('j1:p1'), group('j1:p1', 'j2:q1')), 422, 'VALIDATION_ERROR')                   # picked twice
    error(compare(group('j1:p1'), group(*[f'j2:x{i}' for i in range(501)])), 422, 'VALIDATION_ERROR')  # over 500
    error(compare(group('j1:p1'), dict(executions=[])), 422, 'VALIDATION_ERROR')
    error(compare(group('j1:p1'), group('j2:q2')), 409, 'BASELINE_SCOPE_MISMATCH')                    # R1 vs R2
    error(compare(group('j1:p1'), group('j1:p3')), 409, 'BASELINE_SAMPLE_INVALID')                    # nothing usable
    error(compare(group('j1:p1'), group('j1:nope')), 409, 'BASELINE_SAMPLE_INVALID')                  # not a process
    error(compare(group('j1:p1'), group('j3:p1')), 409, 'BASELINE_SAMPLE_INVALID')                    # failed job
    error(compare(group('j1:p1'), group('nope:p1')), 404, 'RESOURCE_NOT_FOUND')

    # One event budget across all jobs, and only the picked processes are read (j1 p1+p2: 4 lines, j2 q1: 2)
    import api.baseline_service as service
    monkeypatch.setattr(service, 'MAX_EVENTS', 5)
    error(compare(group('j1:p1', 'j1:p2'), group('j2:q1')), 503, 'QUERY_BUDGET_EXCEEDED')
    monkeypatch.setattr(service, 'MAX_EVENTS', 6)
    assert compare(group('j1:p1', 'j1:p2'), group('j2:q1')).status_code == 200


def test_patch_rows_compare_per_process_values():
    """-280: 2 processes before, 4 after. 3 -> 6 is the same rate (1.5 each); 2 -> 5 rises.
    -298: each type has its own value and change; a type missing on one side has none (POST logs not given)."""
    from api.baseline_service import patch_rows
    rows = patch_rows({('a',): 3, ('b',): 2, ('c',): 1}, {('a',): 6, ('b',): 5, ('d',): 4},
                      dict(process=2, proc=1, post=1), dict(process=4, proc=3, post=0))
    assert [(k, v['before'], v['after'], v['before_per_process'], v['after_per_process'], v['change']) for k, v in rows] == [
        (('d',), 0, 4, 0.0, 1.0, 'added'), (('c',), 1, 0, 0.5, 0.0, 'removed'),
        (('b',), 2, 5, 1.0, 1.25, 'increased'), (('a',), 3, 6, 1.5, 1.5, 'same')]
    by_key = dict(rows)
    assert [(by_key[k]['before_per_proc'], by_key[k]['after_per_proc'], by_key[k]['change_per_proc']) for k in (('a',), ('b',))] == [
        (3.0, 2.0, 'decreased'), (2.0, 5 / 3, 'decreased')]                  # per PROC: 3 -> 2, 2 -> 1.67
    assert {(v['before_per_post'], v['after_per_post'], v['change_per_post']) for v in by_key.values()} == {
        (3.0, None, None), (2.0, None, None), (1.0, None, None), (0.0, None, None)}  # no POST after: no value


def warn(unit, job, ts):
    key = event(unit, job=job, ts=ts)
    unit.execute("UPDATE parsed_event SET level='WARN',level_source='log',pm='Module1',submodule='sub1',message='slow pump 7' WHERE job_id=? AND event_id=?",
                 (job, key))
    return key


def alarm_file(unit, job):
    """The executor's observed alarm coverage: an alarm file read to its end without partial/unparsed lines."""
    unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime,read_offset,line_count,parse_stats_json)
        VALUES (?,'a','alarm','20261006/alarm.log','alarm',10,0,10,1,?)''', (job, encode_json({'state': 'parsed', 'stats': {'ok': 1, 'partial': 0, 'unparsed': 0}, 'error': None})))


def candidate(unit, job, incident_id, trigger, metrics, execution_id=None):
    unit.execute('INSERT INTO incident(job_id,incident_id,execution_id,candidate_type,metrics_json) VALUES (?,?,?,?,?)',
                 (job, incident_id, execution_id, 'error', encode_json(metrics)))
    unit.execute("INSERT INTO incident_evidence(job_id,incident_id,event_id,role) VALUES (?,?,?,'trigger')", (job, incident_id, trigger))


def test_compare_patches_counts_only_inside_the_picked_processes(prepared):
    """-307: Steps and counts both use only the picked processes. A WARN/ERROR line or a candidate counts when its time
    is inside a picked Run~End (both ends); between processes, in a process not picked or without a time it is not
    compared. Per-process values divide by the picked processes; *_seen is how many of them had the key."""
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    seed(runtime, day, job='j4')
    def save(u):
        run(u, 'p2', ordinal=2, start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')
        run(u, 'p3', ordinal=3, start='2026-10-06T11:00:00', end='2026-10-06T11:30:00')
        run(u, 'q1', job='j2', start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')
        run(u, 'q2', job='j2', ordinal=2, start='2026-10-06T11:00:00', end='2026-10-06T11:30:00')
        run(u, 'r1', job='j4', start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')
        u.execute("UPDATE parsed_event SET pm='Module1'")
        for job, ts in (('j1', '2026-10-06T10:00:00'),                               # on p2's Run
                        ('j1', '2026-10-06T10:45:00'), ('j1', None),                  # between processes, no time
                        ('j1', '2026-10-06T11:10:00'),                               # inside p3
                        ('j2', '2026-10-06T10:30:00'), ('j2', '2026-10-06T10:31:00'),  # on q1's End, after it
                        ('j2', '2026-10-06T11:05:00'), ('j2', '2026-10-06T11:06:00'),  # inside q2 twice
                        ('j4', '2026-10-06T10:10:00')):                              # inside r1
            warn(u, job, ts)
        candidate(u, 'j2', 'g', warn(u, 'j2', '2026-10-06T11:20:00'), {'rule_id': 'error', 'selection': {'repeat_count': 4}})
        candidate(u, 'j2', 'out', warn(u, 'j2', '2026-10-06T12:00:00'), {'rule_id': 'error'})
        for job in ('j1', 'j2', 'j4'):
            alarm_file(u, job)
    runtime.database.write(save)
    url = '/api/comparisons/patches'
    side = lambda *refs: dict(executions=[dict(job_id=r.split(':')[0], execution_id=r.split(':')[1]) for r in refs])
    compare = lambda before, after: c.post(url, json=dict(before=before, after=after))
    sizes = lambda got: tuple(got[k] for k in ('before_processes', 'after_processes', 'before_jobs', 'after_jobs',
                                               'before_day_processes', 'after_day_processes'))
    rows = lambda got, name: [(x['before'], x['after'], x['before_seen'], x['after_seen'], x['before_per_process'],
                               x['after_per_process'], x['change']) for x in got[name]]

    got = valid(compare(side('j1:p2'), side('j2:q1', 'j2:q2')), 'PatchComparison')
    assert (sizes(got), got['warnings']) == ((1, 2, 1, 1, 3, 2), [])
    assert rows(got, 'events') == [(1, 4, 1, 2, 1.0, 2.0, 'increased')]        # q2: two lines + the candidate's trigger
    assert rows(got, 'incidents') == [(0, 4, 0, 1, 0.0, 2.0, 'added')]          # 'g' (repeat 4) inside q2; 'out' is not
    assert {x['key']: (x['before_count'], x['after_count']) for x in got['steps']} == {'process': (1, 2)}
    # Several days on one side add up; the same count over as many processes is the same
    got = valid(compare(side('j1:p2', 'j1:p3'), side('j2:q1', 'j4:r1')), 'PatchComparison')
    assert (sizes(got), rows(got, 'events')) == ((2, 2, 1, 2, 3, 3), [(2, 2, 2, 2, 1.0, 1.0, 'same')])
    # The same day on both sides would cancel out
    error(compare(side('j1:p2'), side('j1:p3')), 422, 'VALIDATION_ERROR')


def test_compare_patches_warns_unobserved_alarms_and_splits_proc_post(prepared):
    """-298 (DATA review of -280). 1) A day without observed alarms warns instead of adding zero alarms. 2) PROC and
    POST have their own values, over the picked processes of that type (-307). The next day's lines the job also
    stores are outside the picked processes, so the old observation_end cut is not needed."""
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    def save(u):
        run(u, 's1', ordinal=2, process_type='POST', start='2026-10-06T19:00:00', end='2026-10-06T19:30:00')
        run(u, 'q1', job='j2', start='2026-10-06T19:00:00', end='2026-10-06T19:30:00')
        u.execute("UPDATE parsed_event SET pm='Module1'")
        for ts in ('2026-10-06T18:00:00.100000', '2026-10-06T19:10:00', '2026-10-06T19:20:00',  # p1 End ('.1'), s1 twice
                   '2026-10-07T19:10:00'):                                                     # the next day: outside
            warn(u, 'j1', ts)
        warn(u, 'j2', '2026-10-06T19:05:00')
        alarm_file(u, 'j1')
    runtime.database.write(save)
    compare = lambda: valid(c.post('/api/comparisons/patches', json=dict(
        before=dict(executions=[dict(job_id='j1', execution_id='p1'), dict(job_id='j1', execution_id='s1')]),
        after=dict(executions=[dict(job_id='j2', execution_id='q1')]))), 'PatchComparison')
    got = compare()
    assert [(x['before'], x['after'], x['before_seen'], x['after_seen']) for x in got['events']] == [(3, 1, 2, 1)]
    assert got['warnings'] == ['alarm_unobserved:after']                         # j2 read no alarm file
    sizes = tuple(got[k] for k in ('before_day_processes', 'before_day_procs', 'before_day_posts',
                                   'after_day_processes', 'after_day_procs', 'after_day_posts'))
    assert sizes == (2, 1, 1, 1, 1, 0)
    row = got['events'][0]
    assert (row['before_per_process'], row['after_per_process'], row['change']) == (1.5, 1.0, 'decreased')
    assert (row['before_per_proc'], row['after_per_proc'], row['change_per_proc']) == (3.0, 1.0, 'decreased')
    assert (row['before_per_post'], row['after_per_post'], row['change_per_post']) == (3.0, None, None)
    # ALARM_UNAVAILABLE accepted (allow_alarm_unavailable) while some alarm file was read: still unobserved
    def accepted(u):
        alarm_file(u, 'j2')
        u.execute("UPDATE analysis_job SET error_json=? WHERE job_id='j1'", (encode_json({'issues': [
            {'stage': 'parsing', 'source_root': 'alarm', 'code': 'ALARM_UNAVAILABLE', 'message': 'm'}]}),))
    runtime.database.write(accepted)
    assert compare()['warnings'] == ['alarm_unobserved:before']


def test_compare_patches_counts_alarms_only_inside_the_picked_processes(prepared):
    """-307: an alarm counts when its ACT is inside a picked process (Run~End, both ends included). Between processes
    or inside a process that is not picked it is not compared; per-process values divide by the picked processes."""
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    def save(u):
        run(u, 'p2', ordinal=2, start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')
        run(u, 'p3', ordinal=3, start='2026-10-06T11:00:00', end='2026-10-06T11:30:00')
        run(u, 'q1', job='j2', start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')
        for job, ts, alarm_id in (('j1', '2026-10-06T10:00:00', '0164034'),    # on p2's Run
                                  ('j1', '2026-10-06T10:45:00', '0164034'),    # between processes
                                  ('j1', '2026-10-06T11:10:00', '0164034'),    # inside p3
                                  ('j2', '2026-10-06T10:30:00', '0164034'),    # on q1's End
                                  ('j2', '2026-10-06T10:10:00', '0160697'),    # inside q1
                                  ('j2', '2026-10-06T12:00:00', '0160722')):   # after q1
            candidate(u, job, f'{job} {ts}', event(u, job=job, ts=ts, kind='alarm_act', attrs={'alarm_id': alarm_id}),
                      {'rule_id': 'alarm'})
        u.execute("UPDATE parsed_event SET pm='Module1'")
        for job in ('j1', 'j2'):
            alarm_file(u, job)
    runtime.database.write(save)
    compare = lambda *before: valid(c.post('/api/comparisons/patches', json=dict(
        before=dict(executions=[dict(job_id='j1', execution_id=x) for x in before]),
        after=dict(executions=[dict(job_id='j2', execution_id='q1')]))), 'PatchComparison')
    alarms = lambda got: sorted((x['alarm_id'], x['before'], x['after'], x['before_seen'], x['before_per_process'], x['change'])
                                for x in got['alarms'])
    got = compare('p2')
    assert got['before_day_processes'] == 3                                          # p1 (seed), p2, p3
    assert alarms(got) == [('160697', 0, 1, 0, 0.0, 'added'), ('164034', 1, 1, 1, 1.0, 'same')]
    assert alarms(compare('p2', 'p3')) == [('160697', 0, 1, 0, 0.0, 'added'), ('164034', 2, 1, 2, 1.0, 'same')]


def test_compare_names_alarms_and_lines_never_seen_in_the_baseline_samples(prepared):
    """-545: inside the compared processes (the -307 rule), an alarm id or WARN/ERROR template that no included sample
    process of the baseline had is new; one the samples also had is not, whatever the count. Excluded samples are not
    normal. Each row opens its earliest line. Unobserved alarms and deleted sample analyses warn."""
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    found = {}
    def save(u):
        run(u, 'p2', ordinal=2, start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')   # samples
        run(u, 'p3', ordinal=3, start='2026-10-06T11:00:00', end='2026-10-06T11:30:00')
        run(u, 'q1', job='j2', start='2026-10-06T10:00:00', end='2026-10-06T10:30:00')     # compared
        run(u, 'q2', job='j2', ordinal=2, start='2026-10-06T11:00:00', end='2026-10-06T11:30:00')
        alarm = lambda job, ts, alarm_id, **attrs: candidate(u, job, f'{job} {ts}', event(u, job=job, ts=ts, kind='alarm_act',
                                                             attrs={'alarm_id': alarm_id, **attrs}), {'rule_id': 'alarm'})
        warn(u, 'j1', '2026-10-06T10:05:00')                                    # 'slow pump 7' in a sample
        alarm('j1', '2026-10-06T11:05:00', '0164034')
        stuck = warn(u, 'j1', '2026-10-06T18:00:00.050')                         # only in the excluded p1
        warn(u, 'j2', '2026-10-06T10:05:00')                                    # same template: not new
        found['valve'] = warn(u, 'j2', '2026-10-06T11:20:00')
        later = warn(u, 'j2', '2026-10-06T11:25:00')
        warn(u, 'j2', '2026-10-06T10:45:00')                                    # between processes: not compared
        for job, key in (('j1', stuck), ('j2', found['valve']), ('j2', later)):  # event ids repeat across jobs
            u.execute("UPDATE parsed_event SET message='valve stuck 3' WHERE job_id=? AND event_id=?", (job, key))
        alarm('j2', '2026-10-06T10:10:00', '0164034')                           # the samples had it
        alarm('j2', '2026-10-06T11:10:00', '0160697')
        alarm('j2', '2026-10-06T10:20:00', '0160697', severity='2', alarm_message=' V_ITK Hardware Interlock ')  # the earliest ACT
        alarm('j2', '2026-10-06T12:00:00', '0160722')                           # after q2: not compared
        u.execute("UPDATE parsed_event SET pm='Module1'")
        found['act'] = u.scalar("SELECT event_id FROM parsed_event WHERE job_id='j2' AND ts='2026-10-06T10:20:00'")
        for job in ('j1', 'j2'):
            alarm_file(u, job)
    runtime.database.write(save)
    samples = [dict(job_id='j1', execution_id='p1', included=False, reason='abnormal'),
               *(dict(job_id='j1', execution_id=k, included=True, reason=None) for k in ('p2', 'p3'))]
    url = URL + '/' + valid(c.post(URL, json=request(samples=samples)), 'Baseline', 201)['baseline_id'] + '/compare'
    compare = lambda: valid(c.post(url, json=dict(executions=[dict(job_id='j2', execution_id=k) for k in ('q1', 'q2')])),
                            'BaselineComparison')
    got = compare()
    assert (got['baseline_processes'], got['warnings']) == (2, ['low_sample_count:process#1'])  # the baseline's own
    assert got['new_alarms'] == [dict(pm='Module1', alarm_id='160697', count=2, processes=2, job_id='j2', event_id=found['act'], execution_id='q1',
                                      severity='2', message='V_ITK Hardware Interlock')]  # the earliest ACT's, as written
    assert got['new_events'] == [dict(pm='Module1', submodule='sub1', level='WARN', template='valve stuck <*>',
                                      count=2, processes=1, job_id='j2', event_id=found['valve'], execution_id='q2')]
    runtime.database.write(lambda u: u.execute("DELETE FROM log_file WHERE job_id='j1' AND log_type='alarm'"))
    assert compare()['warnings'][1:] == ['alarm_unobserved:baseline']
    assert c.delete('/api/jobs/j1', params=dict(detach_baselines='true')).status_code == 204
    got = compare()
    assert (got['baseline_processes'], got['new_alarms'], got['new_events']) == (0, [], [])
    assert got['warnings'][1:] == ['samples_deleted:1', 'samples_unavailable']


def test_compare_patches_refuses_bad_picks(prepared):
    c, runtime, day = prepared
    seed(runtime, day, job='j2')
    seed(runtime, day, job='j3', status='failed')
    runtime.database.write(lambda u: run(u, 'q1', job='j2', start='2026-10-06T18:00:00', end='2026-10-06T18:00:00.200'))
    url = '/api/comparisons/patches'
    side = lambda *refs: dict(executions=[dict(job_id=r.split(':')[0], execution_id=r.split(':')[1]) for r in refs])
    compare = lambda before, after: c.post(url, json=dict(before=before, after=after))
    error(compare(side('j1:p1'), side('j1:p1')), 422, 'VALIDATION_ERROR')                          # picked on both sides
    error(compare(side('j1:p1', 'j1:p1'), side('j2:q1')), 422, 'VALIDATION_ERROR')                 # picked twice
    error(compare(side('j1:p1'), dict(executions=[])), 422, 'VALIDATION_ERROR')
    error(compare(side('j1:p1'), side(*[f'j2:x{i}' for i in range(501)])), 422, 'VALIDATION_ERROR')
    error(c.post(url, json=dict(before_job_id='j1', after_job_id='j2')), 422, 'VALIDATION_ERROR')   # the per-day form is gone
    error(compare(side('j1:p1'), side('j3:p1')), 409, 'BASELINE_SAMPLE_INVALID')                    # failed job
    error(compare(side('j1:p1'), side('j2:nope')), 409, 'BASELINE_SAMPLE_INVALID')                  # not a process
    error(compare(side('j1:p1'), side('nope:p1')), 404, 'RESOURCE_NOT_FOUND')
    runtime.database.write(lambda u: u.execute("UPDATE analysis_job SET module_id='other' WHERE job_id='j2'"))
    error(compare(side('j1:p1'), side('j2:q1')), 409, 'BASELINE_SCOPE_MISMATCH')
