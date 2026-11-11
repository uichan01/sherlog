"""Restart the real backend while the real executor owns a DATA worker."""
import asyncio
from contextlib import closing, contextmanager
from functools import partial
import json
import os
import queue
import secrets
import sqlite3
import threading
import time

import httpx
import pytest

from api.profile_repository import ProfileRepository
from storage import Database, DatabaseSettings
from test_api_process import start_process
from test_incident_integration import register_module, submit, synthetic_profile, wait_for


def run_paused(action):
    """Run the production CLI with deterministic gates at real write boundaries."""
    from api import __main__ as cli
    from api.event_ingest import BatchLimits, EventIngest, INSERT
    from parsing.runner import _Worker
    from storage.database import UnitOfWork

    worker_pid = None
    start = _Worker.start
    def track_worker(worker, *args):
        nonlocal worker_pid
        start(worker, *args)
        worker_pid = worker.process.pid

    def announce_pause():
        print(json.dumps({'type': 'paused', 'worker_pid': worker_pid}), flush=True)

    _Worker.start = track_worker
    from parsing import runner
    parse_files = runner.parse_files
    def held_parse_files(jobs, profile, **options):
        # -552: the BE asks DATA for the next file while storing this one, so with a single file DATA would
        # finish and reap its worker before the pause. Keep the pool open until cancelled, like a longer day.
        jobs = list(jobs)
        for index, item in enumerate(parse_files(jobs, profile, **options)):
            yield item
            if index == len(jobs) - 1:
                options['cancel_event'].wait(60)
    runner.parse_files = held_parse_files
    cli.run_job = partial(cli.run_job, limits=BatchLimits(max_rows=2))
    if action == 'crash':
        execute_many = UnitOfWork.executemany
        batches = 0
        def pause_in_transaction(unit, sql, parameters):
            nonlocal batches
            count = execute_many(unit, sql, parameters)
            if sql == INSERT:
                batches += 1
                if batches == 2:
                    announce_pause()
                    time.sleep(60)
            return count
        UnitOfWork.executemany = pause_in_transaction
    else:
        write = EventIngest._write
        paused = False
        async def pause_after_commit(ingest, callback):
            nonlocal paused
            result = await write(ingest, callback)
            # _file counts each batch after _write returns, so a count of
            # one here means the second batch just committed.
            if not paused and ingest.metrics.batches == 1:
                paused = True
                announce_pause()
                await asyncio.sleep(60)
            return result
        EventIngest._write = pause_after_commit
    return cli.main()


def send_frame(process, frame):
    process.stdin.write(json.dumps(frame) + '\n')
    process.stdin.flush()


@contextmanager
def backend(folder, action=None, *, launch=start_process):
    script = 'import sys; sys.path.insert(0, "tests"); from test_executor_recovery import run_paused; sys.exit(run_paused(sys.argv[1]))'
    process = launch('-c', script, action) if action else launch()
    frames = queue.Queue()
    diagnostics = []
    def read_frames():
        for line in process.stdout:
            frames.put(line)
        frames.put(None)
    reader = threading.Thread(target=read_frames, daemon=True)
    stderr_reader = threading.Thread(target=lambda: diagnostics.extend(process.stderr), daemon=True)
    reader.start()
    stderr_reader.start()
    token = secrets.token_urlsafe(32)
    try:
        send_frame(process, {'session': token, 'result_directory': str(folder)})
        ready = frames.get(timeout=20)
        assert ready is not None, (process.poll(), diagnostics)
        ready = json.loads(ready)
        assert ready['type'] == 'ready'
        with httpx.Client(base_url=f'http://127.0.0.1:{ready["port"]}', trust_env=False, timeout=10,
                          headers={'X-Sherlog-Session': token}) as client:
            yield client, process, frames
        if process.poll() is None:
            send_frame(process, {'type': 'shutdown'})
            assert process.wait(timeout=12) == 0, diagnostics
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        stderr_reader.join(timeout=5)
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()


@contextmanager
def worker_exit_check(pid):
    assert pid
    if os.name == 'nt':
        import _winapi
        handle = _winapi.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        try:
            assert _winapi.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
            yield
            assert _winapi.WaitForSingleObject(handle, 5000) == 0
        finally:
            _winapi.CloseHandle(handle)
    else:
        yield


def saved_events(folder, key):
    with closing(sqlite3.connect((folder / 'sherlog.db').as_uri() + '?mode=ro', uri=True)) as connection:
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []
        return connection.execute('SELECT byte_offset,ts,message FROM parsed_event WHERE job_id=? '
                                  'ORDER BY byte_offset', (key,)).fetchall()


def get_json(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize('action,status,code', [
    ('cancel', 'cancelled', 'USER_CANCELLED'),
    ('shutdown', 'cancelled', 'APP_SHUTDOWN'),
    pytest.param('crash', 'failed', 'PROCESS_INTERRUPTED',
                 marks=pytest.mark.skipif(os.name != 'nt', reason='requires Windows worker ownership')),
])
def test_executor_preserves_commits_and_rereads_after_interruption(tmp_path, action, status, code):
    folder = tmp_path / 'results'
    site, alarms = tmp_path / 'site', tmp_path / 'alarms'
    day = site / '20261006' / 'PM1'
    day.mkdir(parents=True)
    alarms.mkdir()
    path = day / 'proc_10.log'
    def line(second, message):
        return f'[2026-10-06 10:00:{second:02d}.000][PM6] {message}\n'
    original = ''.join(line(second, message) for second, message in enumerate(
        ('PROC RUN', 'OK First', 'OK Second', 'OK Third', 'PROC END SUCCESS'), start=1))
    path.write_text(original, encoding='utf-8')
    with Database(DatabaseSettings(folder)) as database:
        database.write(lambda unit: ProfileRepository(database).insert(unit, synthetic_profile()))

    with backend(folder, action) as (client, process, frames):
        module = register_module(client, site, alarms)
        response = submit(client, module)
        assert response.status_code == 202, response.text
        key = response.json()['job_id']
        job = response.headers['location']
        paused = json.loads(frames.get(timeout=20))
        assert paused['type'] == 'paused'
        with worker_exit_check(paused['worker_pid']):
            active = get_json(client, job)
            assert active['status'] == 'parsing' and active['stage'] == 'parsing' and active['progress'] < 100
            before, = get_json(client, job + '/files')['items']
            assert before['state'] == 'pending'
            committed = saved_events(folder, key)
            assert len(committed) == (2 if action == 'crash' else 4)
            assert committed[0][:2] == (0, '2026-10-06T10:00:01.000')
            if action == 'cancel':
                cancelled = client.post(job + '/cancel')
                assert cancelled.status_code == 202, cancelled.text
                assert wait_for(client, job)['status'] == 'cancelled'
            elif action == 'shutdown':
                send_frame(process, {'type': 'shutdown'})
                assert process.wait(timeout=10) == 0
            else:
                process.kill()
                process.wait(timeout=5)

    with backend(folder) as (client, _, _):
        progress = get_json(client, job)
        assert (progress['status'], progress['progress'], progress['files_done'], progress['lines_read']) == (
            status, active['progress'], 1, before['line_count'],
        )
        assert progress['finished_at'] and progress['has_issues']
        stopped, = get_json(client, job + '/files')['items']
        assert stopped == {**before, 'state': status, 'error': code}
        summary = get_json(client, job + '/summary')
        assert code in {issue['code'] for issue in summary['job']['issues']}
        assert summary['results_available'] and summary['execution_count'] == 0
        assert saved_events(folder, key) == committed

        # Editing the synthetic input proves the new job rereads from byte zero.
        path.write_text(line(0, 'OK Replay') + original, encoding='utf-8')
        response = submit(client, module)
        assert response.status_code == 202, response.text
        retry = response.headers['location']
        assert retry != job
        finished = wait_for(client, retry)
        assert (finished['status'], finished['progress'], finished['lines_read']) == ('completed', 100, 6)
        replay, = get_json(client, retry + '/files')['items']
        assert replay['file_id'] != before['file_id'] and replay['state'] == 'parsed'
        assert replay['read_offset'] == replay['size_bytes'] and replay['line_count'] == 6
        events = saved_events(folder, finished['job_id'])
        assert len(events) == 6 and events[0] == (0, '2026-10-06T10:00:00.000', 'OK Replay')
        assert get_json(client, retry + '/summary')['execution_count'] == 1
        assert get_json(client, job) == progress
        assert get_json(client, job + '/files')['items'] == [stopped]
        assert saved_events(folder, key) == committed
