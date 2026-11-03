"""Real loopback HTTP -> DATA -> BE 2 -> SQLite -> incident/evidence pipeline.

Only settings and an approved synthetic profile are setup fixtures. No candidate,
execution, event or AI row is injected. The AI adapter is a local test vocabulary,
not a production model/tokenizer or a quality evaluation.
"""
import asyncio
import json
import secrets
import socket
import threading
import time
from urllib.parse import quote

import httpx
import pytest
import uvicorn

from api import LocalConfig, create_app
from api import job_executor
from api.evidence_provider import EvidenceAnalysisProvider, EvidenceProviderConfig
from parsing.profile import ParsingProfile
from test_evidence_pipeline import ModelAdapter
from test_profiles_api import profile


def wait_for(client, path, terminal=('completed', 'failed', 'cancelled')):
    until = time.monotonic() + 60
    while time.monotonic() < until:
        response = client.get(path)
        assert response.status_code == 200, response.text
        value = response.json()
        if value['status'] in terminal:
            return value
        time.sleep(.02)
    pytest.fail('Synthetic analysis did not reach a terminal state')


@pytest.fixture
def live(tmp_path, monkeypatch):
    captures = {}
    original = job_executor.analyze_job
    def capture(ctx, *args):
        result = original(ctx, *args)
        captures[ctx.job_id] = result[3]  # Actual -77 output, without recalculating it.
        return result
    monkeypatch.setattr(job_executor, 'analyze_job', capture)
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path / 'results')
    app = create_app(config, job_executor=job_executor.run_job)
    listener = socket.socket(); listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level='warning', lifespan='on', loop='asyncio'))
    errors = []
    def serve():
        try:
            asyncio.run(server.serve(sockets=[listener]))
        except BaseException as exc:
            errors.append(exc)
    thread = threading.Thread(target=serve, daemon=True); thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started and not errors and time.monotonic() < until:
            time.sleep(.01)
        assert server.started and not errors, errors
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False, timeout=20,
                          headers={'X-Sherlog-Session': config.session_token}) as client:
            yield client, app.state.runtime, captures, tmp_path
    finally:
        server.should_exit = True
        thread.join(15)
        listener.close()
        assert not thread.is_alive() and not errors, errors


def inputs(live, *, failed=False, alarm='observed', broken_module=False):
    client, runtime, _, root = live
    site, alarms = root / 'site', root / 'alarms'
    folder = site / '20261006' / 'PM1'; folder.mkdir(parents=True)
    alarms.mkdir()
    def write(path, lines):
        path.write_text(''.join(f'[2026-10-06 {clock}][PM6] {message}\n' for clock, message in lines), encoding='utf-8')
    lines = [('10:00:00.000', 'PROC RUN')]
    if failed:
        lines += [('10:00:00.500', 'WARN preceding'), ('10:00:01.000', 'ERR synthetic fault')]
    lines += [('10:00:03.000', 'PROC END ' + ('ABORTED' if failed else 'SUCCESS'))]
    write(folder / 'proc_10.log', lines)
    write(folder / 'sub_10.log', [('10:00:01.100', 'OK detail')])
    if broken_module:
        (folder / 'sub_10.log').write_bytes(b'\xff')  # DATA preserves a decode-error/unparsed record.
    if alarm in ('observed', 'silent', 'partial'):
        write(alarms / '20261006.log', [('10:00:01.200', 'ACT 0004101 warning'),
                                       ('10:00:02.300', 'CLR 0004101 warning')] if failed and alarm != 'silent' else
                                      [('10:00:01.200', 'OK idle')])
        if alarm == 'partial':
            with (alarms / '20261006.log').open('ab') as stream:
                stream.write(b'unfinished last line')
    elif alarm == 'failed':
        (alarms / '20261006.log').write_bytes(b'\xff')  # Unfinished last line: read_offset < size.
    elif alarm == 'unparsed':
        (alarms / '20261006.log').write_bytes(b'\xff\n')  # Full read, no interpretable alarm record.
    elif alarm == 'partial_parse':
        (alarms / '20261006.log').write_text('[invalid-ts][PM6] ACT 0004101 warning\n', encoding='utf-8')
    module = register_module(client, site, alarms)
    approved = synthetic_profile()
    runtime.database.write(lambda unit: runtime.profiles.repository.insert(unit, approved))
    return module


def register_module(client, site, alarms):
    settings = client.get('/api/settings')
    data = settings.json()
    data.update(modules=[dict(module_id=None, equipment_id='EQ1', pm='Module1', aliases=['PM6'],
        root=dict(path_template=str(site / '{날짜}' / 'PM1'), source_type='SYNTHETIC', masking_scope='synthetic'),
        default_profile_version=None, default_baselines=[])],
        alarm_roots={'EQ1': dict(path_template=str(alarms / '{날짜}.log'), source_type='SYNTHETIC', masking_scope='synthetic')})
    response = client.put('/api/settings', json=data, headers={'If-Match': settings.headers['etag']})
    assert response.status_code == 200, response.text
    return response.json()['modules'][0]['module_id']


def synthetic_profile():
    value = profile(); value['status'] = 'approved'
    for kind in value['log_types']:
        name = kind['log_type']
        kind.update(encodings=['utf-8'],
            file_patterns=[r'^(?P<submodule>proc|sub)_(?P<hour>\d{2})[.]log$' if name == 'submodule' else
                           r'^sequence_(?P<hour>\d{2})[.]log$' if name == 'sequence' else r'^\d{8}[.]log$'],
            header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\] ', ts_format='%Y-%m-%d %H:%M:%S.%f'))
        if name == 'submodule':
            kind.update(process_file_patterns=[r'^proc_(?P<hour>\d{2})[.]log$'], process_type_map={'PROC': 'PROC'})
            kind['rules'] += [dict(id='run', regex=r'^(?P<submodule>PROC) RUN$', template='PROC RUN', event_type='process_run'),
                dict(id='end', regex=r'^(?P<submodule>PROC) END (?P<status>SUCCESS|ABORTED)$', template='PROC END <*>', event_type='process_end'),
                dict(id='err', regex=r'^ERR (?P<error>.+)$', template='ERR <*>', event_type='error', level='ERROR'),
                dict(id='warn', regex=r'^WARN (?P<warning>.+)$', template='WARN <*>', event_type='info', level='WARN')]
        if name == 'alarm':
            kind['rules'] += [dict(id=action.lower(), regex=rf'^{action} (?P<alarm_id>\d+) (?P<alarm_message>.+)$',
                                  template=action + ' <*> <*>', event_type=event)
                              for action, event in [('ACT', 'alarm_act'), ('CLR', 'alarm_clr')]]
    return ParsingProfile.model_validate(value)


def submit(client, module, *, allow_alarm=True):
    return client.post('/api/jobs', json={
        'module_id': module, 'target_date': '20261006', 'profile_version': 'synthetic-v1',
        'mode': 'full', 'allow_alarm_unavailable': allow_alarm,
    })


def analyze(live, module):
    client, _, _, _ = live
    response = submit(client, module)
    assert response.status_code == 202, response.text
    key = response.json()['job_id']
    value = wait_for(client, '/api/jobs/' + key)
    assert value['status'] == 'completed', value
    return key


def checked_candidates(live, job):
    client, runtime, captures, root = live
    response = client.get(f'/api/jobs/{job}/incidents')
    assert response.status_code == 200, response.text
    page = response.json()
    candidates = {job_executor.path_id(i.incident_id): i for i in captures[job]}
    assert {r['incident_id'] for r in page['items']} == set(candidates)
    with runtime.database.reader() as unit:
        stored = unit.fetchall('SELECT * FROM incident WHERE job_id=?', (job,))
    assert len(stored) == len(candidates)
    for summary in page['items']:
        key = summary['incident_id']; expected = candidates[key]
        # One URL encoding, exactly as a real HTTP client/bridge uses it.
        response = client.get(f'/api/jobs/{job}/incidents/{quote(key, safe="")}')
        assert response.status_code == 200, response.text
        detail = response.json()
        assert detail['incident']['metrics']['items'] == expected.metrics['items']
        assert detail['incident']['metrics']['rule_id'] == expected.metrics['rule_id']
        assert summary['classification'] is None and detail['latest_analysis_id'] is None
        assert {(v['record']['event']['event_id'], v['role']) for v in detail['evidence']} == set(expected.evidence)
        for item in detail['evidence']:
            record = item['record']; event = record['event']
            assert record['job_id'] == job
            row = client.get(f'/api/jobs/{job}/event', params={'event_id': event['event_id']})
            assert row.status_code == 200 and row.json()['record'] == record
            source = client.get(f'/api/jobs/{job}/source', params={'event_id': event['event_id'], 'before': 0, 'after': 0})
            assert source.status_code == 200, source.text
            line = source.json()['lines'][0]
            assert line['line_no'] == event['line_no'] and line['is_target']
            base = root / ('alarms' if event['source_root'] == 'alarm' else 'site')
            original = (base / event['source_file']).read_text(encoding='utf-8').splitlines()[event['line_no'] - 1]
            assert line['text'] == original
            if event['ts'] is not None:
                assert event['ts'] in original.replace(' ', 'T', 1)
            else:
                assert event['parse_status'] in ('partial', 'unparsed')
    return page


def test_aborted_and_alarm_candidates_reach_real_http_and_ai_evidence(live):
    module = inputs(live, failed=True)
    job = analyze(live, module)
    page = checked_candidates(live, job)
    assert {v['candidate_type'] for v in page['items']} == {'error', 'alarm'}
    assert len(page['items']) == 2
    client, runtime, _, _ = live
    first = client.get(f'/api/jobs/{job}/incidents', params={'limit': 1}).json()
    second = client.get(f'/api/jobs/{job}/incidents', params={'limit': 1, 'cursor': first['page']['next_cursor']}).json()
    back = client.get(f'/api/jobs/{job}/incidents', params={'limit': 1, 'cursor': second['page']['previous_cursor']}).json()
    assert first['items'] + second['items'] == page['items'] and back['items'] == first['items']
    model = ModelAdapter()
    runtime.analyses.provider = EvidenceAnalysisProvider(EvidenceProviderConfig(model='synthetic-vocabulary',
        prompt_version='test-v1', tokenizer_version='character-test-v1', review_version='synthetic-review-v1',
        system_prompt='PRIVATE_SYNTHETIC_PROMPT'), model)
    settings = client.get('/api/settings'); data = settings.json(); data['defaults']['ai_enabled'] = True
    assert client.put('/api/settings', json=data, headers={'If-Match': settings.headers['etag']}).status_code == 200
    incident = next(v['incident_id'] for v in page['items'] if v['candidate_type'] == 'error')
    path = f'/api/jobs/{job}/incidents/{quote(incident, safe="")}'
    detail = client.get(path).json()
    response = client.post(path + '/analyses', json={'purpose': 'selection'})
    assert response.status_code == 202, response.text
    result = wait_for(client, response.headers['location'])
    assert result['status'] == 'completed', result
    packet = json.loads(model.sent[1][1]['content'])
    assert (packet['job_id'], packet['incident_id']) == (job, incident)
    assert packet['metrics'] == detail['incident']['metrics']
    ordered = lambda values: sorted(values, key=lambda v: (v['record']['event']['event_id'], v['role']))
    assert ordered(packet['included_raw']) == ordered(detail['evidence'])
    assert all(v['job_id'] == job for v in packet['visible_event_ids'])
    assert result['validation']['citations'] == result['validation']['numbers'] == 'passed'
    assert 'PRIVATE_SYNTHETIC_PROMPT' not in json.dumps(result)


@pytest.mark.parametrize('alarm,broken', [('observed', False), ('missing', False), ('failed', False), ('observed', True)])
def test_zero_candidates_preserves_observation_and_partial_failure(live, alarm, broken):
    job = analyze(live, inputs(live, alarm=alarm, broken_module=broken))
    page = checked_candidates(live, job)
    assert page['items'] == []
    roots = {v['source_root']: v for v in page['coverage']}
    assert (roots['alarm']['state'] == 'observed') == (alarm == 'observed')
    assert (roots['Module1']['state'] == 'partial') == broken
    value = live[0].get('/api/jobs/' + job + '/summary').json()['job']
    issues = value['issues'] + [issue for root in page['coverage'] for issue in root['issues']]
    assert bool(issues) == (alarm != 'observed' or broken)


@pytest.mark.parametrize('alarm,value,reason', [('silent', 0, None), ('failed', None, 'alarm_not_observed'),
                                             ('missing', None, 'alarm_not_observed'),
                                             ('partial', None, 'alarm_not_observed'),
                                             ('partial_parse', None, 'alarm_not_observed'),
                                             ('unparsed', None, 'alarm_not_observed')])
def test_alarm_zero_and_unobserved_are_distinct_in_error_metrics(live, alarm, value, reason):
    job = analyze(live, inputs(live, failed=True, alarm=alarm))
    page = checked_candidates(live, job)
    assert len(page['items']) == (2 if alarm in ('partial', 'partial_parse') else 1)
    key = quote(next(v['incident_id'] for v in page['items'] if v['candidate_type'] == 'error'), safe='')
    detail = live[0].get(f'/api/jobs/{job}/incidents/{key}').json()
    metric = next(v for v in detail['incident']['metrics']['items'] if v['metric_key'] == 'alarm.window_count')
    assert metric['value'] == value and metric['null_reason'] == reason


def test_other_job_cannot_retrieve_or_analyze_the_first_jobs_incident(live):
    module = inputs(live, failed=True)
    first = analyze(live, module)
    page = checked_candidates(live, first)
    key = next(v['incident_id'] for v in page['items'] if v['candidate_type'] == 'error')
    client, runtime, _, root = live
    # A second real analysis of different content at the same source path.
    (root / 'site/20261006/PM1/proc_10.log').write_text(
        '[2026-10-06 10:00:00.000][PM6] PROC RUN\n'
        '[2026-10-06 10:00:03.000][PM6] PROC END SUCCESS\n', encoding='utf-8')
    (root / 'alarms/20261006.log').write_text('[2026-10-06 10:00:01.000][PM6] OK idle\n', encoding='utf-8')
    second = analyze(live, module)
    assert second != first and checked_candidates(live, second)['items'] == []
    path = f'/api/jobs/{second}/incidents/{quote(key, safe="")}'
    assert client.get(path).status_code == 404
    assert client.post(path + '/analyses', json={'purpose': 'selection'}).status_code == 404
    with runtime.analyses.budget.snapshot() as unit:
        context = runtime.analyses.repository.context(unit, first, key, 'selection', 1000)
    assert context.job_id == first and all(v.record.job_id == first for v in context.evidence)
    assert context.metrics['rule_id'] == 'process_aborted'
