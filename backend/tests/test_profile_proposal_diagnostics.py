"""Actionable public failures and bounded sampling without exposing model text."""
import json

import pytest

from api.errors import ApiError
from api.models import ErrorDetail
from api.proposal_diagnostics import record_failure
from api.proposal_models import ProfileProposalRequest
from api.proposal_provider import InvalidProposalResponse
from test_profile_proposals import prepared, body, post, count
from test_profiles_api import running


def test_provider_diagnostics_survive_http_and_are_recorded_without_raw_content(prepared):
    client, runtime, _, provider = prepared
    provider.failure = InvalidProposalResponse('PRIVATE_RESPONSE', stage='settings', issues=[
        dict(source_file='20261006/sequence.log', problems=['file_pattern_mismatch', 'PRIVATE_REASON'], raw='PRIVATE_LOG'),
        dict(source_file='PRIVATE_SOURCE', problems=['header_mismatch']),
    ])
    response = post(client)
    assert response.status_code == 422, response.text
    result = response.json()['error']
    assert result['details'] == [
        dict(field='generation.stage', reason='settings'),
        dict(field='generation.log_type', reason='sequence'),
        dict(field='samples.files.0', reason='file_pattern_mismatch'),
    ]
    path = runtime.database.settings.result_directory / 'profile-failures' / (result['request_id'] + '.json')
    recorded = json.loads(path.read_text(encoding='utf-8'))
    assert recorded['request_id'] == result['request_id']
    assert recorded['details'] == result['details']
    assert 'PRIVATE' not in response.text + path.read_text(encoding='utf-8')
    assert count(runtime) == 0


def test_unknown_stage_stays_generic(prepared):
    client, _, _, provider = prepared
    provider.failure = InvalidProposalResponse('PRIVATE', stage='PRIVATE', issues=[])
    response = post(client)
    assert response.status_code == 422
    assert response.json()['error']['details'][0]['reason'] == 'schema'
    assert 'PRIVATE' not in response.text


def test_selected_file_capacity_allows_500_and_rejects_501():
    value = body()
    value['samples']['files'] += [dict(source_root='Module1', source_file=f'20261006/extra{i}.log', log_type='sequence') for i in range(497)]
    assert len(ProfileProposalRequest.model_validate(value).samples.files) == 500
    value['samples']['files'].append(dict(source_root='Module1', source_file='20261006/last.log', log_type='sequence'))
    with pytest.raises(ValueError):
        ProfileProposalRequest.model_validate(value)


def test_more_than_twenty_files_reach_provider_and_all_are_validated(prepared):
    client, runtime, day, provider = prepared
    value = body()
    for i in range(19):
        (day / f'sequence_{i}.log').write_bytes((day / 'sequence.log').read_bytes())
        value['samples']['files'].append(dict(source_root='Module1', source_file=f'20261006/sequence_{i}.log', log_type='sequence'))
    def broader(candidate):
        for kind in candidate['log_types']:
            if kind['log_type'] == 'sequence':
                kind['file_patterns'] = [r'^sequence(?:_\d+)?\.log$']
    provider.mutate = broader
    result = post(client, value)
    assert result.status_code == 201, result.text
    assert result.json()['generation']['samples']['sequence']['validation']['total'] == 20
    assert len(provider.requests) == 3 and count(runtime) == 1


def test_oversized_selection_is_explained_before_ai(prepared):
    from api.proposal_limits import FILE_BYTES
    client, _, day, provider = prepared
    with (day / 'sequence.log').open('wb') as stream:
        stream.truncate(FILE_BYTES + 1)
    result = post(client)
    assert result.status_code == 503
    assert result.json()['error']['details'] == [dict(field='samples.files', reason='sample_read_budget')]
    assert not provider.requests


def test_diagnostic_history_is_bounded_and_storage_failure_does_not_replace_api_error(tmp_path):
    error = ApiError(422, 'UNSUPPORTED_PROFILE', 'Checked public failure', details=[ErrorDetail(field='generation.stage', reason='sample')])
    for i in range(103):
        record_failure(str(tmp_path), f'{i:032x}', error)
    assert len(list((tmp_path / 'profile-failures').glob('*.json'))) == 100
    record_failure(tmp_path, '../escape', error)
    blocker = tmp_path / 'blocked'
    blocker.write_text('file', encoding='utf-8')
    record_failure(blocker, 'f' * 32, error)


def test_failure_summary_carries_counts_only_and_reaches_the_public_error(prepared, monkeypatch, tmp_path):
    """-604: the one-line diagnostic is integers and family letters; names and text cannot pass through."""
    from api.proposal_diagnostics import log_failure, summary_details
    summary = dict(total=300, passed=261, probe_total=5, probe_passed=4, calls=41, problems={
        'no_rule_matched': 36, 'wrong_role:function_boundary': 2, 'role_conflict:submodule_is_pm': 1,
        'wrong_capture:PRIVATE_NAME': 4, 'PRIVATE_LOG TEXT': 7, 'identifier_probe:module': 1})
    assert [d.model_dump() for d in summary_details(summary)] == [
        dict(field='generation.summary', reason='t=300;p=261;pt=5;pp=4;c=41;N=36;R=3;W=4;I=1;M=7')]
    assert [d.reason for d in summary_details(dict(total=14647, passed=14524, unparsed=120, partial=3, repairs=5))] == [
        't=14647;p=14524;u=120;q=3;a=5']
    assert summary_details(None) == [] and summary_details(dict(passed=1)) == [] and summary_details(dict(total='x', passed=1)) == []

    client, runtime, _, provider = prepared
    provider.failure = InvalidProposalResponse('PRIVATE_RESPONSE', stage='sample', summary=summary, issues=[
        dict(source_file='20261006/sequence.log', problems=['no_rule_matched'], raw='PRIVATE_LOG')])
    result = post(client).json()['error']
    assert result['details'][:3] == [
        dict(field='generation.stage', reason='sample'), dict(field='generation.log_type', reason='sequence'),
        dict(field='generation.summary', reason='t=300;p=261;pt=5;pp=4;c=41;N=36;R=3;W=4;I=1;M=7')]
    assert 'PRIVATE' not in json.dumps(result, ensure_ascii=False)
    recorded = (runtime.database.settings.result_directory / 'profile-failures' / (result['request_id'] + '.json')).read_text(encoding='utf-8')
    assert 't=300;p=261' in recorded and 'PRIVATE' not in recorded

    # -605: through the real writer. A count key equal to a record field (`t`) used to drop the line silently.
    logs = tmp_path / 'logs'
    monkeypatch.setenv('SHERLOG_DEBUG_LOG_DIR', str(logs))
    log_failure(ApiError(422, 'UNSUPPORTED_PROFILE', 'x', details=[ErrorDetail(**d) for d in result['details']]))
    log_failure(ApiError(422, 'UNSUPPORTED_PROFILE', 'x', details=[ErrorDetail(field='generation.stage', reason='schema')]))
    lines = [json.loads(line) for path in logs.glob('sherlog-debug-*.log') for line in path.read_text(encoding='utf-8').splitlines()]
    assert [{key: line[key] for key in ('ev', 'code', 'stage', 'kind', 'counts')} for line in lines] == [
        dict(ev='ai_profile_failed', code='UNSUPPORTED_PROFILE', stage='sample', kind='sequence',
             counts=dict(t=300, p=261, pt=5, pp=4, c=41, N=36, R=3, W=4, I=1, M=7)),
        dict(ev='ai_profile_failed', code='UNSUPPORTED_PROFILE', stage='schema', kind='other', counts={})]
    assert all(isinstance(line['t'], str) for line in lines)  # the record's own time field is intact


@pytest.mark.parametrize('part,shown', [('finish_reason:eos', 'finish_reason:eos'), ('reasoning_only', 'reasoning_only'),
                                        ('PRIVATE server text', None)])
def test_broken_reply_part_is_a_public_detail_and_a_debug_log_field(prepared, monkeypatch, tmp_path, part, shown):
    """-607: the screen states which part of the reply broke; anything but a fixed code is dropped."""
    from api.proposal_diagnostics import log_failure
    client, runtime, _, provider = prepared
    provider.failure = InvalidProposalResponse('PRIVATE_RESPONSE', reason='response_envelope_invalid', detail=part)
    result = post(client).json()['error']
    details = {d['field']: d['reason'] for d in result['details']}
    assert details['ai.validation'] == 'response_envelope_invalid'
    assert details.get('ai.envelope') == shown
    assert 'PRIVATE' not in json.dumps(result, ensure_ascii=False)
    logs = tmp_path / 'logs'
    monkeypatch.setenv('SHERLOG_DEBUG_LOG_DIR', str(logs))
    log_failure(ApiError(422, result['code'], 'x', details=[ErrorDetail(**d) for d in result['details']]))
    line = json.loads(next(logs.glob('sherlog-debug-*.log')).read_text(encoding='utf-8'))
    assert line['envelope'] == (shown.replace(':', '.') if shown else None)
