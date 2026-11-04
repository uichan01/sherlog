"""Actual file/job/baseline APIs -> native Toby -> optional real model.

Uses synthetic logs only. No event/execution/incident/result rows are seeded or
cloned. Credentials come from GMS_API_KEY; full private model audit stays in the
explicit output directory. Dry run is the default, --live permits model calls.
"""
import argparse
import asyncio
from contextlib import contextmanager
import json
from pathlib import Path, PurePosixPath
import secrets
import socket
import sys
import threading
import time
from urllib.parse import quote
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend'), str(ROOT / 'scripts')]

import httpx
import uvicorn
from api import LocalConfig, create_app
from api.job_executor import run_job
from api.toby_adapter import TobyStorageAdapter
from api.toby_provider import TobyProvider
from ai.toby.incident_analyzer import GMS_ENDPOINT
from ai.toby.log_pipeline import connect, ingest
from ai.toby.native_bridge import native_execution
from ai.toby.normal_baseline import from_db
from ai.toby.service import analyze_incident_from_db
from ai.toby.incident_analyzer import request_audit, CALL_USAGE
from check_toby_input_parity import compare


def save(folder, name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def checked(response, status=200):
    if response.status_code != status:
        raise RuntimeError(f'HTTP {response.status_code}: {response.text}')
    return response.json()


def wait(client, path, output, name, *, seconds=180):
    began, states = time.perf_counter(), []
    while time.perf_counter() - began < seconds:
        value = checked(client.get(path))
        state = (value['status'], value.get('stage'))
        if not states or states[-1] != state:
            states.append(state)
        if value['status'] in ('completed', 'failed', 'cancelled'):
            save(output, name + '.json', dict(value=value, states=states,
                                            elapsed_seconds=round(time.perf_counter()-began, 3)))
            if value['status'] != 'completed':
                raise RuntimeError(f'{name} ended {value["status"]}')
            print(f'{name}: completed in {time.perf_counter()-began:.2f}s', flush=True)
            return value
        time.sleep(.1)
    raise TimeoutError(name)


@contextmanager
def server(output, provider):
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=output / 'results')
    app = create_app(config, job_executor=run_job, analysis_provider=provider)
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    http = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False, loop='asyncio'))
    thread = threading.Thread(target=lambda: asyncio.run(http.serve(sockets=[listener])), daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 15
        while not http.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(.02)
        if not http.started:
            raise RuntimeError('Loopback server did not start')
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False, timeout=120,
                          headers={'X-Sherlog-Session': config.session_token}) as client:
            yield client, app.state.runtime
    finally:
        http.should_exit = True
        thread.join(20)
        listener.close()
        if thread.is_alive():
            raise RuntimeError('Loopback server did not stop')


def pages(client, path):
    cursor = None
    while True:
        page = checked(client.get(path, params={'limit': 100, **({'cursor': cursor} if cursor else {})}))
        yield from page['items']
        cursor = page['page']['next_cursor']
        if not cursor:
            break


def setup(client, logs, day, output):
    settings = client.get('/api/settings')
    data = checked(settings)
    data.update(modules=[dict(module_id=None, equipment_id='TOBY-SYNTHETIC', pm='Module1', aliases=[],
        root=dict(path_template=str(logs / '{날짜}'), source_type='SYNTHETIC', masking_scope='synthetic'),
        default_profile_version=None, default_baselines=[])], alarm_roots={}, default_module_id=None)
    # No model work is allowed during file parsing and rule storage.
    data['defaults']['ai_enabled'] = False
    result = checked(client.put('/api/settings', json=data, headers={'If-Match': settings.headers['etag']}))
    module = result['modules'][0]['module_id']
    profile = json.loads((ROOT / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
    profile.update(status='draft', source='manual')
    made = client.post('/api/profiles', json={'profile': profile})
    value = checked(made, 201)
    version = value['profile_version']
    verified = client.post('/api/profiles/validate', params={'profile_version': version},
        headers={'If-Match': made.headers['etag']},
        json={'selection': {'module_id': module, 'target_date': day}, 'allow_alarm_unavailable': True})
    save(output, 'profile_validation.json', checked(verified))
    record = client.get('/api/profiles/detail', params={'profile_version': version})
    checked(record)
    approved = client.post('/api/profiles/approve', params={'profile_version': version},
                           headers={'If-Match': record.headers['etag']})
    checked(approved)
    return dict(module_id=module, target_date=day, profile_version=version,
                mode='full', allow_alarm_unavailable=True, baselines=[])


def choose_incident(client, job_id, anchor=None):
    executions = {x['execution_id']: x for x in pages(client, f'/api/jobs/{job_id}/executions')}
    candidates = []
    for incident in pages(client, f'/api/jobs/{job_id}/incidents'):
        execution = executions.get(incident['execution_id'])
        if execution is None or execution['execution_type'] != 'process':
            continue
        if anchor is not None and execution['start_event_id'] != anchor:
            continue
        detail = checked(client.get(f'/api/jobs/{job_id}/incidents/{quote(incident["incident_id"], safe="")}'))
        rule = detail['incident']['metrics'].get('rule_id')
        if rule in ('process_aborted', 'missing_end'):
            candidates.append((rule != 'process_aborted', execution['start_ts'] or '',
                               incident['incident_id'], incident, execution))
    if candidates:
        _, _, _, incident, execution = min(candidates, key=lambda row: row[:3])
        return incident, execution, executions
    raise ValueError('No supported process incident; use another synthetic case')


def standalone_pair(runtime, output, baseline, incident, args, provider, backend_private):
    """Independent file ingest DB + the exact same approved normal executions.

    Only the selected incident boundary is shared, never a cause label or a
    model answer. Original file positions map sample boundaries into this DB.
    """
    db = connect(output / 'standalone.sqlite')
    try:
        by_position = {(r['source_file'].replace('\\', '/'), r['source_line']): r['id'] for r in db.execute(
            'SELECT id,source_file,source_line FROM events')}
        selected = set()
        with runtime.database.reader() as unit:
            for sample in baseline['samples']:
                if not sample['included']:
                    continue
                row = unit.fetchone('SELECT * FROM execution WHERE job_id=? AND execution_id=?',
                                    (sample['job_id'], sample['execution_id']))
                event = unit.fetchone('''SELECT e.event_id,f.source_file FROM parsed_event e JOIN log_file f
                    ON (f.job_id,f.file_id)=(e.job_id,e.file_id) WHERE e.job_id=? AND e.event_id=?''',
                    (sample['job_id'], row['start_event_id']))
                native_id = by_position[(event['source_file'].replace('\\', '/'), int(event['event_id'].rsplit(':', 1)[1]))]
                selected.add(native_execution(db, row, {row['start_event_id']: native_id}))
        normal = from_db(db, process_ids=selected, source=baseline['baseline_id'],
                         source_policy='be_applied_included_processes')
        audit = []
        CALL_USAGE.clear()
        began = time.perf_counter()
        with request_audit(audit, count_tokens=provider.count_tokens):
            result = analyze_incident_from_db(db, incident, normal,
                base_url=args.base_url, model=args.model, rounds=5)
        result['elapsed_seconds'] = round(time.perf_counter()-began, 3)
        save(output, 'standalone_analysis.json', result)
        save(output, 'standalone_private_audit.json', audit)
        def roles(value):
            answer = value['answer']
            def position(eid):
                if eid is None:
                    return None
                row = db.execute('SELECT source_file,source_line FROM events WHERE id=?', (eid,)).fetchone()
                return [row[0].replace('\\', '/'), row[1]] if row else ['unknown_event', eid]
            return dict(primary=position(answer.get('primary_event_id')),
                first_signal=position(answer.get('roles', {}).get('first_observed_signal_id')),
                last_observed=position(answer.get('roles', {}).get('last_observed_event_id')),
                candidate_positions=sorted({tuple(position(c['lead_event_id']))
                    for c in answer.get('cause_candidates', []) if c.get('lead_event_id') is not None}))
        left, right = roles(result), roles(backend_private)
        backend_audit = backend_private['private_prompt_audit']
        first_equal = all(audit[0][k] == backend_audit[0][k] for k in ('system', 'user'))
        pair = dict(standalone_status=result['status'], standalone_elapsed_seconds=result['elapsed_seconds'],
            standalone_model_calls=len(result['api_calls']), standalone=left, backend=right,
            first_model_input_equal=first_equal,
            primary_equal=left['primary'] == right['primary'],
            first_signal_equal=left['first_signal'] == right['first_signal'],
            last_observed_equal=left['last_observed'] == right['last_observed'],
            candidate_positions_equal=left['candidate_positions'] == right['candidate_positions'],
            standalone_max_input_plus_output=max(x['input_tokens_preflight'] + x['max_output_tokens'] for x in audit))
        save(output, 'paired_comparison.json', pair)
        return pair
    finally:
        db.close()


def main(args, provider=None):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    with ZipFile(args.case / 'logs.zip') as archive:
        for name in archive.namelist():
            path = PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or '\\' in name or ':' in name:
                raise ValueError('Unsafe input archive')
        archive.extractall(output / 'inputs')
    logs = output / 'inputs/logs'
    days = sorted(p.name for p in logs.iterdir() if p.is_dir())
    if len(days) != 1:
        raise ValueError('Supply one synthetic target date')
    with server(output, provider) as (client, runtime):
        body = setup(client, logs, days[0], output)
        accepted = client.post('/api/jobs', json=body)
        initial = checked(accepted, 202)
        wait(client, accepted.headers['location'], output, 'initial_job')
        incident, process, executions = choose_incident(client, initial['job_id'])
        recipe = process['attributes']['recipe']['value']
        samples = [dict(job_id=initial['job_id'], execution_id=x['execution_id'], included=True,
                        reason='Explicit synthetic SUCCESS reference selection')
                   for x in executions.values() if x['execution_type'] == 'process'
                   and x['end_status'] == 'SUCCESS' and x['pairing_status'] == 'paired'
                   and x['attributes']['recipe']['state'] == 'confirmed'
                   and x['attributes']['recipe']['value'] == recipe and x['process_type'] == process['process_type']]
        if len(samples) < args.normal_samples:
            raise ValueError('Not enough eligible normal samples')
        baseline = checked(client.post('/api/normal-baselines', json=dict(
            profile_version=body['profile_version'], module_id=body['module_id'], recipe=recipe,
            process_type=process['process_type'], samples=samples[:args.normal_samples],
            items=[dict(key='process', occurrence=1, kind='duration', unit='ms', range=dict(mode='min_max'))])), 201)
        save(output, 'baseline.json', baseline)
        body['baselines'] = [dict(baseline_id=baseline['baseline_id'], recipe=recipe, process_type=process['process_type'])]
        accepted = client.post('/api/jobs', json=body)
        target = checked(accepted, 202)
        wait(client, accepted.headers['location'], output, 'target_job')
        incident, process, _ = choose_incident(client, target['job_id'], process['start_event_id'])
        if process['baseline_id'] != baseline['baseline_id']:
            raise AssertionError('Executor lost selected baseline')
        with runtime.database.reader() as unit:
            no_ai = unit.scalar('SELECT count(*) FROM ai_analysis') == 0
            counts = {t: unit.scalar(f'SELECT count(*) FROM {t} WHERE job_id=?', (target['job_id'],))
                      for t in ('log_file', 'parsed_event', 'execution', 'incident')}
        assert no_ai
        native = connect(output / 'standalone.sqlite')
        print('Checking native corpus, normal samples, prompts and tool responses...', flush=True)
        try:
            ingest(native, logs)
            parity = compare(runtime.database, native, target['job_id'], incident['incident_id'], baseline['baseline_id'])
        finally:
            native.close()
        save(output, 'parity.json', parity)
        if not parity['passed']:
            raise AssertionError('Native input parity failed')
        summary = dict(case=str(args.case), job_id=target['job_id'], incident_id=incident['incident_id'],
            baseline_id=baseline['baseline_id'], counts=counts, no_ai_before_explicit_request=no_ai,
            parity_passed=parity['passed'], normal_samples=args.normal_samples, live=args.live,
            selection_policy='earliest process_aborted; missing_end only if no process_aborted')
        if args.live:
            settings = client.get('/api/settings')
            data = checked(settings)
            data['defaults']['ai_enabled'] = True
            checked(client.put('/api/settings', json=data, headers={'If-Match': settings.headers['etag']}))
            base = f'/api/jobs/{target["job_id"]}/incidents/{quote(incident["incident_id"], safe="")}/analyses'
            accepted = client.post(base, json={'purpose': 'explanation'})
            checked(accepted, 202)
            result = wait(client, accepted.headers['location'], output, 'analysis', seconds=150)
            checked(client.get(base))
            with runtime.database.reader() as unit:
                audit = json.loads(unit.scalar('SELECT input_json FROM ai_analysis WHERE analysis_id=?', (result['analysis_id'],)))
            private = audit['toby_private_result']
            save(output, 'private_audit.json', private)
            toby = result['response']['toby']
            source_checks = []
            for source in toby['sources']:
                raw = (logs / source['source_file']).read_text(encoding='utf-8-sig').splitlines()[source['line_no']-1]
                event = checked(client.get(f'/api/jobs/{target["job_id"]}/event', params={'event_id': source['event_id']}))
                excerpt = checked(client.get(f'/api/jobs/{target["job_id"]}/source',
                    params={'event_id': source['event_id'], 'before': 0, 'after': 0}))
                source_checks.append(event['record']['event']['message'] in raw and
                    excerpt['source_file'] == source['source_file'] and
                    any(line['line_no'] == source['line_no'] and line['is_target']
                        and line['text'] == raw for line in excerpt['lines']))
            summary.update(status=result['status'], toby=toby, validation=result['validation'],
                model_calls=len(private['api_calls']), sources_match=all(source_checks), source_count=len(source_checks),
                max_input_plus_output=max(x['input_tokens_preflight']+x['max_output_tokens'] for x in private['private_prompt_audit']))
            assert toby['baseline_id'] == baseline['baseline_id'] and all(source_checks)
            if getattr(args, 'compare_standalone', False):
                print('Calling standalone Toby with identical files, incident and normal samples...', flush=True)
                summary['paired_comparison'] = standalone_pair(runtime, output, baseline,
                    parity['native_incident'], args, provider, private)
        else:
            dry = TobyStorageAdapter(runtime.database).analyze(target['job_id'], incident['incident_id'], dry_run=True)
            assert dry['initial_context']['normal_source'] == baseline['baseline_id']
            summary['status'] = 'dry_run_passed'
        save(output, 'summary.json', summary)
        print(json.dumps({k:v for k,v in summary.items() if k != 'toby'}, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--normal-samples', type=int, default=5, choices=range(1, 11))
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--compare-standalone', action='store_true', help='With --live, also call standalone Toby on identical input')
    parser.add_argument('--base-url', default=GMS_ENDPOINT)
    parser.add_argument('--model', default='gpt-4o')
    args = parser.parse_args()
    provider = None
    if args.live:
        import os
        import tiktoken
        if not os.environ.get('GMS_API_KEY'):
            parser.error('Set GMS_API_KEY in the process environment before --live')
        encoder = tiktoken.encoding_for_model(args.model)
        def count(model, messages):
            return 131 + sum(3 + sum(len(encoder.encode(v, disallowed_special=())) for v in m.values()) for m in messages)
        provider = TobyProvider(base_url=args.base_url, model=args.model, count_tokens=count,
                                tokenizer_version='tiktoken-chat-plus-128-local-test', rounds=5)
    main(args, provider)
