"""Default executor (-84): actual catalog -> DATA -> SQLite -> BE 2 -> stored rows -> read APIs."""
import asyncio
import json

import pytest

from api.job_executor import run_job
from parsing.profile import ParsingProfile
from test_file_pipeline import started, write
from test_jobs_api import call, rows
from test_profiles_api import profile, running  # noqa: F401  pytest fixture

FILES = {'sequence': r'^sequence_(?P<hour>\d{2})[.]log$', 'submodule': r'^(?P<submodule>proc|sub)_(?P<hour>\d{2})[.]log$',
         'alarm': r'^\d{8}[.]log$'}


@pytest.fixture
def ready(running, tmp_path):
    """Like dummy_etch: process lines live in submodule-type process files (proc_HH), not sequence."""
    client, runtime, _ = running
    site = tmp_path / 'site'
    (site / '20261006' / 'PM1').mkdir(parents=True)
    settings, tag = runtime.settings.get()
    settings.modules[0].root.path_template = str(site / '{날짜}' / 'PM1')
    runtime.settings.replace(settings, tag)
    value = profile()
    value['status'] = 'approved'
    for kind in value['log_types']:
        kind.update(file_patterns=[FILES[kind['log_type']]],
                    header={'regex': r'^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\] ', 'ts_format': '%Y-%m-%d %H:%M:%S.%f'})
        if kind['log_type'] == 'submodule':
            kind.update(process_file_patterns=[r'^(?P<submodule>proc)_(?P<hour>\d{2})[.]log$'], process_type_map={'PROC': 'PROC'})
            kind['rules'] += [
                dict(id='run', regex=r'^(?P<submodule>PROC) RUN$', template='PROC RUN', event_type='process_run'),
                dict(id='end', regex=r'^(?P<submodule>PROC) END (?P<status>SUCCESS)$', template='PROC END <*>',
                     event_type='process_end')]
    parsed = ParsingProfile.model_validate(value)
    runtime.database.write(lambda u: runtime.profiles.repository.insert(u, parsed))
    return client, runtime, site, parsed


def day_inputs(site):
    # A has no End (next Run closes it), B crosses midnight, C is the next day's first Run (out of scope).
    write(site, '20261006', 'proc_22.log', [('22:00:00.000', 'PROC RUN'), ('22:00:01.000', 'OK a')])
    write(site, '20261006', 'proc_23.log', [('23:59:00.120', 'PROC RUN'), ('23:59:01.000', 'OK first')])
    write(site, '20261007', 'proc_00.log', [('00:00:00.120', 'PROC END SUCCESS'), ('00:00:05.000', 'PROC RUN'),
                                                ('00:00:06.000', 'OK next')])
    write(site, '20261006', 'sub_23.log', [('23:59:02.000', 'OK detail')])
    write(site, '20261007', 'sub_00.log', [('00:00:01.000', 'OK detail'), ('00:30:00.000', 'OK late')])


def owners(runtime):
    return {r['event_id'].rsplit('/', 1)[1]: r['execution_id'] for r in rows(runtime, 'parsed_event')}


@pytest.mark.parametrize('mode', ['full', 'process_index'])
def test_target_day_processes_are_stored_and_the_job_completes(ready, mode):
    _, _, site, _ = ready
    day_inputs(site)
    options = {'mode': mode} if mode == 'process_index' else {'allow_alarm_unavailable': True}
    client, runtime, _, key, ctx = started(ready, **options)
    call(client, run_job, ctx)

    job = runtime.jobs.repository.get(key)
    assert (job.status, job.progress, job.has_issues) == ('completed', 100, mode == 'full')  # full: no alarm files
    config = json.loads(rows(runtime)[0]['config_json'])
    observed = ('2026-10-06T22:00:00.000', '2026-10-07T00:00:00.120') if mode == 'full' else (None, None)
    assert (config['observation_start'], config['observation_end']) == observed

    executions = {r['start_event_id'].rsplit('/', 1)[1]: r for r in rows(runtime, 'execution')}
    assert {k: r['pairing_status'] for k, r in executions.items()} == {
        'proc_22.log:1': 'missing_end', 'proc_23.log:1': 'paired'}  # C is not stored
    a, b = executions['proc_22.log:1']['execution_id'], executions['proc_23.log:1']['execution_id']
    owner = owners(runtime)
    assert owner['proc_00.log:1'] == b and owner['proc_00.log:2'] is None
    if mode == 'full':  # process_index stores process lines only
        assert owner['proc_22.log:2'] == a
    incidents = rows(runtime, 'incident')
    assert [(i['execution_id'], json.loads(i['metrics_json'])['rule_id']) for i in incidents] == [(a, 'missing_end')]
    assert rows(runtime, 'incident_evidence')

    for path in (f'/api/jobs/{key}/executions', f'/api/jobs/{key}/incidents'):
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert len(response.json()['items']) == (2 if path.endswith('executions') else 1)


def test_unknown_selected_baseline_is_not_silently_ignored(ready):
    from api.errors import ApiError
    _, _, site, _ = ready
    day_inputs(site)
    client, runtime, _, key, ctx = started(ready, allow_alarm_unavailable=True)
    config = json.loads(rows(runtime)[0]['config_json'])
    config['baselines'] = [{'recipe': 'R1', 'process_type': 'PROC', 'baseline_id': 'b1'}]
    runtime.database.write(lambda u: u.execute('UPDATE analysis_job SET config_json=? WHERE job_id=?',
                                                (json.dumps(config), key)))
    with pytest.raises(ApiError) as raised:
        call(client, run_job, ctx)
    assert raised.value.code == 'BASELINE_SCOPE_MISMATCH'
    issues = json.loads(rows(runtime)[0]['error_json'])['issues']
    assert 'BASELINE_NOT_COMPARED' in {i['code'] for i in issues}
    assert 'BASELINE_ATTACHMENT_FAILED' in {i['code'] for i in issues}
    assert runtime.jobs.repository.get(key).status != 'completed'


@pytest.mark.parametrize('scenario', ['S1', 'S5', 'RS1'])
def test_synthetic_day_flows_into_the_read_apis(running, tmp_path, scenario):
    """dummy_etch profile + generator day (functions, aborts, alarms) -> executor -> every result API reads it."""
    from api.settings_models import RootConfig
    from parsing.catalog import list_dates
    from test_generator_labels import PROFILE, generate
    from test_jobs_api import create

    client, runtime, _ = running
    run = generate(scenario, 1, 42, tmp_path / 'gen', 0.15, 0.05)[0]
    settings, tag = runtime.settings.get()
    module = settings.modules[0]
    module.root.path_template = str(run / 'logs' / '{날짜}')
    settings.alarm_roots = {module.equipment_id: RootConfig(path_template=str(run / 'alarm' / '{날짜}.log'),
                                                            source_type='SYNTHETIC', masking_scope='synthetic')}
    runtime.settings.replace(settings, tag)
    approved = PROFILE.model_copy(update={'status': 'approved'})
    runtime.database.write(lambda u: runtime.profiles.repository.insert(u, approved))
    target = list_dates(module.root.path_template)[0]
    runtime.jobs.executor = run_job  # what __main__ injects: admission dispatches it
    response = create(client, target_date=target, profile_version=approved.version_id)
    assert response.status_code == 202, response.text
    key = response.json()['job_id']
    call(client, asyncio.wait_for, runtime.jobs.tasks[key], 120)

    job = runtime.jobs.repository.get(key)
    assert job.status == 'completed', rows(runtime)[0]['error_json']
    assert rows(runtime, 'execution') and rows(runtime, 'incident')
    pages = {}
    for path in ('executions', 'incidents', 'summary'):
        response = client.get(f'/api/jobs/{key}/{path}')
        assert response.status_code == 200, (path, response.text)
        pages[path] = response.json()
    process = next(x for x in pages['executions']['items'] if x['execution_type'] == 'process')
    response = client.get(f'/api/jobs/{key}/timeline', params={'execution_id': process['execution_id']})
    assert response.status_code == 200, response.text
    # IDs are one path segment. TestClient decodes paths twice (uvicorn once), so details go through the services.
    incident = pages['incidents']['items'][0]['incident_id']
    assert '/' not in process['execution_id'] + incident
    assert runtime.executions.detail(key, process['execution_id']).execution_id == process['execution_id']
    assert runtime.incidents.detail(key, incident)
