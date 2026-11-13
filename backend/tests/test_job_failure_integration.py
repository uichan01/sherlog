"""Exercise public failure responses through loopback HTTP and real DATA workers."""
from contextlib import contextmanager
import csv
import subprocess
import sys

import pytest

from test_incident_integration import inputs, live, submit, wait_for


def safe_response(response, client, status):
    assert response.status_code == status, response.text
    assert all(secret not in response.text for secret in (
        'Traceback', 'PermissionError', 'FileNotFoundError',
        client.headers['X-Sherlog-Session'],
    ))
    return response.json()


def terminal(response, client, status):
    job = safe_response(response, client, 202)
    path = response.headers['location']
    assert path == '/api/jobs/' + job['job_id']
    progress = wait_for(client, path)
    assert progress['status'] == status and progress['has_issues'] is True
    summary = safe_response(client.get(path + '/summary'), client, 200)
    files = safe_response(client.get(path + '/files'), client, 200)['items']
    return summary, files


@contextmanager
def deny_read_data(path):
    # RD denies enumeration for a directory and data reads for a file. Stat can
    # still succeed so the parser, rather than the catalog, sees a file denial.
    user = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'], encoding='ascii', errors='replace')
    sid = '*' + next(csv.reader(user.splitlines()))[1]
    subprocess.run(['icacls', str(path), '/deny', sid + ':(RD)'], check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run(['icacls', str(path), '/remove:d', sid], check=True, capture_output=True)


def test_empty_folder_is_empty_catalog_but_failed_analysis(live):
    client, _, _, root = live
    module = inputs(live)
    for file in (root / 'site' / '20261006' / 'PM1').iterdir():
        file.unlink()
    response = client.get('/api/modules/files', params={'module_id': module, 'target_date': '20261006'})
    assert safe_response(response, client, 200)['items'] == []
    summary, files = terminal(submit(client, module), client, 'failed')
    assert not files and summary['results_available'] is False
    assert ('Module1', 'NO_PROCESS_FILES') in {(i['source_root'], i['code']) for i in summary['job']['issues']}
    assert next(c for c in summary['coverage'] if c['source_root'] == 'Module1')['state'] == 'unavailable'


@pytest.mark.skipif(sys.platform != 'win32', reason='requires Windows ACLs')
@pytest.mark.parametrize('at_root', [True, False])
def test_denied_folder_is_never_an_empty_catalog(live, at_root):
    client, _, _, root = live
    module = inputs(live)
    site = root / 'site'
    with deny_read_data(site if at_root else site / '20261006' / 'PM1'):
        route = '/api/modules/check' if at_root else '/api/modules/files'
        params = {'module_id': module}
        if not at_root:
            params['target_date'] = '20261006'
        response = client.request('POST' if at_root else 'GET', route, params=params)
        if at_root:
            assert safe_response(response, client, 200)['state'] == 'denied'
        else:
            assert safe_response(response, client, 403)['error']['code'] == 'ROOT_ACCESS_DENIED'
        response = submit(client, module)
        if at_root:
            assert safe_response(response, client, 403)['error']['code'] == 'ROOT_ACCESS_DENIED'
            assert client.get('/api/jobs').json()['items'] == []
        else:
            summary, files = terminal(response, client, 'failed')
            assert not files and summary['results_available'] is False
            assert ('Module1', 'ROOT_ACCESS_DENIED') in {
                (i['source_root'], i['code']) for i in summary['job']['issues']
            }


@pytest.mark.skipif(sys.platform != 'win32', reason='requires Windows ACLs')
@pytest.mark.parametrize('source,allow_alarm,status', [
    ('Module1', True, 'failed'), ('alarm', False, 'failed'), ('alarm', True, 'completed'),
])
def test_required_and_optional_file_read_failures_preserve_other_results(live, source, allow_alarm, status):
    client, _, _, root = live
    module = inputs(live, failed=True)
    # Add a second required process file in the same batch as the readable one.
    if source == 'Module1':
        path = root / 'site' / '20261006' / 'PM1' / 'proc_11.log'
        path.write_bytes(path.with_name('proc_10.log').read_bytes())
    else:
        path = root / 'alarms' / '20261006.log'
    with deny_read_data(path):
        summary, files = terminal(submit(client, module, allow_alarm=allow_alarm), client, status)
    bad, = [f for f in files if f['state'] == 'failed']
    assert (bad['source_root'], bad['source_file'].split('/')[-1], bad['error'], bad['stats']) == (
        source, path.name, 'FILE_PARSE_FAILED', None,
    )
    assert any(f['source_file'].endswith('/proc_10.log') and f['state'] == 'parsed' for f in files)
    codes = {i['code'] for i in summary['job']['issues'] if i['source_root'] == source}
    assert codes == ({'FILE_PARSE_FAILED', 'REQUIRED_FILE_FAILED'} if status == 'failed' else {'FILE_PARSE_FAILED'})
    coverage = next(c for c in summary['coverage'] if c['source_root'] == source)
    assert coverage['state'] == ('partial' if source == 'Module1' else 'unavailable')
    assert summary['results_available'] is True
    assert summary['alarm_histogram'] == []
    assert (summary['incident_count'] > 0) == (status == 'completed')


def test_a_process_file_over_the_size_cap_is_left_out_alone_and_the_day_completes(live):
    client, _, _, root = live
    module = inputs(live, failed=True)
    folder = root / 'site' / '20261006' / 'PM1'
    line = (folder / 'proc_10.log').read_bytes().splitlines(keepends=True)[0]
    big = folder / 'proc_11.log'
    big.write_bytes(line * (8 * 1024 * 1024 // len(line) + 1))  # just over engine.MAX_FILE_BYTES (8MiB)
    summary, files = terminal(submit(client, module), client, 'completed')
    bad, = [f for f in files if f['state'] == 'failed']
    assert (bad['source_file'].split('/')[-1], bad['error'], bad['stats']) == ('proc_11.log', 'FILE_TOO_LARGE', None)
    assert any(f['source_file'].endswith('/proc_10.log') and f['state'] == 'parsed' for f in files)
    codes = {i['code'] for i in summary['job']['issues'] if i['source_root'] == 'Module1'}
    assert codes == {'FILE_TOO_LARGE'}  # no REQUIRED_FILE_FAILED: only this file is out, said on the file and the job
    assert summary['results_available'] is True and summary['incident_count'] > 0
    assert summary['excluded_file_count'] == 1  # -580: the result screen says one file was left out


@pytest.mark.parametrize('alarm,stat', [('unparsed', 'unparsed'), ('partial_parse', 'partial')])
def test_full_read_with_uninterpretable_alarm_is_partial(live, alarm, stat):
    client, _, _, _ = live
    response = submit(client, inputs(live, alarm=alarm))
    safe_response(response, client, 202)
    path = response.headers['location']
    progress = wait_for(client, path)
    assert progress['status'] == 'completed' and progress['has_issues'] is True
    summary = safe_response(client.get(path + '/summary'), client, 200)
    incidents = safe_response(client.get(path + '/incidents'), client, 200)
    coverage = next(c for c in summary['coverage'] if c['source_root'] == 'alarm')
    assert coverage in incidents['coverage']
    assert coverage['stats'][stat] == 1 and coverage['state'] == 'partial'
    assert {i['code'] for i in coverage['issues']} == {'FILE_PARSE_INCOMPLETE'}
