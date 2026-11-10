"""Real loopback HTTP/bootstrap smoke test, in addition to ASGI client tests."""
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading
import sqlite3
from contextlib import closing

import httpx

BACKEND = Path(__file__).resolve().parents[1]


def start_process(*args, executable=sys.executable, cwd=BACKEND, env=None):
    return subprocess.Popen(
        [executable, *(args or ('-m', 'api'))], cwd=cwd, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8',
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
    )


def test_real_process_binds_loopback_authenticates_and_reports_one_ready_frame(tmp_path):
    token = secrets.token_urlsafe(32)
    process = start_process()
    lines = queue.Queue()
    reader = threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True)
    reader.start()
    try:
        process.stdin.write(json.dumps({'session': token, 'result_directory': str(tmp_path)}) + '\n')
        process.stdin.flush()
        ready = json.loads(lines.get(timeout=15))
        assert set(ready) == {'type', 'port'} and ready['type'] == 'ready'
        assert (tmp_path / 'sherlog.db').exists()
        assert 1 <= ready['port'] <= 65535
        with httpx.Client(base_url=f'http://127.0.0.1:{ready["port"]}', trust_env=False, timeout=5) as client:
            assert client.get('/api/health').status_code == 401
            response = client.get('/api/health', headers={'X-Sherlog-Session': token})
            assert response.status_code == 200 and response.json() == {'status': 'ok'}
            settings = client.get('/api/settings', headers={'X-Sherlog-Session': token})
            assert settings.status_code == 200 and settings.json()['modules'] == []
            body = settings.json()
            body['retention_count'] = 21
            saved = client.put('/api/settings', json=body,
                               headers={'X-Sherlog-Session': token, 'If-Match': settings.headers['etag']})
            assert saved.status_code == 200 and saved.json()['retention_count'] == 21
            assert saved.headers['etag'] != settings.headers['etag']
            logs = tmp_path / 'synthetic-logs'
            (logs / '20261006').mkdir(parents=True)
            (logs / '20261006' / 'unknown.txt').write_bytes(b'synthetic content')
            body['modules'] = [{'module_id':None,'equipment_id':'EQ1','pm':'Module1','aliases':[],'root':{'path_template':str(logs / '{날짜}'),
                'source_type':'SYNTHETIC','masking_scope':'synthetic'},'default_profile_version':None,'default_baselines':[]}]
            configured = client.put('/api/settings',json=body,headers={'X-Sherlog-Session':token,'If-Match':saved.headers['etag']})
            assert configured.status_code == 200
            module_id = configured.json()['modules'][0]['module_id']
            listed = client.get('/api/modules/files',params={'module_id':module_id,'target_date':'20261006'},headers={'X-Sherlog-Session':token})
            assert listed.status_code == 200 and listed.json()['total_files'] == 1
            assert listed.json()['items'][0]['log_type'] is None
        assert lines.empty()
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        stdout_tail = ''.join(list(lines.queue))
        stderr = process.stderr.read()
        process.stdin.close()
        process.stdout.close()
        process.stderr.close()
    assert stdout_tail == ''
    assert token not in stderr
    assert 'request_id=' in stderr and 'status=401' in stderr and 'status=200' in stderr


def test_malformed_bootstrap_exits_without_echoing_input_or_announcing_ready():
    marker = 'PRIVATE_BOOTSTRAP_LOG_OR_KEY'
    process = start_process()
    try:
        stdout, stderr = process.communicate(json.dumps({'session': marker, 'extra': marker}) + '\n', timeout=15)
        assert process.returncode == 2
        assert stdout == '' and marker not in stderr
        assert stderr.strip() == 'SHERLOG bootstrap rejected.'
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_incompatible_db_never_announces_ready_and_preserves_existing_file(tmp_path):
    target = tmp_path / 'sherlog.db'
    with closing(sqlite3.connect(target)) as connection:
        connection.execute('CREATE TABLE synthetic_data(value TEXT)')
        connection.execute('PRAGMA user_version=99')
        connection.commit()
    before = target.read_bytes()
    token = secrets.token_urlsafe(32)
    process = start_process()
    try:
        stdout, stderr = process.communicate(json.dumps({'session': token, 'result_directory': str(tmp_path)}) + '\n', timeout=15)
        assert process.returncode != 0 and stdout == '' and token not in stderr
        assert target.read_bytes() == before
    finally:
        if process.poll() is None:
            process.kill(); process.wait(timeout=5)


def test_corrupt_settings_never_announces_ready_or_overwrites_file(tmp_path):
    target = tmp_path / 'sherlog-settings.json'
    target.write_bytes(b'{PRIVATE_BROKEN_SETTINGS_KEY')
    token = secrets.token_urlsafe(32)
    process = start_process()
    try:
        stdout, stderr = process.communicate(json.dumps({'session': token, 'result_directory': str(tmp_path)}) + '\n', timeout=15)
        assert process.returncode != 0 and stdout == ''
        assert token not in stderr and 'PRIVATE_BROKEN_SETTINGS_KEY' not in stderr
        assert target.read_bytes() == b'{PRIVATE_BROKEN_SETTINGS_KEY'
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
