"""Default executor (-84): actual catalog -> DATA -> SQLite -> BE 2 -> stored rows -> read APIs."""
import asyncio
import json

import pytest

from api.job_executor import path_id, run_job
from parsing.profile import ParsingProfile
from test_file_pipeline import started, write
from test_generator_labels import SCENARIOS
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
    observed = ('2026-10-06T00:00:00', '2026-10-07T00:00:00.120') if mode == 'full' else (None, None)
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


def test_selected_baselines_are_reported_as_not_compared(ready):
    _, _, site, _ = ready
    day_inputs(site)
    client, runtime, _, key, ctx = started(ready, allow_alarm_unavailable=True)
    config = json.loads(rows(runtime)[0]['config_json'])
    config['baselines'] = [{'recipe': 'R1', 'process_type': 'PROC', 'baseline_id': 'b1'}]
    runtime.database.write(lambda u: u.execute('UPDATE analysis_job SET config_json=? WHERE job_id=?',
                                                (json.dumps(config), key)))
    call(client, run_job, ctx)
    issues = json.loads(rows(runtime)[0]['error_json'])['issues']
    assert 'BASELINE_NOT_COMPARED' in {i['code'] for i in issues}
    assert runtime.jobs.repository.get(key).status == 'completed'


def unescape(value):
    return value.replace('%2F', '/').replace('%25', '%')


# S0 (outside processes) · S1 (abort link) · RS2 (log cut) by default; the rest in backend-slow (CI_PIPELINE.md)
FAST = ('S0', 'S1', 'RS2')


@pytest.mark.parametrize('scenario', [s if s in FAST else pytest.param(s, marks=pytest.mark.slow) for s in SCENARIOS])
def test_synthetic_day_flows_into_the_read_apis(running, tmp_path, scenario):
    """-183 e2e: dummy_etch profile + generator day -> admission -> executor -> SQLite -> every result API.

    The stored rows equal the same files analyzed in memory (nothing lost between DATA and the read APIs),
    and the incidents meet the scenario's ground truth.
    """
    from api.settings_models import RootConfig
    from parsing.catalog import list_dates
    from test_generator_labels import PROFILE, generate
    from test_incidents import analyze_run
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
    assert (job.status, job.has_issues) == ('completed', False), rows(runtime)[0]['error_json']
    pages = {}
    for path in ('executions', 'incidents', 'summary'):
        response = client.get(f'/api/jobs/{key}/{path}', params=None if path == 'summary' else {'limit': 500})
        assert response.status_code == 200, (path, response.text)
        pages[path] = response.json()
    assert pages['incidents']['page']['next_cursor'] is None

    events, hierarchy, expected = analyze_run(run)
    assert {r['execution_id'] for r in rows(runtime, 'execution')} == {path_id(x.execution_id) for x in hierarchy.executions}
    assert {i['incident_id'] for i in pages['incidents']['items']} == {path_id(i.incident_id) for i in expected}

    truth = json.loads((run / 'ground_truth.json').read_text(encoding='utf-8'))
    found = [runtime.incidents.detail(key, i['incident_id']).incident for i in pages['incidents']['items']]
    rule = {r: [i for i in found if i.metrics['rule_id'] == r] for r in {i.metrics['rule_id'] for i in found}}
    targets = [(t['submodule'], t['function']) for t in truth['investigation_targets']]

    def named(execution_id):
        line = events[unescape(execution_id).split(':', 1)[1]]
        return line.submodule, line.function

    assert len(rule.get('error', [])) == len(truth['recovered_error_ids'])
    if truth['expected_process_status'] == 'ABORTED':
        (aborted,) = rule['process_aborted']
        if scenario == 'RS1':  # no direct error: only the interlock alarm, linked by time
            (link,) = aborted.metrics['alarm_links']
            assert link['link'] == 'time_only' and 'VALUE_INTERLOCK' in link['incident_id']
        elif scenario == 'RS0':  # the process names its caller; the PHY function under it aborts on its own
            caller = (truth['anomaly_details']['caller'], targets[0][1])
            assert [named(x) for x in aborted.metrics['linked_execution_ids']] == [caller]
            assert [named(i.execution_id) for i in rule['function_aborted']] == targets
        else:
            assert [named(x) for x in aborted.metrics['linked_execution_ids']] == targets
    elif truth['expected_process_status'] == 'INTERRUPTED':  # RS2: the log stops inside the target function
        assert targets[0] in {named(i.execution_id) for i in rule['missing_end']}
    else:  # S0 recovered errors only; S3 repeat and S4 parameter shift have no BE 2 rule yet (-186)
        assert 'process_aborted' not in rule
    process = next(x for x in pages['executions']['items'] if x['execution_type'] == 'process')
    response = client.get(f'/api/jobs/{key}/timeline', params={'execution_id': process['execution_id']})
    assert response.status_code == 200, response.text
    # IDs are one path segment. TestClient decodes paths twice (uvicorn once), so details go through the services.
    incident = pages['incidents']['items'][0]['incident_id']
    assert '/' not in process['execution_id'] + incident
    assert runtime.executions.detail(key, process['execution_id']).execution_id == process['execution_id']
    assert runtime.incidents.detail(key, incident)
