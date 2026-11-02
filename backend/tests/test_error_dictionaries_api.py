"""DATA dictionary snapshots over HTTP/SQLite; synthetic fixture only."""
import copy
import json
from pathlib import Path
import secrets
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from api import LocalConfig, create_app
from parsing.error_dictionary import ErrorDictionary, classify
from storage import StorageError

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / 'backend/parsing/dictionaries/dummy_errors.json').read_text(encoding='utf-8'))


@pytest.fixture
def running(tmp_path):
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path / 'results')
    app = create_app(config)
    with TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}) as client:
        yield client, app.state.runtime


def create(client, value=None):
    return client.post('/api/error-dictionaries', json={'dictionary': EXAMPLE if value is None else value})


def test_data_example_roundtrip_preserves_omissions_pattern_order_and_alarm_zeros(running):
    client, runtime = running
    result = create(client)
    assert result.status_code == 201, result.text
    assert result.json() == {'dictionary_version': 'dummy-errors-v1', 'dictionary': EXAMPLE}
    fetched = client.get(result.headers['location'])
    assert fetched.json() == result.json()
    assert fetched.headers['cache-control'] == 'no-store'
    restored = ErrorDictionary.model_validate(fetched.json()['dictionary'])
    assert classify([], restored).dictionary_version == restored.version_id
    with runtime.database.reader() as unit:
        raw = unit.scalar('SELECT dictionary_json FROM error_dictionary')
        assert json.loads(raw) == EXAMPLE
    assert create(client).status_code == 409
    for operation, response in [('createErrorDictionary', result), ('getErrorDictionary', fetched),
                                ('listErrorDictionaries', client.get('/api/error-dictionaries'))]:
        contract = json.loads((ROOT / 'docs/api/API_CONTRACT.json').read_text(encoding='utf-8'))
        op = next(o for methods in contract['paths'].values() for o in methods.values() if o['operationId'] == operation)
        schema = op['responses'][str(response.status_code)]['content']['application/json']['schema']
        Draft202012Validator({**schema, 'components': contract['components']}).validate(response.json())


@pytest.mark.parametrize('kind', ['missing', 'unknown', 'version_string', 'version_bool', 'version_float', 'empty',
    'unknown_status', 'category_duplicate', 'pattern_duplicate', 'alarm_duplicate', 'bad_category', 'generic', 'wrong_kind'])
def test_invalid_data_is_rejected_atomically_without_leaking_input(running, kind):
    client, runtime = running
    data = copy.deepcopy(EXAMPLE)
    if kind == 'missing': del data['categories']
    elif kind == 'unknown': data['PRIVATE_MARKER'] = 'PRIVATE_MARKER'
    elif kind == 'version_string': data['version'] = '1'
    elif kind == 'version_bool': data['version'] = True
    elif kind == 'version_float': data['version'] = 1.0
    elif kind == 'empty': data['name'] = ''
    elif kind == 'unknown_status': data['status'] = 'PRIVATE_MARKER'
    elif kind == 'category_duplicate': data['categories'].append(data['categories'][0])
    elif kind == 'pattern_duplicate': data['patterns'].append(data['patterns'][0])
    elif kind == 'alarm_duplicate':
        alarm = copy.deepcopy(next(p for p in data['patterns'] if p['kind'] == 'alarm'))
        alarm['id'] = 'other_alarm'; data['patterns'].append(alarm)
    elif kind == 'bad_category': data['patterns'][0]['category'] = 'PRIVATE_MARKER'
    elif kind == 'generic': data['patterns'][0]['template'] = '<*>'
    elif kind == 'wrong_kind': data['patterns'][0]['kind'] = 'unknown'
    response = create(client, data)
    assert response.status_code == 422, response.text
    assert response.json()['error']['code'] == 'VALIDATION_ERROR'
    assert 'PRIVATE_MARKER' not in response.text
    with runtime.database.reader() as unit:
        assert unit.scalar('SELECT count(*) FROM error_dictionary') == 0


def test_versions_are_append_only_and_pagination_is_bound_and_detects_changes(running):
    client, runtime = running
    assert create(client).status_code == 201
    for version, status in [(2, 'validated'), (3, 'approved')]:
        assert create(client, {**EXAMPLE, 'version': version, 'status': status}).status_code == 201
    first = client.get('/api/error-dictionaries', params={'limit': 1}).json()
    assert first['items'][0]['version'] == 1
    token = first['page']['next_cursor']
    second = client.get('/api/error-dictionaries', params={'limit': 1, 'cursor': token})
    assert second.json()['items'][0]['version'] == 2
    assert client.get('/api/error-dictionaries', params={'limit': 2, 'cursor': token}).status_code == 400
    approved = client.get('/api/error-dictionaries', params={'status': 'approved'}).json()['items']
    assert [r['version'] for r in approved] == [3]
    assert create(client, {**EXAMPLE, 'version': 4}).status_code == 201
    assert client.get('/api/error-dictionaries', params={'limit': 1, 'cursor': token}).json()['error']['code'] == 'CURSOR_STALE'
    for sql in ["UPDATE error_dictionary SET dictionary_json=dictionary_json", "DELETE FROM error_dictionary",
                "INSERT OR REPLACE INTO error_dictionary SELECT * FROM error_dictionary",
                "INSERT OR IGNORE INTO error_dictionary SELECT * FROM error_dictionary"]:
        with pytest.raises(StorageError):
            runtime.database.write(lambda u: u.execute(sql))
    assert client.put('/api/error-dictionaries/detail?dictionary_version=dummy-errors-v3', json={}).status_code == 405
    assert client.get('/api/error-dictionaries/detail?dictionary_version=dummy-errors-v3').json()['dictionary']['status'] == 'approved'


def test_concurrent_duplicate_registration_has_one_winner(running):
    client, _ = running
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda _: create(client).status_code, range(2)))
    assert sorted(codes) == [201, 409]


@pytest.mark.parametrize('url', ['/api/error-dictionaries?unknown=1', '/api/error-dictionaries?limit=1&limit=2',
    '/api/error-dictionaries?limit=1.0', '/api/error-dictionaries?status=unknown',
    '/api/error-dictionaries/detail', '/api/error-dictionaries/detail?dictionary_version=',
    '/api/error-dictionaries/detail?dictionary_version=x&unknown=1'])
def test_invalid_queries(running, url):
    assert running[0].get(url).status_code == 422


def test_missing_and_session_boundary(running):
    client, _ = running
    assert client.get('/api/error-dictionaries/detail?dictionary_version=missing').status_code == 404
    response = client.get('/api/error-dictionaries', headers={'X-Sherlog-Session': 'invalid'})
    assert response.status_code == 401


def test_new_dictionary_versions_preserve_all_existing_result_and_ai_rows(tmp_path):
    from test_result_preservation import populate, rows, session
    from storage import encode_json
    day = tmp_path / 'logs' / '20261006'; day.mkdir(parents=True)
    (day / 'sequence.log').write_text('synthetic original source\n' * 3, encoding='utf-8')
    with session(tmp_path / 'results') as (client, runtime):
        populate(client, runtime, day)
        report = classify([], ErrorDictionary.model_validate(EXAMPLE)).model_dump(mode='json')
        runtime.database.write(lambda u: u.execute("UPDATE incident SET metrics_json=json_set(metrics_json,'$.error_report',json(?))",
                                                   (encode_json(report),)))
        before = rows(runtime); before.pop('error_dictionary')
        assert create(client).status_code == 201
        assert create(client, {**EXAMPLE, 'version': 2, 'status': 'approved'}).status_code == 201
        after = rows(runtime); assert len(after.pop('error_dictionary')) == 2
        assert after == before


def test_fetched_dictionary_classifies_data_events_without_losing_evidence(running, tmp_path):
    from parsing.models import LogFile
    from parsing.runner import FileJob
    from test_error_dictionary import HEAD, events_of
    client, _ = running
    path = tmp_path / 'Submodule98_18.log'
    path.write_bytes(HEAD + b'ERROR : Timeout Error\r\n')
    events = events_of([FileJob(path, LogFile(source_root='Module1', source_file='20261006/Submodule98_18.log',
        date='20261006', hour=18, log_type='submodule', size=path.stat().st_size, mtime=0), pm='Module1')])
    saved = create(client)
    dictionary = ErrorDictionary.model_validate(client.get(saved.headers['location']).json()['dictionary'])
    report = classify(events, dictionary)
    assert report == classify(events, ErrorDictionary.model_validate(EXAMPLE))
    assert report.known[0].key == 'timeout_error'
    assert report.known[0].event_ids == ['Module1/20261006/Submodule98_18.log:1']
    assert events[0].ts == '2026-10-06T18:03:58.821'
