"""Real HTTP/file/SQLite tests with synthetic profiles and temporary folders."""
from concurrent.futures import ThreadPoolExecutor
import copy
import errno
import json
from pathlib import Path
import re
import secrets
import threading

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from api import LocalConfig, create_app
from api.errors import ApiError
from api import settings_store
from api.settings_models import Settings

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = json.loads((ROOT / 'docs/api/API_CONTRACT.json').read_text(encoding='utf-8'))
PROFILE = json.loads((ROOT / 'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))


@pytest.fixture
def running(tmp_path):
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path)
    app = create_app(config)
    with TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}) as client:
        yield client, app.state.runtime, config


def read(client):
    result = client.get('/api/settings')
    assert result.status_code == 200
    return result.json(), result.headers['etag']


@pytest.mark.parametrize('legacy', [False, True])
def test_legacy_ai_switch_is_discarded_in_files_api_and_snapshots(running, legacy):
    client, runtime, _ = running
    body, _ = read(client)
    body['defaults']['ai_enabled'] = legacy
    runtime.settings.store.path.write_text(json.dumps(body), encoding='utf-8')
    loaded, tag = read(client)
    assert 'ai_enabled' not in loaded['defaults']
    assert loaded['retention_count'] == body['retention_count']
    # The same Policy is used when old immutable job snapshots are read.
    from api.settings_models import Policy
    assert Policy.model_validate(body['defaults']).model_dump() == loaded['defaults']
    saved = put(client, body, tag)
    assert saved.status_code == 200, saved.text
    assert 'ai_enabled' not in saved.json()['defaults']
    assert 'ai_enabled' not in json.loads(runtime.settings.store.path.read_text())['defaults']
    assert 'ai_enabled' not in Policy.model_json_schema()['properties']


def module(pm='Module1', equipment='EQ1', module_id=None, aliases=()):
    return {'module_id': module_id, 'equipment_id': equipment, 'pm': pm, 'aliases': list(aliases),
            'root': {'path_template': r'D:\SYNTHETIC\{날짜}' + '\\' + pm, 'source_type': 'SYNTHETIC', 'masking_scope': 'synthetic'},
            'default_profile_version': None, 'default_baselines': []}


def configured(client):
    body, tag = read(client)
    body['modules'] = [module()]
    return body, tag


def put(client, body, tag):
    return client.put('/api/settings', json=body, headers={'If-Match': tag})


def registered(client):
    """Save one module and return the server's copy, which carries the issued module_id."""
    body, tag = configured(client)
    saved = put(client, body, tag)
    assert saved.status_code == 200, saved.text
    return saved.json(), saved.headers['etag']


def error(response, status, code):
    assert response.status_code == status, response.text
    Draft202012Validator({'$ref': '#/components/schemas/ErrorResponse', 'components': CONTRACT['components']}).validate(response.json())
    assert response.json()['error']['code'] == code
    assert response.json()['error']['request_id'] == response.headers['x-request-id']


def seed_references(database, module_id):
    def save(unit):
        for name, status in [('approved', 'approved'), ('other', 'approved'), ('draft', 'draft')]:
            profile = {**PROFILE, 'name': name, 'status': status, 'version': 4}  # 키의 -v4와 맞춘다
            unit.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)',
                         (name + '-v4', json.dumps(profile)))
        # b2 belongs to another module (e.g. the same PM name in another equipment).
        for key, profile, owner, version in [('b1', 'approved-v4', module_id, 1), ('b2', 'approved-v4', 'other-module', 1), ('b3', 'other-v4', module_id, 2)]:
            unit.execute('INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json) VALUES (?,?,?,?,?,?,?)',
                         (key, profile, owner, 'synthetic', 'PROC', version, '{}'))
    database.write(save)


def test_first_install_empty_settings_are_real_contract_and_have_strong_etag(running):
    client, runtime, config = running
    body, tag = read(client)
    assert body['modules'] == [] and body['default_module_id'] is None and body['alarm_roots'] == {}
    assert body['result_directory'] == str(config.result_directory)
    assert 'ai_enabled' not in body['defaults']
    assert re.fullmatch(r'"[0-9a-f]{64}"', tag)
    Draft202012Validator({'$ref': '#/components/schemas/Settings', 'components': CONTRACT['components']}).validate(body)
    assert runtime.settings.store.path.is_file()
    assert client.get('/api/health').status_code == 200


@pytest.mark.parametrize('metadata', [{}, {'source_type': 'REAL'}, {'masking_scope': ''}])
def test_equipment_roots_allow_omitted_source_and_masking_for_modules_and_alarms(running, metadata):
    client, runtime, _ = running
    body, tag = configured(client)
    body['modules'][0]['root'] = {'path_template': r'D:\SYNTHETIC\{날짜}\PM1', **metadata}
    body['alarm_roots'] = {'EQ1': {'path_template': r'D:\SYNTHETIC\Alarm\{날짜}.log', **metadata}}
    response = put(client, body, tag)
    assert response.status_code == 200
    saved = response.json()
    body['modules'][0]['alarm_root'] = {'path_template': r'D:\SYNTHETIC\PM1_alarm\{날짜}.log', **metadata}  # -234
    response = put(client, body, response.headers['etag'])
    assert response.status_code == 200, response.text
    saved = response.json()
    for root in (saved['modules'][0]['root'], saved['alarm_roots']['EQ1'], saved['modules'][0]['alarm_root']):
        assert root['source_type'] == 'REAL'
        assert root['masking_scope'] == ''
    Draft202012Validator({'$ref': '#/components/schemas/Settings', 'components': CONTRACT['components']}).validate(saved)
    assert read(client)[0] == saved
    snapshot = runtime.settings.capture(saved['modules'][0]['module_id'])
    assert snapshot['roots']['Module1']['source_type'] == 'REAL'


@pytest.mark.parametrize('source', ['REAL_MASKED', 'MENTOR_DUMMY', 'SYNTHETIC'])
def test_legacy_root_provenance_is_not_relabelled_by_loading_or_policy_save(running, source):
    client, runtime, _ = running
    body, tag = configured(client)
    body['modules'][0]['root'].update(source_type=source, masking_scope='기존 설명')
    response = put(client, body, tag)
    assert response.status_code == 200
    before = runtime.settings.store.path.read_bytes()
    saved, tag = read(client)
    assert runtime.settings.store.path.read_bytes() == before
    saved['retention_count'] = 30
    response = put(client, saved, tag)
    assert response.status_code == 200
    assert response.json()['modules'][0]['root'] == body['modules'][0]['root']


def test_roundtrip_survives_restart_and_unicode_is_not_renamed(tmp_path):
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path)
    app = create_app(config)
    with TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}) as client:
        body, tag = configured(client)
        body['modules'][0]['root']['masking_scope'] = '한글 합성 로그'
        saved = put(client, body, tag)
        assert saved.status_code == 200 and saved.headers['etag'] != tag
        body['modules'][0]['module_id'] = saved.json()['modules'][0]['module_id']
        body['modules'][0]['alarm_root'] = None  # -234: optional, the server fills null
        assert saved.json() == body
        assert put(client, body, saved.headers['etag']).headers['etag'] == saved.headers['etag']
        assert app.state.runtime.settings.store.load().model_dump(mode='json') == body
    with TestClient(create_app(config), base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}) as restarted:
        assert read(restarted) == (body, saved.headers['etag'])


@pytest.mark.parametrize('number', ['NaN', 'Infinity', '1e999'])
def test_nonfinite_policy_numbers_are_rejected_without_echoing_request(running, number):
    client, _, _ = running
    body, tag = configured(client)
    text = json.dumps(body).replace('"deviation_percent": 5.0', '"deviation_percent": ' + number)
    response = client.put('/api/settings', content=text, headers={'If-Match': tag, 'Content-Type': 'application/json'})
    error(response, 422, 'VALIDATION_ERROR')
    assert number not in response.text and read(client)[1] == tag


@pytest.mark.parametrize('tag', [None, '', 'old-tag', '*', 'W/"weak"', '"a", "b"'])
def test_edit_preconditions_preserve_file(running, tag):
    client, runtime, _ = running
    body, _ = configured(client)
    before = runtime.settings.store.path.read_bytes()
    response = client.put('/api/settings', json=body, headers={} if tag is None else {'If-Match': tag})
    error(response, 428 if tag is None else 412, 'IF_MATCH_REQUIRED' if tag is None else 'EDIT_CONFLICT')
    assert runtime.settings.store.path.read_bytes() == before


def test_duplicate_if_match_is_rejected_and_stale_editor_cannot_overwrite(running):
    client, _, _ = running
    body, tag = configured(client)
    error(client.put('/api/settings', json=body, headers=[('If-Match', tag)] * 2), 412, 'EDIT_CONFLICT')
    assert put(client, body, tag).status_code == 200
    body['retention_count'] = 37
    error(put(client, body, tag), 412, 'EDIT_CONFLICT')
    assert read(client)[0]['retention_count'] == 20


@pytest.mark.parametrize('field,value', [
    ('retention_count', 0), ('retention_count', True), ('retention_count', '20'),
    ('remember_last_selection', 1), ('defaults.max_evidence_lines', 1001),
    ('defaults.max_evidence_lines', False), ('defaults.missing_end_minutes', 0),
    ('defaults.deviation_percent', 101), ('defaults.ai_enabled', 'true'),
    ('modules', None), ('result_directory', ''), ('alarm_roots', None), ('alarm_roots', {'EQ1': {}}),
    ('modules.0.default_profile_version', ''), ('modules.0.default_baselines', ['']),
    ('modules.0.module_id', ''), ('modules.0.equipment_id', ''), ('modules.0.aliases', ['']),
    ('modules.0.root.source_type', 'UNKNOWN'),
])
def test_strict_nested_types_and_bounds(running, field, value):
    client, runtime, _ = running
    body, tag = configured(client)
    before = runtime.settings.store.path.read_bytes()
    current = body
    keys = field.split('.')
    for key in keys[:-1]:
        current = current[int(key)] if isinstance(current, list) else current[key]
    current[keys[-1]] = value
    error(put(client, body, tag), 422, 'VALIDATION_ERROR')
    assert runtime.settings.store.path.read_bytes() == before


@pytest.mark.parametrize('change', ['duplicate_pm', 'default_module', 'alias_overrides_pm', 'duplicate_alias', 'alias_is_own_pm',
                                  'blank_alias', 'blank_equipment', 'forged_module_id', 'alarm_unknown_equipment',
                                  'reserved_pm', 'unsupported_rules', 'duplicate_baselines', 'module_alarm_relative'])
def test_cross_field_validation_does_not_publish_partial_settings(running, change):
    client, _, _ = running
    body, tag = configured(client)
    if change == 'duplicate_pm':
        other = copy.deepcopy(body['modules'][0]); other['root']['masking_scope'] = 'different'
        body['modules'].append(other)
    elif change == 'default_module': body['default_module_id'] = 'missing'
    elif change == 'alias_overrides_pm':
        body['modules'].append(module('Module2')); body['modules'][0]['aliases'] = ['Module2']
    elif change == 'duplicate_alias':
        body['modules'].append(module('Module2', aliases=['PM6'])); body['modules'][0]['aliases'] = ['PM6']
    elif change == 'alias_is_own_pm': body['modules'][0]['aliases'] = ['Module1']
    elif change == 'blank_alias': body['modules'][0]['aliases'] = [' ']
    elif change == 'blank_equipment': body['modules'][0]['equipment_id'] = ' '
    elif change == 'forged_module_id': body['modules'][0]['module_id'] = 'client-made'
    elif change == 'alarm_unknown_equipment': body['alarm_roots'] = {'EQ9': body['modules'][0]['root']}
    elif change == 'reserved_pm': body['modules'][0]['pm'] = 'alarm'
    elif change == 'unsupported_rules': body['defaults']['rules_version'] = 'future-rules'
    elif change == 'duplicate_baselines': body['modules'][0]['default_baselines'] = ['b1', 'b1']
    elif change == 'module_alarm_relative': body['modules'][0]['alarm_root'] = {'path_template': r'alarm\{날짜}.log'}
    error(put(client, body, tag), 422, 'VALIDATION_ERROR')
    assert read(client)[1] == tag


def test_same_pm_in_other_equipment_gets_its_own_stable_id_and_scope(running):
    client, runtime, _ = running
    body, tag = read(client)
    body['modules'] = [module('Module1', 'EQ1', aliases=['PM6']), module('Module1', 'EQ2', aliases=['PM6'])]
    body['alarm_roots'] = {'EQ2': {'path_template': r'D:\SYNTHETIC\ALARM2\{날짜}', 'source_type': 'SYNTHETIC', 'masking_scope': 'synthetic'}}
    saved = put(client, body, tag)
    assert saved.status_code == 200, saved.text
    first, second = saved.json()['modules']
    assert first['module_id'] and second['module_id'] and first['module_id'] != second['module_id']
    # Alarm root and aliases never leak across equipment.
    assert 'alarm' not in runtime.settings.capture(first['module_id'])['roots']
    other = runtime.settings.capture(second['module_id'])
    assert other['roots']['alarm']['path_template'].endswith(r'ALARM2\{날짜}') and other['pm_aliases'] == {'PM6': 'Module1'}
    # Rename + path change keep the ID; the ID is what history links to.
    body = saved.json()
    body['modules'][0].update(pm='Module1A', root={**body['modules'][0]['root'], 'path_template': r'D:\MOVED\{날짜}'})
    renamed = put(client, body, saved.headers['etag'])
    assert renamed.status_code == 200 and renamed.json()['modules'][0]['module_id'] == first['module_id']
    # Moving a module to another equipment would re-attribute its alarm lines: register anew instead.
    body = renamed.json()
    body['modules'][0]['equipment_id'] = 'EQ2'
    error(put(client, body, renamed.headers['etag']), 422, 'VALIDATION_ERROR')
    error(client.get('/api/modules/files', params={'module_id': 'Module1', 'target_date': '20261006'}), 404, 'RESOURCE_NOT_FOUND')


@pytest.mark.parametrize('path', [r'D:\logs\Module1', r'D:\{날짜}\{날짜}', r'relative\{날짜}',
    r'D:\{날짜}\{other}', r'D:\..\{날짜}', r'\\?\C:\{날짜}', r'file://server/{날짜}',
    r'\\user:secret@host\share\{날짜}', r'D:\{날짜}\bad\x00'.replace('\\x00', '\0')])
def test_bad_root_templates_are_rejected_without_touching_paths(running, path):
    client, _, _ = running
    body, tag = configured(client)
    body['modules'][0]['root']['path_template'] = path
    error(put(client, body, tag), 422, 'VALIDATION_ERROR')
    assert read(client)[1] == tag


def test_network_log_root_is_allowed_but_access_status_cannot_be_forged(running):
    client, _, _ = running
    body, tag = configured(client)
    body['modules'][0]['root']['path_template'] = r'\\synthetic-server\logs\{날짜}\PM1'
    body['modules'][0]['aliases'] = ['PM6']
    response = put(client, body, tag)
    assert response.status_code == 200
    tag = response.headers['etag']
    body['modules'][0]['root']['available'] = True
    error(put(client, body, tag), 422, 'VALIDATION_ERROR')
    assert 'available' not in read(client)[0]['modules'][0]['root']


@pytest.mark.parametrize('profile,baselines,code', [('missing', [], 'PROFILE_NOT_APPROVED'),
    ('draft-v4', [], 'PROFILE_NOT_APPROVED'), ('approved-v4', ['missing'], 'BASELINE_SCOPE_MISMATCH'),
    ('approved-v4', ['b2'], 'BASELINE_SCOPE_MISMATCH'), ('approved-v4', ['b3'], 'BASELINE_SCOPE_MISMATCH'),
    (None, ['b1'], 'BASELINE_SCOPE_MISMATCH')])
def test_default_references_require_approved_profile_and_matching_baseline_scope(running, profile, baselines, code):
    client, runtime, _ = running
    body, tag = registered(client)
    seed_references(runtime.database, body['modules'][0]['module_id'])
    body['modules'][0].update(default_profile_version=profile, default_baselines=baselines)
    error(put(client, body, tag), 409, code)
    assert read(client)[1] == tag


def test_valid_defaults_and_last_pm_deletion(running):
    client, runtime, _ = running
    body, tag = registered(client)
    seed_references(runtime.database, body['modules'][0]['module_id'])
    body['modules'][0].update(default_profile_version='approved-v4', default_baselines=['b1'])
    body['default_module_id'] = body['modules'][0]['module_id']
    response = put(client, body, tag)
    assert response.status_code == 200
    # -351: the last PM can be deleted (-67 refused it), but a default that still names it is refused and nothing is written
    tag = response.headers['etag']
    body['modules'] = []
    stale = put(client, body, tag)
    error(stale, 422, 'VALIDATION_ERROR')
    assert stale.json()['error']['details'][0]['field'] == 'default_module_id'
    assert read(client)[1] == tag
    body['default_module_id'] = None
    deleted = put(client, body, tag)
    assert deleted.status_code == 200, deleted.text
    saved, _ = read(client)
    assert saved['modules'] == [] and saved['default_module_id'] is None


def test_edits_apply_to_future_snapshots_and_never_mutate_active_job(running):
    client, runtime, _ = running
    body, tag = registered(client)
    module_id = body['modules'][0]['module_id']
    seed_references(runtime.database, module_id)
    captured = runtime.settings.capture(module_id)
    original = copy.deepcopy(captured)
    runtime.database.write(lambda unit: unit.execute(
        'INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at) VALUES (?,?,?,?,?,?,?)',
        ('active', 'approved-v4', module_id, '20261027', 'queued', json.dumps(captured), '2026-10-27T00:00:00Z')))
    body['modules'][0]['root'].update(path_template=r'D:\NEW_SYNTHETIC\{날짜}', source_type='REAL_MASKED', masking_scope='unknown')
    body['modules'][0]['aliases'] = ['PM6']
    body['defaults']['deviation_percent'] = 15
    updated = put(client, body, tag)
    assert updated.status_code == 200
    next_snapshot = runtime.settings.capture(module_id)
    assert next_snapshot['roots']['Module1']['path_template'] != original['roots']['Module1']['path_template']
    assert next_snapshot['roots']['Module1']['source_type'] == 'REAL_MASKED'
    assert next_snapshot['pm_aliases'] == {'PM6': 'Module1'} and captured == original
    next_snapshot['roots']['Module1']['masking_scope'] = 'caller mutation'
    assert read(client)[0]['modules'][0]['root']['masking_scope'] == 'unknown'
    with runtime.database.reader() as reader:
        assert reader.fetchone('SELECT config_json FROM analysis_job', json_columns={'config_json': dict})['config_json'] == original
        assert reader.fetchall('PRAGMA foreign_key_check') == []
    body['result_directory'] += '-moved'
    error(put(client, body, updated.headers['etag']), 409, 'RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION')


def test_result_location_is_chosen_in_bootstrap_and_cannot_rebind_even_empty_db(running):
    client, _, _ = running
    body, tag = read(client)
    body['result_directory'] += '-new'
    error(put(client, body, tag), 409, 'RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION')
    assert not Path(body['result_directory']).exists()


def test_two_concurrent_http_editors_with_same_etag_only_one_wins(running):
    client, _, _ = running
    body, tag = configured(client)
    barrier = threading.Barrier(2)
    def edit(number):
        value = copy.deepcopy(body); value['retention_count'] = number
        barrier.wait(timeout=5)
        return put(client, value, tag)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(edit, (31, 32)))
    assert sorted(r.status_code for r in responses) == [200, 412]
    winner = next(r for r in responses if r.status_code == 200)
    assert read(client) == (winner.json(), winner.headers['etag'])


@pytest.mark.parametrize('point,number', [('fsync', errno.ENOSPC), ('replace', errno.EACCES)])
def test_failed_save_keeps_old_file_etag_and_removes_temporary_file(running, monkeypatch, point, number):
    client, runtime, _ = running
    body, tag = configured(client)
    before = runtime.settings.store.path.read_bytes()
    def fail(*args): raise OSError(number, 'PRIVATE_PATH_KEY_LOG')
    with monkeypatch.context() as patch:
        patch.setattr(settings_store.os, point, fail)
        response = put(client, body, tag)
    error(response, 500, 'SETTINGS_WRITE_FAILED')
    assert 'PRIVATE' not in response.text
    assert runtime.settings.store.path.read_bytes() == before and read(client)[1] == tag
    assert not list(runtime.settings.store.path.parent.glob('.sherlog-settings-*.tmp'))


@pytest.mark.parametrize('bad', [b'{broken-private-key', b'null', b'{"modules":[],"modules":[]}', b'[]'])
def test_corrupt_file_is_not_replaced_with_defaults_on_startup(tmp_path, bad):
    path = tmp_path / 'sherlog-settings.json'; path.write_bytes(bad)
    config = LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path)
    with pytest.raises(ApiError):
        with TestClient(create_app(config)):
            pass
    assert path.read_bytes() == bad


def test_runtime_corruption_or_missing_file_is_reported_and_never_reset(running):
    client, runtime, _ = running
    path = runtime.settings.store.path
    path.write_text('{"private":"PRIVATE_KEY_LOG"', encoding='utf-8')
    error(client.get('/api/settings'), 500, 'SETTINGS_INVALID')
    assert path.read_text(encoding='utf-8').startswith('{"private"')
    path.unlink()
    error(client.get('/api/settings'), 500, 'SETTINGS_UNAVAILABLE')
    assert not path.exists()


def test_query_body_auth_and_schema_boundaries(running):
    client, _, _ = running
    body, tag = configured(client)
    error(client.get('/api/settings?unexpected=1'), 422, 'VALIDATION_ERROR')
    error(client.request('GET', '/api/settings', content=b'{}'), 422, 'VALIDATION_ERROR')
    error(client.put('/api/settings?unexpected=1', json=body, headers={'If-Match': tag}), 422, 'VALIDATION_ERROR')
    for method in ('GET', 'PUT'):
        response = client.request(method, '/api/settings', headers={'X-Sherlog-Session': 'wrong'}, json=body)
        error(response, 401, 'SESSION_REQUIRED')
    schema = client.get('/api/openapi.json').json()
    operation = schema['paths']['/api/settings']['put']
    assert operation['parameters'][0] == {'name': 'If-Match', 'in': 'header', 'required': True, 'schema': {'type': 'string', 'minLength': 1}}
    assert 'ETag' in operation['responses']['200']['headers']
