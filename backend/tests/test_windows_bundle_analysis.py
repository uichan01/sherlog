"""Opt-in Windows smoke test for the built embeddable Python runtime."""
from functools import partial
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import quote

import pytest

from test_api_process import start_process
from test_executor_recovery import backend
from test_file_pipeline import write
from test_incident_integration import register_module, submit, synthetic_profile, wait_for
from test_job_failure_integration import deny_read_data
from test_profiles_api import approve, create, validate


def result(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def bundled_backend(tmp_path):
    if os.name != 'nt' or not os.environ.get('SHERLOG_BACKEND_BUNDLE'):
        pytest.skip('requires Windows and SHERLOG_BACKEND_BUNDLE')
    bundle = Path(os.environ['SHERLOG_BACKEND_BUNDLE']).resolve()
    manifest = json.loads((bundle / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['target'] == 'win32-x64'
    executable = bundle / 'python' / 'python.exe'
    work = tmp_path / 'outside-bundle'
    work.mkdir()
    env = {**os.environ, 'PATH': str(Path(os.environ['SystemRoot']) / 'System32'),
           'PYTHONHOME': str(work / 'missing-home'), 'PYTHONPATH': str(work / 'missing-path')}
    isolated = subprocess.run(
        [executable, '-B', '-X', 'utf8', '-c',
         'import json,sys; from api import job_executor; '
         'print(json.dumps([sys.flags.isolated, sys.version.split()[0], sys.path, job_executor.__file__]))'],
        cwd=work, env=env, encoding='utf-8', capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert isolated.returncode == 0, isolated.stderr
    isolated_flag, version, paths, executor = json.loads(isolated.stdout)
    assert isolated_flag == 1 and version == manifest['python']['version']
    assert all(Path(path).resolve().is_relative_to(bundle) for path in paths)
    assert Path(executor).resolve() == bundle / 'app' / 'api' / 'job_executor.py'
    launch = partial(start_process, '-B', '-X', 'utf8', '-m', 'api', executable=executable, cwd=work, env=env)
    return partial(backend, tmp_path / 'results', launch=launch)


def test_bundle_analyzes_reads_sources_cancels_and_reopens(tmp_path, bundled_backend):
    site, alarms = tmp_path / 'logs', tmp_path / 'alarms'
    proc = write(site, '20261006', 'proc_10.log', [
        ('10:00:00.000', 'PROC RUN'), ('10:00:01.100', 'ERR Synthetic'),
        ('10:00:03.000', 'PROC END ABORTED'),
    ])
    write(site, '20261006', 'sequence_10.log', [('10:00:01.000', 'OK Sequence')])
    alarms.mkdir()
    (alarms / '20261006.log').write_text('[2026-10-06 10:00:02.000][PM6] OK Idle\n', encoding='utf-8')
    with bundled_backend() as (client, _, _):
        assert result(client.get('/api/health')) == {'status': 'ok'}
        module = register_module(client, site, alarms)
        draft = synthetic_profile().model_dump(mode='json')
        draft['status'] = 'draft'
        created = create(client, draft)
        version = result(created, 201)['profile_version']
        checked = validate(client, created.headers['etag'], version=version, module_id=module)
        assert result(checked)['report']['can_proceed']
        assert result(approve(client, checked.headers['etag'], version))['profile']['status'] == 'approved'

        accepted = submit(client, module, allow_alarm=False)
        job = result(accepted, 202)['job_id']
        path = accepted.headers['location']
        assert wait_for(client, path)['status'] == 'completed'
        summary = result(client.get(path + '/summary'))
        assert summary['results_available'] and summary['execution_count'] == 1
        process, = result(client.get(path + '/executions'))['items']
        assert process['pairing_status'] == 'paired' and process['end_status'] == 'ABORTED'
        timeline = result(client.get(path + '/timeline', params={'execution_id': process['execution_id']}))
        event, = [row['event'] for row in timeline['items'] if row['event']['event_type'] == 'error']
        assert (event['source_file'], event['line_no'], event['ts']) == (
            '20261006/PM1/proc_10.log', 2, '2026-10-06T10:00:01.100',
        )
        query = {'event_id': event['event_id']}
        assert result(client.get(path + '/event', params=query))['record']['event'] == event
        source = result(client.get(path + '/source', params={**query, 'before': 0, 'after': 0}))
        assert source['lines'] == [{'line_no': 2, 'text': proc.read_text(encoding='utf-8').splitlines()[1],
                                    'is_target': True}]

        incidents = result(client.get(path + '/incidents'))['items']
        incident = next(item for item in incidents if item['candidate_type'] == 'error')
        analyses = path + '/incidents/' + quote(incident['incident_id'], safe='') + '/analyses'
        assert result(client.post(analyses, json={'purpose': 'selection'}), 409)['error']['code'] == 'AI_DISABLED'
        settings = client.get('/api/settings')
        body = result(settings)
        body['defaults']['ai_enabled'] = True
        result(client.put('/api/settings', json=body, headers={'If-Match': settings.headers['etag']}))
        assert result(client.post(analyses, json={'purpose': 'selection'}), 503)['error']['code'] == 'AI_UNAVAILABLE'
        assert result(client.get(analyses))['items'] == []

        # Enumeration can still stat the file. Denying the body read makes a
        # real parse wait available for cancellation without replacing workers.
        with deny_read_data(proc):
            response = submit(client, module, allow_alarm=False)
            result(response, 202)
            cancelled = response.headers['location']
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                progress = result(client.get(cancelled))
                if progress['stage'] == 'parsing' and progress['status'] == 'parsing':
                    pending = result(client.get(cancelled + '/files'))['items']
                    if any(file['state'] == 'pending' for file in pending):
                        break
                assert progress['status'] in ('queued', 'parsing'), progress
                time.sleep(.02)
            else:
                pytest.fail('Bundled executor did not reach parsing')
            result(client.post(cancelled + '/cancel'), 202)
            assert wait_for(client, cancelled)['status'] == 'cancelled'
            stopped, = result(client.get(cancelled + '/files'))['items']
            assert (stopped['state'], stopped['error']) == ('cancelled', 'USER_CANCELLED')

    # The private stdin shutdown releases the results directory for the new
    # backend process and preserves the completed and cancelled work.
    with bundled_backend() as (client, _, _):
        assert result(client.get('/api/health')) == {'status': 'ok'}
        assert result(client.get(path + '/summary')) == summary
        assert result(client.get(cancelled))['status'] == 'cancelled'
        assert result(client.get(path + '/event', params=query))['record']['job_id'] == job
        assert result(client.get(path + '/source', params={**query, 'before': 0, 'after': 0})) == source


def test_bundle_loads_the_toby_provider_and_its_tokenizer_offline(tmp_path):
    """-228: ai.toby.provider imports from the bundle and counts gpt-4o tokens with no network (shipped BPE file)."""
    if os.name != 'nt' or not os.environ.get('SHERLOG_BACKEND_BUNDLE'):
        pytest.skip('requires Windows and SHERLOG_BACKEND_BUNDLE')
    bundle = Path(os.environ['SHERLOG_BACKEND_BUNDLE']).resolve()
    blocked = 'http://127.0.0.1:9'  # any download attempt fails fast
    env = {k: v for k, v in os.environ.items() if k != 'TIKTOKEN_CACHE_DIR'}
    env.update(PATH=str(Path(os.environ['SystemRoot']) / 'System32'), PYTHONPATH=str(tmp_path / 'missing'),
               HTTPS_PROXY=blocked, HTTP_PROXY=blocked)
    script = ('import json; from api.ai_providers import create_providers; from api.config import AiConnection; '
              "import ai.toby.provider as toby; "
              "p = create_providers(AiConnection('https://llm.invalid/v1', 'gpt-4o', 'k'))['analysis_provider']; "
              "print(json.dumps([p.count_tokens('gpt-4o', [{'role': 'user', 'content': 'hello world'}]), toby.__file__]))")
    done = subprocess.run([bundle / 'python' / 'python.exe', '-B', '-X', 'utf8', '-c', script], cwd=tmp_path, env=env,
                          encoding='utf-8', capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    assert done.returncode == 0, done.stderr
    tokens, source = json.loads(done.stdout)
    assert tokens > 131 and Path(source).resolve() == bundle / 'app' / 'ai' / 'toby' / 'provider.py'
