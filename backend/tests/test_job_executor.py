"""Default executor (-84): actual catalog -> DATA -> SQLite -> BE 2 -> stored rows -> read APIs."""
import asyncio
import json
import threading

import pytest

from analysis.incidents import group_repeats
from api.job_executor import path_id, run_job
from parsing.profile import ParsingProfile
from test_file_pipeline import started, write
from test_generator_labels import SCENARIOS
from test_jobs_api import call, cancel, create, get, rows, until
from test_profiles_api import MODULE, profile, running  # noqa: F401  pytest fixture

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


def test_progress_tracks_committed_files_and_result_batches_before_terminal_success(ready):
    from api.event_ingest import BatchLimits
    _,_,site,_=ready;day_inputs(site)
    client,runtime,_,key,ctx=started(ready,allow_alarm_unavailable=True)
    observed=[];advance=ctx.advance
    async def record(status,stage,progress):
        await advance(status,stage,progress)
        job=runtime.jobs.repository.get(key)
        observed.append((status,stage,progress,job.files_done,len(rows(runtime,'execution'))))
    ctx.advance=record
    call(client,run_job,ctx,limits=BatchLimits(max_rows=1))
    assert any(0<progress<30 and files>0 for _,_,progress,files,_ in observed)
    assert any(30<progress<=50 and files>0 for _,_,progress,files,_ in observed)
    assert any(stage=='saving' and 80<progress<100 and count>0 for _,stage,progress,_,count in observed)
    assert [p for _,_,p,_,_ in observed]==sorted(p for _,_,p,_,_ in observed)
    assert all(progress<100 for _,_,progress,_,_ in observed)
    assert runtime.jobs.repository.get(key).status=='completed' and runtime.jobs.repository.get(key).progress==100


@pytest.mark.parametrize('cancel_first',[False,True])
def test_three_real_analyses_overlap_and_keep_results_and_source_evidence_separate(ready,monkeypatch,cancel_first):
    """Real DATA children and BE calculations, gated only to prove execution overlap."""
    from api import job_executor
    client,runtime,site,_=ready
    for date in ('20261006','20261007','20261008'):
        write(site,date,'proc_10.log',[('10:00:00.000','PROC RUN'),('10:00:01.000','PROC END SUCCESS')])
        write(site,date,'sub_10.log',[('10:00:00.500','OK detail')])
    entered=set();guard=threading.Lock();release=threading.Event()
    analyze=job_executor.analyze_job
    def held(ctx,*args,**kwargs):
        with guard:entered.add(ctx.job_id)
        assert release.wait(20),'parallel analyses did not reach the calculation stage'
        return analyze(ctx,*args,**kwargs)
    monkeypatch.setattr(job_executor,'analyze_job',held)
    runtime.jobs.executor=run_job
    keys=[]
    try:
        for date in ('20261006','20261007','20261008'):
            response=create(client,target_date=date,allow_alarm_unavailable=True)
            assert response.status_code==202,response.text
            keys.append(response.json()['job_id'])
        until(lambda:len(entered)==3)
        assert entered==set(keys)
        assert all(get(client,key).json()['status']=='analyzing' for key in keys)
        assert len(runtime.jobs.tasks)==3
        assert {row['job_id'] for row in rows(runtime,'parsed_event')}==set(keys)
        if cancel_first:
            assert cancel(client,keys[0]).status_code==202
            assert all(get(client,key).json()['status']=='analyzing' for key in keys[1:])
    finally:release.set()
    completed=keys[1:] if cancel_first else keys
    until(lambda:all(get(client,key).json()['status']=='completed' for key in completed))
    until(lambda:not runtime.jobs.tasks)
    if cancel_first:assert get(client,keys[0]).json()['status']=='cancelled'
    with runtime.database.reader() as unit:
        assert not unit.fetchall('PRAGMA foreign_key_check')
        for key,date in zip(keys,('20261006','20261007','20261008')):
            if cancel_first and key==keys[0]:continue
            executions=unit.fetchall('SELECT * FROM execution WHERE job_id=?',(key,))
            assert len(executions)==1 and executions[0]['pairing_status']=='paired'
            evidence=unit.fetchone('SELECT f.source_file,e.ts,e.event_id FROM execution x '
                'JOIN parsed_event e ON e.job_id=x.job_id AND e.event_id=x.start_event_id '
                'JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id WHERE x.job_id=?',(key,))
            assert evidence['source_file']==f'{date}/PM1/proc_10.log'
            assert evidence['ts']==f'{date[:4]}-{date[4:6]}-{date[6:]}T10:00:00.000'
            assert evidence['event_id']==f'Module1/{date}/PM1/proc_10.log:1'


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


def test_every_file_and_line_of_the_day_is_stored_or_reported(ready):
    """-231: disk -> catalog -> log_file -> stats -> parsed_event lose nothing without a recorded reason.

    Every target-day file has a log_file row (an unknown name fails as UNKNOWN_LOG_TYPE with an issue). Every physical
    line of a read file is ok/partial/unparsed/continued/blank and every counted event is a stored row. A next-day file
    that was not read starts after the observation end, and lines after the end stay stored (only executions anchored
    there are left to the next day's job).
    """
    from collections import Counter

    _, _, site, _ = ready
    day_inputs(site)
    day = site / '20261006' / 'PM1'
    (day / 'sub_05.log').write_bytes(b'[2026-10-06 05:00:00.000][PM6] OK a\r\n\r\n \t\r\n' + b'\0' * 8 + b' \r\n'
                                     b'[2026-10-06 05:00:01.000][PM6] stray\r\n[2026-10-06 05:00:02.000][PM6] OK tail')
    (day / 'sub_05_1.log').write_bytes(b'[2026-10-06 05:30:00.000][PM6] OK split\n')  # size-split name: no file rule
    write(site, '20261007', 'sub_01.log', [('01:00:00.000', 'OK tomorrow')])
    client, runtime, _, _, ctx = started(ready, allow_alarm_unavailable=True)
    call(client, run_job, ctx)

    job = rows(runtime)[0]
    end = json.loads(job['config_json'])['observation_end']
    files = {r['source_file']: r for r in rows(runtime, 'log_file')}
    events = rows(runtime, 'parsed_event')
    stored = Counter(r['file_id'] for r in events)
    assert {f'20261006/PM1/{p.name}' for p in day.iterdir()} <= files.keys()
    unread = [p.name for p in (site / '20261007' / 'PM1').iterdir() if f'20261007/PM1/{p.name}' not in files]
    assert unread == ['sub_01.log'] and f'2026-10-07T{unread[0][-6:-4]}:00:00' > end
    for name, r in files.items():
        meta = json.loads(r['parse_stats_json'])
        if r['log_type'] is None:
            assert (name, meta['state'], meta['error'], stored[r['file_id']]) == ('20261006/PM1/sub_05_1.log', 'failed', 'UNKNOWN_LOG_TYPE', 0)
            continue
        data, s = (site / name).read_bytes(), meta['stats']
        assert (meta['state'], r['size_bytes'], r['line_count'], r['read_offset']) == (
            'parsed', len(data), data.count(b'\n'), data.rfind(b'\n') + 1), name
        assert s['ok'] + s['partial'] + s['unparsed'] + s['continued'] + s['blank'] == data.count(b'\n') + (not data.endswith(b'\n')), name
        assert stored[r['file_id']] == s['ok'] + s['partial'] + s['unparsed'], name
    assert json.loads(files['20261006/PM1/sub_05.log']['parse_stats_json'])['stats']['blank'] == 2
    assert {'UNKNOWN_FILES', 'UNKNOWN_LOG_TYPE'} <= {i['code'] for i in json.loads(job['error_json'])['issues']}
    late = {r['event_id'] for r in events if r['ts'] and r['ts'] > end}
    assert late and not late & {r['start_event_id'] for r in rows(runtime, 'execution')}


def generated(running, tmp_path, scenario):
    """Point the module (and its equipment alarm root) at one generator day with the approved dummy_etch profile."""
    from api.settings_models import RootConfig
    from test_generator_labels import PROFILE, generate

    _, runtime, _ = running
    run = generate(scenario, 1, 42, tmp_path / 'gen', 0.15, 0.05)[0]
    settings, tag = runtime.settings.get()
    module = settings.modules[0]
    module.root.path_template = str(run / 'logs' / '{날짜}')
    settings.alarm_roots = {module.equipment_id: RootConfig(path_template=str(run / 'alarm' / '{날짜}.log'),
                                                            source_type='SYNTHETIC', masking_scope='synthetic')}
    runtime.settings.replace(settings, tag)
    def save(unit):  # a second generated day reuses the same approved profile
        if not unit.scalar('SELECT 1 FROM parsing_profile WHERE profile_version=?', (PROFILE.version_id,)):
            runtime.profiles.repository.insert(unit, PROFILE.model_copy(update={'status': 'approved'}))
    runtime.database.write(save)
    return run


def submit(client, runtime, **values):
    """Admit a full job for the generated day through the real route (what __main__ injects runs it) and wait."""
    from parsing.catalog import list_dates
    from test_generator_labels import PROFILE
    from test_jobs_api import create

    settings, _ = runtime.settings.get()
    runtime.jobs.executor = run_job
    response = create(client, target_date=list_dates(settings.modules[0].root.path_template)[0],
                      profile_version=PROFILE.version_id, **values)
    assert response.status_code == 202, response.text
    key = response.json()['job_id']
    call(client, asyncio.wait_for, runtime.jobs.tasks[key], 120)
    return key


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
    from test_incidents import analyze_run

    client, runtime, _ = running
    run = generated(running, tmp_path, scenario)
    key = submit(client, runtime)

    job = runtime.jobs.repository.get(key)
    assert (job.status, job.has_issues) == ('completed', False), rows(runtime)[0]['error_json']
    pages = {}
    for path in ('executions', 'incidents', 'summary'):
        response = client.get(f'/api/jobs/{key}/{path}', params=None if path == 'summary' else {'limit': 500})
        assert response.status_code == 200, (path, response.text)
        pages[path] = response.json()
    assert pages['incidents']['page']['next_cursor'] is None

    events, hierarchy, expected = analyze_run(run)
    expected = group_repeats(expected)  # what the executor stores after the range cut (-181)
    assert {r['execution_id'] for r in rows(runtime, 'execution')} == {path_id(x.execution_id) for x in hierarchy.executions}
    assert {i['incident_id'] for i in pages['incidents']['items']} == {path_id(i.incident_id) for i in expected}

    truth = json.loads((run / 'ground_truth.json').read_text(encoding='utf-8'))
    found = [runtime.incidents.detail(key, i['incident_id']).incident for i in pages['incidents']['items']]
    rule = {r: [i for i in found if i.metrics['rule_id'] == r] for r in {i.metrics['rule_id'] for i in found}}
    targets = [(t['submodule'], t['function']) for t in truth['investigation_targets']]

    def named(execution_id):
        line = events[unescape(execution_id).split(':', 1)[1]]
        return line.submodule, line.function

    assert sum(i.metrics['selection']['repeat_count'] for i in rule.get('error', [])) == len(truth['recovered_error_ids'])
    if truth['expected_process_status'] == 'ABORTED':
        (aborted,) = rule['process_aborted']
        if scenario == 'RS1':  # no direct error: only the interlock alarm, linked by time
            (link,) = aborted.metrics['alarm_links']
            assert link['link'] == 'time_only' and 'VALUE_INTERLOCK' in link['incident_id']
        elif scenario == 'RS0':  # the process names its caller; -337 also takes the PHY function its Step waited for
            caller = (truth['anomaly_details']['caller'], targets[0][1])
            assert [named(x) for x in aborted.metrics['linked_execution_ids']] == [caller, *targets]
            assert 'function_aborted' not in rule
        else:
            assert [named(x) for x in aborted.metrics['linked_execution_ids']] == targets
    elif truth['expected_process_status'] == 'INTERRUPTED':  # RS2: the log stops inside the target function
        assert targets[0] in {named(i.execution_id) for i in rule['missing_end']}
    else:  # S0 recovered errors only; S3 repeat and S4 parameter shift have no BE 2 rule yet (-186)
        assert 'process_aborted' not in rule
    process = next(x for x in pages['executions']['items'] if x['execution_type'] == 'process')
    response = client.get(f'/api/jobs/{key}/timeline', params={'execution_id': process['execution_id']})
    assert response.status_code == 200, response.text
    if truth['expected_process_status'] == 'ABORTED' and scenario != 'RS1':
        # -337: the Step's functions are children now, so the aborted process timeline holds the target's lines
        response = client.get(f'/api/jobs/{key}/timeline', params={'execution_id': aborted.execution_id, 'limit': 500})
        assert response.status_code == 200, response.text
        assert targets[0][0] in {item['event']['submodule'] for item in response.json()['items']}
    # IDs are one path segment. TestClient decodes paths twice (uvicorn once), so details go through the services.
    incident = pages['incidents']['items'][0]['incident_id']
    assert '/' not in process['execution_id'] + incident
    assert runtime.executions.detail(key, process['execution_id']).execution_id == process['execution_id']
    assert runtime.incidents.detail(key, incident)


def stored_lines(runtime, key):
    """(source_root, source_file, line_no) -> the stored row in the generator label's shape."""
    from test_generator_labels import FIELDS

    files = {r['file_id']: r for r in rows(runtime, 'log_file') if r['job_id'] == key}
    stored = {}
    for r in rows(runtime, 'parsed_event'):
        if r['job_id'] == key:
            file = files[r['file_id']]
            stored[(file['source_root'], file['source_file'], int(r['event_id'].rsplit(':', 1)[1]))] = {
                **{name: r[name] for name in FIELDS if name not in ('log_type', 'args')}, 'log_type': file['log_type'],
                'args': json.loads(r['args_json']), 'parse_status': r['parse_status'],
                'params': [{k: p[k] for k in ('name', 'value', 'unit')} for p in json.loads(r['params_json'])]}
    return stored


def differences(stored, labels):
    from test_generator_labels import FIELDS

    assert len(stored) == len(labels)  # no line lost or added on the way to SQLite
    # -173: the second line of a split message (noise N1) has no header and must stay unparsed
    return [(label['source_file'], label['line_no'], {k: (got[k], label[k]) for k in label if k in got and got[k] != label[k]})
            for label in labels
            for got in [stored[(label['source_root'], label['source_file'], label['line_no'])]]
            if (got['parse_status'] != 'unparsed' if label.get('noise') == 'N1' else
                got['parse_status'] != 'ok' or any(got[k] != label[k] for k in (*FIELDS, 'params')))]


@pytest.mark.parametrize('scenario', [s if s in FAST else pytest.param(s, marks=pytest.mark.slow) for s in SCENARIOS])
def test_stored_events_match_generator_labels(running, tmp_path, scenario):
    """-209: every generated line reaches parsed_event through the executor unchanged.

    test_generator_labels checks the same labels against the engine in memory; this checks what the executor stored.
    """
    client, runtime, _ = running
    run = generated(running, tmp_path, scenario)
    key = submit(client, runtime)
    labels = [json.loads(line) for line in (run / 'labels.jsonl').read_text(encoding='utf-8').splitlines()]
    wrong = differences(stored_lines(runtime, key), labels)
    assert not wrong, f'{scenario}: {len(wrong)} lines differ, e.g. {wrong[:3]}'


def test_synthetic_site_pm_lines_match_labels(running, tmp_path):
    """-209: the multi-PM site (folder PM1 vs log name Module1, its own alarm root with PM1 lines, PROC across midnight).

    Only one PM and one day are analyzed, so only the labels of the files the job read are compared. Every file of
    the target day and its alarm file must be among them.
    """
    import sys

    from api.settings_models import RootConfig
    from test_generator_labels import PROFILE, REPO

    sys.path.insert(0, str(REPO / 'log_generator'))
    from generate_site import generate_site

    client, runtime, _ = running
    out = tmp_path / 'site'
    generate_site(out, pms=2, days=2)
    settings, tag = runtime.settings.get()
    module = settings.modules[0]
    module.root.path_template = str(out / '{날짜}' / 'PM1')
    module.aliases = ['PM1']  # alarm lines name the PM by its folder name
    settings.alarm_roots = {module.equipment_id: RootConfig(path_template=str(out / 'Module1_alarm' / '{날짜}.log'),
                                                            source_type='SYNTHETIC', masking_scope='synthetic')}
    runtime.settings.replace(settings, tag)
    runtime.database.write(lambda u: runtime.profiles.repository.insert(u, PROFILE.model_copy(update={'status': 'approved'})))
    key = submit(client, runtime)
    stored = stored_lines(runtime, key)
    read = {(root, file) for root, file, _ in stored}
    day = min(file[:8] for _, file in read)
    roots = {'Module1': 'Module1', 'Module1_alarm': 'alarm'}  # label root -> job root
    labels = [{**label, 'source_root': roots[label['source_root']]}
              for line in (out / 'truth' / 'labels.jsonl').read_text(encoding='utf-8').splitlines()
              for label in [json.loads(line)] if label['source_root'] in roots]
    assert {(l['source_root'], l['source_file']) for l in labels
            if l['source_file'].startswith(day) and l['source_root'] == 'Module1'} <= read
    assert ('alarm', f'{day}.log') in read
    wrong = differences(stored, [l for l in labels if (l['source_root'], l['source_file']) in read])
    assert not wrong, f'{len(wrong)} lines differ, e.g. {wrong[:3]}'


@pytest.mark.parametrize('folder', ['dummy_logs_success', 'dummy_logs_error'])
def test_mentor_dummy_line_and_unparsed_counts_survive_the_executor(running, folder):
    """-209: the mentor dummy has no line labels, so each stored file must hold the engine's own line and status counts."""
    from collections import Counter

    from parsing.catalog import root_dir
    from parsing.engine import parse_file
    from test_generator_labels import PROFILE, REPO

    client, runtime, _ = running
    settings, tag = runtime.settings.get()
    template = str(REPO / 'dummy_logs' / folder / '{날짜}')
    settings.modules[0].root.path_template = template
    runtime.settings.replace(settings, tag)
    runtime.database.write(lambda u: runtime.profiles.repository.insert(u, PROFILE.model_copy(update={'status': 'approved'})))
    key = submit(client, runtime, allow_alarm_unavailable=True)  # the mentor dummy has no alarm file
    assert runtime.jobs.repository.get(key).status == 'completed', rows(runtime)[0]['error_json']
    files = [r for r in rows(runtime, 'log_file') if r['job_id'] == key]
    stored = Counter((r['file_id'], r['parse_status']) for r in rows(runtime, 'parsed_event') if r['job_id'] == key)
    by_type = {t.log_type: t for t in PROFILE.log_types}
    assert files and sum(stored.values())
    for file in files:
        events, _ = parse_file(root_dir(template) / file['source_file'], source_root=file['source_root'],
                               source_file=file['source_file'], log_profile=by_type[file['log_type']],
                               profile_version=PROFILE.version_id, pm=settings.modules[0].pm)
        want = Counter(e.parse_status.value for e in events)
        assert {s: stored[(file['file_id'], s)] for s in ('ok', 'partial', 'unparsed')} == {s: want[s] for s in ('ok', 'partial', 'unparsed')}, file['source_file']


def test_selected_baseline_turns_duration_deviations_into_incidents(running, tmp_path, monkeypatch):
    """-182: job 1 -> baseline from its clean PROC runs (real API) -> job 2 of the same day compares against it."""
    from decimal import Decimal

    from api.evidence_repository import applied_baseline, execution_scope

    client, runtime, _ = running
    generated(running, tmp_path, 'S0')
    first = submit(client, runtime)

    def processes(key):
        response = client.get(f'/api/jobs/{key}/executions', params={'execution_type': 'process', 'limit': 500})
        assert response.status_code == 200, response.text
        return [runtime.executions.detail(key, x['execution_id']) for x in response.json()['items']]

    flagged = {r['execution_id'] for r in rows(runtime, 'incident')}
    clean = [x for x in processes(first) if x.process_type == 'PROC' and x.end_status == 'SUCCESS'
             and x.attributes.recipe.state == 'confirmed' and x.execution_id not in flagged]
    recipe = max({x.attributes.recipe.value for x in clean}, key=[x.attributes.recipe.value for x in clean].count)
    samples = [x for x in clean if x.attributes.recipe.value == recipe]
    response = client.post('/api/normal-baselines', json=dict(
        profile_version=runtime.jobs.repository.get(first).profile_version, module_id=MODULE, recipe=recipe,
        process_type='PROC', samples=[dict(job_id=first, execution_id=x.execution_id, included=True, reason=None)
                                      for x in samples],
        items=[dict(key='process', occurrence=1, kind='duration', unit='ms', range=dict(mode='mean_3sigma'))]))
    assert response.status_code == 201, response.text
    baseline = response.json()
    mean = Decimal(str(baseline['items'][0]['mean']))

    second = submit(client, runtime, baselines=[dict(recipe=recipe, process_type='PROC', baseline_id=baseline['baseline_id'])])
    job = runtime.jobs.repository.get(second)
    assert (job.status, job.has_issues) == ('completed', False), rows(runtime)[-1]['error_json']

    every = processes(second)
    compared = [x for x in every if x.baseline_id]
    assert {x.execution_id for x in compared} == {x.execution_id for x in every if x.process_type == 'PROC'
                                                   and x.attributes.recipe.state == 'confirmed'
                                                   and x.attributes.recipe.value == recipe}
    assert {x.baseline_id for x in compared} == {baseline['baseline_id']}
    expected = {x.execution_id for x in compared
                if abs(Decimal(str(x.duration.value_ms)) - mean) / mean * 100 > Decimal(5)}
    assert expected  # 15% generator variation: some runs leave the 5% band
    response = client.get(f'/api/jobs/{second}/incidents', params={'limit': 500})
    found = [i for i in response.json()['items'] if i['candidate_type'] == 'duration']
    assert {i['execution_id'] for i in found} == expected

    detail = runtime.incidents.detail(second, found[0]['incident_id'])
    (item,) = detail.incident.metrics['items']
    process = next(x for x in compared if x.execution_id == found[0]['execution_id'])
    assert (detail.incident.metrics['rule_id'], detail.incident.metrics['baseline_id'], item['item_key']) == (
        'duration_deviation', baseline['baseline_id'], 'process')
    assert Decimal(str(item['value'])).quantize(Decimal('0.001')) == (
        (Decimal(str(process.duration.value_ms)) - mean) / mean * 100).quantize(Decimal('0.001'))
    roles = {e.record.event.event_id: e.role for e in detail.evidence}
    assert roles[process.start_event_id] == 'trigger' and roles[process.end_event_id] == 'boundary'

    with runtime.database.reader() as unit:  # what AI evidence (-85) resolves through execution.baseline_id
        job_row = unit.fetchone('SELECT * FROM analysis_job WHERE job_id=?', (second,))
        _, scope = execution_scope(unit, second, process.execution_id)
        applied = applied_baseline(unit, job_row, json.loads(job_row['config_json']), scope)
    assert applied.baseline_id == baseline['baseline_id']

    # -82 heatmap and -83 module comparison read the same stored rows (real executor metadata_refs)
    response = client.post(f"/api/normal-baselines/{baseline['baseline_id']}/compare",
                           json=dict(executions=[dict(job_id=second, execution_id=x.execution_id) for x in compared]))
    assert response.status_code == 200, response.text
    sigmas = {x['execution']['execution_id']: x['sigma'] for x in response.json()['cells']}
    assert set(sigmas) == {x.execution_id for x in compared} and all(v is not None for v in sigmas.values())
    # -279: the FE "whole day" default = every PROC of the recipe (listExecutions recipe filter), aborted ones included
    day = lambda job: [dict(job_id=job, execution_id=x.execution_id) for x in processes(job) if x.process_type == 'PROC'
                       and x.attributes.recipe.state == 'confirmed' and x.attributes.recipe.value == recipe]
    response = client.post('/api/comparisons/modules', json=dict(reference='first', groups=[
        dict(executions=day(job)) for job in (first, second)]))
    assert response.status_code == 200, response.text
    assert (response.json()['recipe'], [g['used_count'] for g in response.json()['groups']]) == (recipe, [len(samples)] * 2)
    cells = response.json()['cells']
    assert {x['sample_count'] for x in cells if x['key'] == 'process'} == {len(samples)}  # the same clean PROCs both days
    assert {x['delta_ms'] for x in cells if x['group_index'] == 1 and x['reason'] is None} == {0.0}

    # After a rules upgrade an older baseline is not compared (AI evidence would reject it), only reported
    monkeypatch.setattr('api.settings_service.SUPPORTED_RULES', frozenset({'rules-demo-v1', 'rules-next'}))
    settings, tag = runtime.settings.get()
    settings.defaults.rules_version = 'rules-next'
    runtime.settings.replace(settings, tag)
    third = submit(client, runtime, baselines=[dict(recipe=recipe, process_type='PROC', baseline_id=baseline['baseline_id'])])
    issues = json.loads(next(r for r in rows(runtime) if r['job_id'] == third)['error_json'])['issues']
    assert [i['code'] for i in issues] == ['BASELINE_RULES_MISMATCH']
    assert not any(x.baseline_id for x in processes(third))


def test_baseline_keeps_comparing_after_its_sample_analysis_is_deleted(running, tmp_path, monkeypatch):
    """-372: job 1 -> baseline from its clean PROCs -> job 1 deleted after the warning -> job 2 still compares;
    its deviation incidents and AI evidence report the deleted sample and carry no raw sample lines."""
    from api.evidence_repository import applied_baseline, execution_scope
    from api.toby_adapter import TobyStorageAdapter

    client, runtime, _ = running
    generated(running, tmp_path, 'S0')
    first = submit(client, runtime)
    flagged = {r['execution_id'] for r in rows(runtime, 'incident')}
    listed = client.get(f'/api/jobs/{first}/executions', params={'execution_type': 'process', 'limit': 500}).json()['items']
    clean = [x for x in (runtime.executions.detail(first, r['execution_id']) for r in listed)
             if x.process_type == 'PROC' and x.end_status == 'SUCCESS' and x.attributes.recipe.state == 'confirmed'
             and x.execution_id not in flagged]
    recipe = max({x.attributes.recipe.value for x in clean}, key=[x.attributes.recipe.value for x in clean].count)
    response = client.post('/api/normal-baselines', json=dict(
        profile_version=runtime.jobs.repository.get(first).profile_version, module_id=MODULE, recipe=recipe,
        process_type='PROC', samples=[dict(job_id=first, execution_id=x.execution_id, included=True, reason=None)
                                      for x in clean if x.attributes.recipe.value == recipe],
        items=[dict(key='process', occurrence=1, kind='duration', unit='ms', range=dict(mode='mean_3sigma'))]))
    assert response.status_code == 201, response.text
    baseline = response.json()
    refused = client.delete(f'/api/jobs/{first}')
    assert refused.status_code == 409 and json.loads(refused.json()['error']['details'][1]['reason'])['baseline_id'] == baseline['baseline_id']
    assert client.delete(f'/api/jobs/{first}', params={'detach_baselines': 'true'}).status_code == 204

    second = submit(client, runtime, baselines=[dict(recipe=recipe, process_type='PROC', baseline_id=baseline['baseline_id'])])
    assert runtime.jobs.repository.get(second).status == 'completed'
    found = [i for i in client.get(f'/api/jobs/{second}/incidents', params={'limit': 500}).json()['items']
             if i['candidate_type'] == 'duration']
    assert found  # 15% generator variation: some runs leave the 5% band
    incident = found[0]
    with runtime.database.reader() as unit:
        job_row = unit.fetchone('SELECT * FROM analysis_job WHERE job_id=?', (second,))
        _, scope = execution_scope(unit, second, incident['execution_id'])
        applied = applied_baseline(unit, job_row, json.loads(job_row['config_json']), scope)
    assert (applied.deleted_sample_jobs, applied.included_samples, applied.evidence) == ([first], [], [])
    assert applied.items[0].mean == baseline['items'][0]['mean'] and applied.items[0].sample_refs == []
    seen = {}  # Approved statistics survive; deleted training raw cannot be reconstructed.
    monkeypatch.setattr('api.toby_adapter.analyze_stored_incident', lambda *args, **values: seen.update(values))
    TobyStorageAdapter(runtime.database).analyze(second, incident['incident_id'])
    assert seen['baseline_id'] == baseline['baseline_id']
    assert seen['approved_baseline']['included_samples'] == []
    assert seen['approved_baseline']['deleted_sample_jobs'] == [first]
    assert seen['approved_baseline']['items'][0]['mean'] == baseline['items'][0]['mean']
    response = client.post(f"/api/normal-baselines/{baseline['baseline_id']}/compare",
                           json=dict(executions=[dict(job_id=second, execution_id=incident['execution_id'])]))
    assert response.status_code == 200 and response.json()['cells'][0]['sigma'] is not None


@pytest.mark.slow
def test_parameter_baseline_finds_the_shifted_sensor_in_the_target_process(running, tmp_path):
    """-186: S4 (submodule2 temp 34 -> 38 in the target process). Baseline = the day's other clean PROC windows."""
    from api.evidence_repository import applied_baseline, execution_scope

    client, runtime, _ = running
    run = generated(running, tmp_path, 'S4')
    truth = json.loads((run / 'ground_truth.json').read_text(encoding='utf-8'))
    labels = {x['generator_event_id']: x for x in map(json.loads, (run / 'labels.jsonl').read_text(encoding='utf-8').splitlines())
              if x['log_type'] != 'sequence'}  # one generator event can also be duplicated in sequence
    start = labels[truth['target_process_start_event_id']]
    target = path_id(f"process:{start['source_root']}/{start['source_file']}:{start['line_no']}")
    first = submit(client, runtime)

    response = client.get(f'/api/jobs/{first}/executions', params={'execution_type': 'process', 'limit': 500})
    processes = [runtime.executions.detail(first, x['execution_id']) for x in response.json()['items']]
    flagged = {r['execution_id'] for r in rows(runtime, 'incident')}
    samples = [x for x in processes if x.process_type == 'PROC' and x.end_status == 'SUCCESS' and x.execution_id != target
               and x.attributes.recipe.state == 'confirmed' and x.execution_id not in flagged]
    recipe = next(x.attributes.recipe.value for x in processes if x.execution_id == target)
    samples = [x for x in samples if x.attributes.recipe.value == recipe]
    key = 'param:submodule2:temp'
    response = client.post('/api/normal-baselines', json=dict(
        profile_version=runtime.jobs.repository.get(first).profile_version, module_id=MODULE, recipe=recipe,
        process_type='PROC', samples=[dict(job_id=first, execution_id=x.execution_id, included=True, reason=None)
                                      for x in samples],
        items=[dict(key=key, occurrence=1, kind='parameter', unit='unknown', range=dict(mode='mean_3sigma'))]))
    assert response.status_code == 201, response.text
    baseline = response.json()
    (item,) = baseline['items']
    assert item['sample_count'] == len(samples) and item['upper'] < 37.7  # the shifted readings are 37.7~38.1

    second = submit(client, runtime, baselines=[dict(recipe=recipe, process_type='PROC', baseline_id=baseline['baseline_id'])])
    assert runtime.jobs.repository.get(second).status == 'completed'
    response = client.get(f'/api/jobs/{second}/incidents', params={'limit': 500})
    found = {i['execution_id']: i for i in response.json()['items'] if i['candidate_type'] == 'parameter'}
    assert target in found
    detail = runtime.incidents.detail(second, found[target]['incident_id'])
    metrics = detail.incident.metrics
    assert (metrics['rule_id'], metrics['observation'], metrics['baseline_id']) == (
        'parameter_out_of_range', 'PROCESS_WINDOW', baseline['baseline_id'])
    shifted = [x for x in metrics['items'] if x['item_key'] == key and x['value'] > item['upper']]
    assert shifted and 37.7 <= shifted[0]['value'] <= 38.1
    roles = dict((e.record.event.event_id, e.role) for e in detail.evidence)
    want = {f"{labels[r['event_id']]['source_root']}/{labels[r['event_id']]['source_file']}:{labels[r['event_id']]['line_no']}"
            for r in truth['anomaly_details']['readings']}
    assert want <= {e for e, role in roles.items() if role == 'related'}  # the three shifted readings are the evidence

    with runtime.database.reader() as unit:  # AI evidence accepts the window readings as baseline citations
        job_row = unit.fetchone('SELECT * FROM analysis_job WHERE job_id=?', (second,))
        _, scope = execution_scope(unit, second, target)
        applied = applied_baseline(unit, job_row, json.loads(job_row['config_json']), scope)
    assert applied.baseline_id == baseline['baseline_id'] and any(e.record.event.event_type == 'param' for e in applied.evidence)


def whole_day(runtime, job):
    """-280: the FE default side = every process of the job."""
    return dict(executions=[dict(job_id=job, execution_id=r['execution_id']) for r in rows(runtime, 'execution')
                            if r['job_id'] == job and r['execution_type'] == 'process'])


@pytest.mark.slow
def test_patch_comparison_shows_the_new_abort_alarms_and_step_times(running, tmp_path):
    """-187: generator S3 (no errors) as before, S5 (direct error -> process aborted, abort alarms) as after.

    Both run recipe TEST_RCP_02 (seed 42), so their Step times are comparable.
    """
    client, runtime, _ = running
    generated(running, tmp_path / 'a', 'S3')
    before = submit(client, runtime)
    run = generated(running, tmp_path / 'b', 'S5')
    after = submit(client, runtime)
    truth = json.loads((run / 'ground_truth.json').read_text(encoding='utf-8'))
    response = client.post('/api/comparisons/patches', json=dict(before=whole_day(runtime, before), after=whole_day(runtime, after)))
    assert response.status_code == 200, response.text
    got = response.json()
    aborted = [x for x in got['incidents'] if x['rule_id'] == 'process_aborted']
    assert [(x['before'], x['after'], x['change']) for x in aborted] == [(0, 1, 'added')]
    # -307: only inside the picked processes. S5's recovered ERROR candidates are between processes (D01), so they are
    # not compared; the abort's ERROR lines inside the aborted process are
    assert [x for x in got['incidents'] if x['rule_id'] == 'error'] == [] and truth['recovered_error_ids']
    assert [(x['before'], x['after'], x['change']) for x in got['events'] if x['template'] == 'Function aborted'] == [(0, 2, 'added')]
    alarms = {x['alarm_id']: x['change'] for x in got['alarms']}
    assert alarms['4101'] == alarms['4102'] == 'added'  # S5's function-abort alarms
    both = [x for x in got['steps'] if x['key'] == 'process' and x['process_type'] == 'PROC' and x['before_count'] and x['after_count']]
    assert [x['recipe'] for x in both] == ['TEST_RCP_02'] and both[0]['delta_ms'] is not None
    one_sided = [x for x in got['steps'] if not (x['before_count'] and x['after_count'])]  # e.g. a POST recipe of one day
    assert all(x['reason'] in ('not_in_before', 'not_in_after') and x['delta_ms'] is None for x in one_sided)


@pytest.mark.slow
def test_patch_comparison_matches_the_ab_site_truth(running, tmp_path):
    """-187 x -211: DATA's A/B site day (PM 1). B/truth/patch_diff.json lists every difference; the rest must be the same."""
    import sys
    from pathlib import Path

    from api.settings_models import RootConfig
    from parsing.error_dictionary import _template_of
    from test_generator_labels import PROFILE
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'log_generator'))
    from generate_site import generate_ab

    client, runtime, _ = running
    (item,) = generate_ab(tmp_path / 'ab', pms=1, days=1, seed=42)['pms']
    runtime.database.write(lambda u: runtime.profiles.repository.insert(u, PROFILE.model_copy(update={'status': 'approved'})))
    jobs = []
    for side in ('A', 'B'):
        site = tmp_path / 'ab' / side
        settings, tag = runtime.settings.get()
        module = settings.modules[0]
        module.root.path_template, module.aliases = str(site / item['path_template']), [item['alarm_pm']]  # alarm lines name the PM
        settings.alarm_roots = {module.equipment_id: RootConfig(path_template=str(site / item['alarm_root'] / '{날짜}.log'),
                                                                source_type='SYNTHETIC', masking_scope='synthetic')}
        runtime.settings.replace(settings, tag)
        jobs.append(submit(client, runtime))
    truth = json.loads((tmp_path / 'ab' / 'B' / 'truth' / 'patch_diff.json').read_text(encoding='utf-8'))['differences']
    response = client.post('/api/comparisons/patches', json=dict(before=whole_day(runtime, jobs[0]), after=whole_day(runtime, jobs[1])))
    assert response.status_code == 200, response.text
    got = response.json()

    changed = set()
    for diff in truth:
        if diff['item'] in ('step_time', 'process_time'):
            key = 'process' if diff['item'] == 'process_time' else f"step:{diff['step_no']}:{diff['step_name']}"
            (row,) = [x for x in got['steps'] if (x['recipe'], x['process_type'], x['key']) == (diff['recipe'], diff['process_type'], key)]
            assert (row['before_count'], row['after_count']) == (diff['runs'], diff['runs'])
            assert abs(row['delta_ms'] - diff['delta_ms']) < 1e-6, (key, row)
            changed.add(('steps', diff['recipe'], diff['process_type'], key))
        elif diff['item'] == 'event_count':
            (row,) = [x for x in got['events'] if (x['submodule'], x['level'], x['template'])
                      == (diff['submodule'], diff['level'], _template_of(diff['message']))]
            assert (row['before'], row['after']) == (diff['a'], diff['b'])
            changed.add(('events', row['submodule'], row['level'], row['template']))
        elif diff['item'] == 'alarm_count':
            (row,) = [x for x in got['alarms'] if x['alarm_id'] == diff['alarm_id'].lstrip('0')]
            assert row['after'] - row['before'] == diff['b'] - diff['a']  # episodes; each added alarm is one ACT..CLR
            changed.add(('alarms', row['alarm_id']))
    # Everything the truth does not list stays the same
    assert all(x['change'] == 'same' for x in got['incidents']), [x for x in got['incidents'] if x['change'] != 'same']
    assert all(x['change'] == 'same' for x in got['alarms'] if ('alarms', x['alarm_id']) not in changed)
    assert all(x['change'] == 'same' for x in got['events'] if ('events', x['submodule'], x['level'], x['template']) not in changed)
    steady = [x for x in got['steps'] if ('steps', x['recipe'], x['process_type'], x['key']) not in changed]
    assert steady and all(x['delta_ms'] == 0 for x in steady), [x for x in steady if x['delta_ms'] != 0][:3]
