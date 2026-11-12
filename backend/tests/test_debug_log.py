"""-556: the program-only debug log keeps codes, counts and our code positions, never company data."""
import json
import logging
from pathlib import Path
import subprocess
import sys

from parsing import debug_log
from test_profiles_api import MODULE, profile, running  # noqa: F401  (fixture)

MARK = 'SECRETMARK'
API = Path(__file__).resolve().parents[1] / 'api'


def records(folder):
    files = list(folder.glob('sherlog-debug-*.log'))
    text = ''.join(file.read_text(encoding='utf-8') for file in files)
    return text, [json.loads(line) for line in text.splitlines()]


def fail_with_path():
    try:
        raise OSError(2, f'{MARK} not found', rf'D:\{MARK}\20261106\sequence_08.log')
    except OSError:
        raise RuntimeError(f'wrapped {MARK}') from None  # the app hides causes like this


def test_nothing_is_written_without_the_folder(tmp_path, monkeypatch):
    monkeypatch.delenv(debug_log.DIR_ENV, raising=False)
    debug_log.event('x', n=1)
    assert not list(tmp_path.iterdir())


def test_exception_keeps_type_os_number_and_our_frames_but_no_message_or_path(tmp_path, monkeypatch):
    monkeypatch.setenv(debug_log.DIR_ENV, str(tmp_path))
    try:
        fail_with_path()
    except RuntimeError:
        debug_log.exception('unit', job=3)
    text, [record] = records(tmp_path)
    assert MARK not in text and 'sequence_08' not in text and str(tmp_path.parent) not in text
    assert (record['ev'], record['where'], record['job']) == ('exception', 'unit', 3)
    outer, root = record['chain']
    assert outer['type'] == 'RuntimeError' and (root['type'], root['errno']) == ('FileNotFoundError', 2)
    assert ['test_debug_log.py', root['frames'][-1][1], 'fail_with_path'] == root['frames'][-1]


def test_frames_keep_only_package_folder_and_file_name():
    frame = type('Frame', (), {'filename': r'C:\Users\someone\AppData\Local\Programs\SHERLOG\resources\backend\app\api\x.py',
                               'lineno': 7, 'name': 'run'})
    assert debug_log._frame(frame) == ['api/x.py', 7, 'run']


def test_other_libraries_are_written_by_place_only_and_values_by_type(tmp_path, monkeypatch):
    monkeypatch.setenv(debug_log.DIR_ENV, str(tmp_path))
    handler = debug_log.Handler()
    handler.handle(logging.LogRecord('httpx', logging.WARNING, __file__, 10, f'POST http://{MARK}/v1', (), None))
    handler.handle(logging.LogRecord('sherlog.profile_proposal', logging.INFO, __file__, 11, 'kind=%s', ('sequence',), None))
    debug_log.event('typed', value=Path(MARK), code=debug_log.code(f'{MARK} free text'))
    text, rows = records(tmp_path)
    assert MARK not in text
    assert rows[0]['at'] == ['test_debug_log.py', 10, None] and 'msg' not in rows[0]
    assert rows[1]['msg'] == 'kind=sequence'
    assert (rows[2]['value'], rows[2]['code']) == ('WindowsPath' if sys.platform == 'win32' else 'PosixPath', 'other')


def test_a_full_day_file_stops_growing(tmp_path, monkeypatch):
    monkeypatch.setenv(debug_log.DIR_ENV, str(tmp_path))
    monkeypatch.setattr(debug_log, 'MAX_BYTES', 300)
    for number in range(10):
        debug_log.event('fill', n=number)
    text, rows = records(tmp_path)
    assert 0 < len(rows) < 10 and len(text.encode('utf-8')) <= 300


def test_a_worker_failure_reaches_the_log_through_the_inherited_folder(tmp_path):
    folder = tmp_path / 'logs'
    environment = {**__import__('os').environ, debug_log.DIR_ENV: str(folder)}
    output = subprocess.run([sys.executable, '-B', str(API / 'module_discovery_worker.py')], input=b'{"recent": 1}',
                            capture_output=True, env=environment, timeout=60).stdout
    assert json.loads(output) == {'error': 'unavailable'}  # the parent still only sees the code
    _, [record] = records(folder)
    assert (record['where'], record['chain'][0]['type'], record['proc']) == ('module_discovery_worker', 'KeyError',
                                                                             'module_discovery_worker.py')


def test_profile_validation_summary_has_counts_and_codes_but_no_names_or_lines(running, tmp_path, monkeypatch):
    client, runtime, day = running
    folder = tmp_path / 'debug'
    monkeypatch.setenv(debug_log.DIR_ENV, str(folder))
    (day / 'sequence.log').write_text(f'[2026-10-06 18:00:00] OK V1\n[2026-10-06 18:00:01] {MARK} line\n{MARK} no header\n',
                                      encoding='utf-8')
    (day / f'{MARK}_extra.log').write_text(f'{MARK}\n', encoding='utf-8')
    saved = client.post('/api/profiles', json={'profile': profile('debug')})
    checked = client.post('/api/profiles/validate', params={'profile_version': 'debug-v1'}, headers={'If-Match': saved.headers['etag']},
                          json={'selection': {'module_id': MODULE, 'target_date': '20261006'}, 'full': True,
                                'allow_alarm_unavailable': False})
    assert checked.status_code == 200, checked.text
    assert MARK in checked.text  # the screen still shows examples; only the debug log must not
    text, rows = records(folder)
    assert MARK not in text and str(day) not in text and 'sequence.log' not in text
    [summary] = [row for row in rows if row['ev'] == 'profile_validation']
    sequence = next(kind for kind in summary['kinds'] if kind['log_type'] == 'sequence')
    assert (sequence['files'], sequence['total'], sequence['passed'], sequence['verdict']) == (1, 3, 1, 'partial')
    assert sequence['unmatched'] == {'no_rule_matched': 1, 'header_mismatch': 1}
    assert summary['unknown_files'] == 2 and summary['found']['unknown'] == 2  # notes.txt and the marked file
    assert summary['full_trial']['unparsed'] == 2 and summary['profile_source'] == 'manual'
