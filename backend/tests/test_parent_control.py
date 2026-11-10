"""Private parent control and actual Windows worker ownership, without user logs."""
import json
import os
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading

import pytest
import httpx

from test_api_process import start_process, BACKEND
from test_profiles_api import profile


@pytest.mark.parametrize('control', ['shutdown', 'eof', 'invalid'])
def test_parent_control_releases_result_db_and_exits_without_leaking_input(tmp_path, control):
    from storage import Database, DatabaseSettings
    process = start_process()
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True).start()
    token = secrets.token_urlsafe(32)
    try:
        process.stdin.write(json.dumps({'session': token, 'result_directory': str(tmp_path)}) + '\n'); process.stdin.flush()
        assert json.loads(lines.get(timeout=15))['type'] == 'ready'
        if control == 'eof':
            process.stdin.close()
        else:
            frame = {'type': 'shutdown'} if control == 'shutdown' else {'type': 'PRIVATE_CONTROL_MARKER'}
            process.stdin.write(json.dumps(frame) + '\n'); process.stdin.flush()
        assert process.wait(timeout=10) == 0
        stderr = process.stderr.read()
        assert token not in stderr and 'PRIVATE_CONTROL_MARKER' not in stderr
        if control == 'invalid': assert 'SHERLOG control rejected.' in stderr
        with Database(DatabaseSettings(tmp_path)) as database:
            assert database.is_ready()
    finally:
        if process.poll() is None: process.kill(); process.wait(timeout=5)
        for stream in (process.stdin, process.stdout, process.stderr): stream.close()


def test_waiting_for_parent_control_does_not_block_data_spawn(tmp_path):
    process = start_process()
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True).start()
    token = secrets.token_urlsafe(32)
    day = tmp_path / 'logs' / '20261006'; day.mkdir(parents=True)
    for kind in ('sequence', 'submodule'):
        (day / (kind + '.log')).write_text('[2026-10-06 18:00:00] OK A\n', encoding='utf-8')
    try:
        process.stdin.write(json.dumps({'session': token, 'result_directory': str(tmp_path / 'results')}) + '\n'); process.stdin.flush()
        ready = json.loads(lines.get(timeout=15))
        with httpx.Client(base_url=f'http://127.0.0.1:{ready["port"]}', headers={'X-Sherlog-Session': token}, timeout=70, trust_env=False) as client:
            initial = client.get('/api/settings'); body = initial.json()
            body.update(modules=[{'module_id':None,'equipment_id':'EQ1','pm':'Module1','aliases':[],'root':{'path_template':str(day.parent / '{날짜}'),'source_type':'SYNTHETIC','masking_scope':'synthetic'},'default_profile_version':None,'default_baselines':[]}])
            saved = client.put('/api/settings', json=body, headers={'If-Match':initial.headers['etag']})
            assert saved.status_code == 200
            module_id = saved.json()['modules'][0]['module_id']
            created = client.post('/api/profiles', json={'profile':profile()})
            checked = client.post('/api/profiles/validate', params={'profile_version':'synthetic-v1'}, headers={'If-Match':created.headers['etag']},
                                  json={'selection':{'module_id':module_id,'target_date':'20261006'},'allow_alarm_unavailable':True})
            assert checked.status_code == 200, checked.text
            assert checked.json()['report']['can_proceed'], checked.text
        process.stdin.write('{"type":"shutdown"}\n'); process.stdin.flush()
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None: process.kill(); process.wait(timeout=5)
        for stream in (process.stdin, process.stdout, process.stderr): stream.close()


@pytest.mark.skipif(os.name != 'nt', reason='Windows kill-on-close job ownership')
@pytest.mark.parametrize('sampling', [False, True])
def test_forced_backend_exit_kills_only_its_owned_workers(sampling):
    import ctypes
    from ctypes import wintypes
    source = '''import subprocess,sys,time
from api.process_ownership import own_worker_tree
job=own_worker_tree(sys.argv[1] or None)
child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
print(child.pid,flush=True)
time.sleep(60)
'''
    job_name = 'Local\\sherlog-test-' + secrets.token_hex(16) if sampling else ''
    # A Windows venv python.exe is a launcher that re-spawns the real interpreter, so its PID is
    # outside the job. Run the stdlib-only parent on the base interpreter, like the bundled backend.
    parent = subprocess.Popen([sys._base_executable, '-c', source, job_name], cwd=BACKEND, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    unrelated = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(60)'], creationflags=subprocess.CREATE_NO_WINDOW)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = None
    sampler = None
    try:
        child_pid = int(parent.stdout.readline())
        handle = kernel.OpenProcess(0x100000, False, child_pid)  # SYNCHRONIZE only.
        assert handle
        if sampling:
            script = BACKEND.parent / 'scripts' / 'benchmark_windows_job.py'
            sampler = subprocess.Popen([sys.executable, '-B', str(script), 'sample', job_name, str(parent.pid), '60000'],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            ready = queue.Queue()
            threading.Thread(target=lambda: ready.put(sampler.stdout.readline()), daemon=True).start()
            assert ready.get(timeout=5).strip() == 'ready'
        parent.kill(); parent.wait(timeout=5)
        assert kernel.WaitForSingleObject(handle, 5000) == 0
        assert unrelated.poll() is None
        if sampler is not None:
            assert sampler.poll() is None
    finally:
        if sampler is not None:
            sampler.kill(); sampler.wait(timeout=5)
            sampler.stdin.close(); sampler.stdout.close()
        if parent.poll() is None: parent.kill(); parent.wait(timeout=5)
        unrelated.kill(); unrelated.wait(timeout=5)
        if handle: kernel.CloseHandle(handle)
        parent.stdout.close()
