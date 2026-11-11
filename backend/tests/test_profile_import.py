"""-555: a Windows 7 tool candidate is imported as an AI draft and checked here like the app's own proposal."""
import json

from jsonschema import Draft202012Validator

from test_profiles_api import CONTRACT, MODULE, profile, running


def tool_profile(name='tool', version=1):
    return {**profile(name, version), 'source': 'llm'}


def report():
    return {'tool': 'sherlog-win7-profile', 'pm': 'Module1', 'date': '20261006', 'all_lines_parsed': False,
            'selection': {'attempt': 1, 'reason': 'no_improvement', 'rate': 90.0, 'api_key': 'sk-secret'},
            'full_trial': {'lines': 100, 'unparsed_lines': 10}, 'model': {'sequence': 'in-house'},
            'samples': {'sequence': {'validation': {'rate': 100}}}, 'prompt': 'raw prompt text', 'warnings': ['x']}


def full_check(client, tag, version):
    return client.post('/api/profiles/validate', params={'profile_version': version}, headers={'If-Match': tag},
                       json={'selection': {'module_id': MODULE, 'target_date': '20261006'}, 'full': True,
                             'allow_alarm_unavailable': False})


def test_imported_candidate_is_an_ai_draft_and_passes_the_ai_rule_at_90_percent(running):
    client, runtime, day = running
    (day / 'sequence.log').write_text('[2026-10-06 18:00:00] OK V1\n' * 90 + '[2026-10-06 18:00:01] NEW BAR\n' * 10,
                                      encoding='utf-8')
    saved = client.post('/api/profiles/imports', json={'profile': tool_profile(), 'report': report()})
    assert saved.status_code == 201, saved.text
    assert saved.headers['location'] == '/api/profiles/detail?profile_version=tool-v1'
    record = saved.json()
    Draft202012Validator({'$ref': '#/components/schemas/ProfileRecord', 'components': CONTRACT['components']}).validate(record)
    assert (record['profile']['source'], record['profile']['status'], record['validation']) == ('llm', 'draft', None)
    imported = record['generation']['imported']
    assert imported['from'] == 'win7_profile_tool' and imported['imported_at'].endswith('Z')
    # Only the listed report fields, under imported: nothing reads as this app's own generation or leaks a secret.
    assert set(record['generation']) == {'imported'}
    assert set(imported['tool_report']) == {'tool', 'pm', 'date', 'all_lines_parsed', 'selection', 'full_trial', 'model'}
    assert 'api_key' not in imported['tool_report']['selection'] and 'sk-secret' not in saved.text
    assert 'raw prompt text' not in saved.text
    stored = runtime.profiles.repository.get('tool-v1')['generation_json']
    assert 'sk-secret' not in stored and 'raw prompt text' not in stored

    check = full_check(client, saved.headers['etag'], 'tool-v1')
    assert check.status_code == 200, check.text
    assert check.json()['full_trial']['unparsed_lines'] == 10 and check.json()['full_trial']['can_approve'] is True
    assert 'PARTIAL_PROFILE_ACCEPTED' in check.json()['warnings']
    approved = client.post('/api/profiles/approve', params={'profile_version': 'tool-v1'}, headers={'If-Match': check.headers['etag']})
    assert approved.status_code == 200, approved.text
    assert approved.json()['profile']['status'] == 'approved'

    # The same rules registered by hand stay under the manual rule: every line must be read.
    manual = client.post('/api/profiles', json={'profile': profile('manual-copy')})
    check = full_check(client, manual.headers['etag'], 'manual-copy-v1')
    assert check.json()['full_trial']['can_approve'] is False


def test_import_refuses_other_sources_states_oversize_duplicates_and_extra_input(running):
    client, _, _ = running
    assert client.post('/api/profiles/imports', json={'profile': profile()}).status_code == 422  # manual source
    assert client.post('/api/profiles/imports', json={'profile': {**tool_profile(), 'status': 'approved'}}).status_code == 422
    korean = {'notes': '가' * 22000}  # 22,000 characters but 66,000 UTF-8 bytes: over 64 KiB
    assert client.post('/api/profiles/imports', json={'profile': tool_profile(), 'report': korean}).status_code == 422
    big = {'notes': 'x' * (64 * 1024)}
    assert client.post('/api/profiles/imports', json={'profile': tool_profile(), 'report': big}).status_code == 422
    assert client.post('/api/profiles/imports', json={'profile': tool_profile(), 'extra': 1}).status_code == 422
    assert client.post('/api/profiles/imports', params={'profile_version': 'tool-v1'}, json={'profile': tool_profile()}).status_code == 422
    assert client.post('/api/profiles/imports', json={'profile': tool_profile()}).status_code == 201  # report is optional
    duplicate = client.post('/api/profiles/imports', json={'profile': tool_profile()})
    assert duplicate.status_code == 409 and duplicate.json()['error']['code'] == 'RESOURCE_IN_USE'
    detail = client.get('/api/profiles/detail', params={'profile_version': 'tool-v1'}).json()
    assert detail['generation']['imported']['tool_report'] == {}
    assert json.dumps(detail).count('win7_profile_tool') == 1
