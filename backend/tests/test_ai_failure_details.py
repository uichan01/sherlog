"""Public diagnostics identify the failing boundary without leaking provider text."""
import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest
import requests

from api.config import AiConnection
from api.errors import ApiError
from api.proposal_models import ProfileProposalRequest
from api.proposal_provider import ProposalProviderFailure
from ai.toby.provider import create_providers
from ai.toby.profile_staged import StagedProfileProposalProvider
from parsing.profile import ParsingProfile
from test_profile_model_provider import provider as http_provider, request
from test_profile_proposals import prepared, body, post, count
from test_profiles_api import running, profile


def diagnostics(response):
    result = response.json()['error']
    assert 'PRIVATE' not in response.text
    return result, {d['field']: d['reason'] for d in result['details']}


def test_initial_staged_budget_failure_precedes_network_and_is_persisted(prepared):
    client, runtime, _, _ = prepared
    impl = StagedProfileProposalProvider(AiConnection('https://invalid/chat', 'private-model'), lambda *args: 22001,
        transport=httpx.MockTransport(lambda req: pytest.fail('No model request is allowed')))
    runtime.proposals.provider = impl
    response = post(client)
    result, details = diagnostics(response)
    assert (response.status_code, result['code']) == (422, 'TOKEN_BUDGET_EXCEEDED')
    assert details['generation.stage'] == 'preparing_input'
    assert details['ai.reason'] == 'TOKEN_BUDGET_EXCEEDED'
    assert '18,000' in result['message'] and '8,000' in result['message']
    saved = runtime.database.settings.result_directory / 'profile-failures' / (result['request_id']+'.json')
    assert json.loads(saved.read_text(encoding='utf-8'))['details'] == result['details']
    assert count(runtime) == 0


@pytest.mark.parametrize('failure,reason', [
    (requests.ConnectionError('PRIVATE URL'), 'AI_TOKENIZER_DOWNLOAD_FAILED'),
    (PermissionError('PRIVATE PATH'), 'AI_TOKENIZER_CACHE_DENIED'),
    (ValueError('PRIVATE CACHE'), 'AI_TOKENIZER_FAILED'),
])
def test_tokenizer_errors_remain_distinct_from_input_budget(prepared, monkeypatch, failure, reason):
    import tiktoken
    client, runtime, _, _ = prepared
    def broken(*args):
        raise failure
    monkeypatch.setattr(tiktoken, 'get_encoding', broken)
    runtime.proposals.provider = create_providers(AiConnection('https://invalid/chat', 'private-model'))['proposal_provider']
    response = post(client)
    result, details = diagnostics(response)
    assert result['code'] == 'AI_UNAVAILABLE' and response.status_code == 503
    assert details['ai.reason'] == reason and details['generation.stage'] == 'preparing_input'
    assert count(runtime) == 0


@pytest.mark.parametrize('status,reason', [(302,'AI_REDIRECT_BLOCKED'),(401,'AI_AUTH_FAILED'),
    (403,'AI_ACCESS_DENIED'),(404,'AI_MODEL_NOT_FOUND'),(429,'AI_RATE_LIMITED'),(503,'AI_SERVER_ERROR'),(400,'AI_REQUEST_REJECTED')])
def test_http_failures_include_only_status_and_reviewed_reason(prepared, status, reason):
    client, runtime, _, _ = prepared
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(status, text='PRIVATE RESPONSE', headers={'Location':'https://PRIVATE/'})
    runtime.proposals.provider = http_provider(handler)
    response = post(client)
    result, details = diagnostics(response)
    assert result['code'] == 'AI_UNAVAILABLE'
    assert details['ai.reason'] == reason and details['ai.http_status'] == str(status)
    assert details['generation.stage'] == 'generating' and details['generation.log_type'] == 'sequence'
    assert len(calls) == 1 and count(runtime) == 0


def test_input_build_exception_does_not_claim_tokenizer_or_network_failure(prepared, monkeypatch):
    client, runtime, _, _ = prepared
    def broken(*args):
        raise RuntimeError('PRIVATE SAMPLE')
    monkeypatch.setattr('ai.toby.profile_staged.settings_messages', broken)
    runtime.proposals.provider = StagedProfileProposalProvider(AiConnection('https://invalid/chat','test'),lambda *args: 20)
    _, details = diagnostics(post(client))
    assert details['ai.reason'] == 'AI_INPUT_INVALID'
    assert details['ai.exception_type'] == 'RuntimeError'


def test_repair_keeps_access_failure_instead_of_schema_failure(prepared):
    _, runtime, _, impl = prepared
    async def repair(*args, **kwargs):
        raise ProposalProviderFailure('AI_ACCESS_DENIED', http_status=403)
    impl.repair = repair
    snapshot = {'module':SimpleNamespace(pm='PM1'), 'aliases':{}}
    with pytest.raises(ApiError) as raised:
        asyncio.run(runtime.proposals._repair_candidate(ProfileProposalRequest.model_validate(body()),
            [request().sample], time.monotonic()+10, snapshot,
            ParsingProfile.model_validate(profile()), [None]*3, [20]*3, {'sequence'}))
    assert raised.value.code == 'AI_UNAVAILABLE'
    assert {d.field:d.reason for d in raised.value.details}['generation.stage'] == 'repairing_full_trial'
    assert 'PRIVATE' not in str(raised.value)


def test_every_worker_failure_survives_public_persistence():
    from ai.toby.failures import FAILURE_CODES
    from api.analysis_repository import public_error
    for code in FAILURE_CODES:
        assert public_error(code).startswith(code + ': ')


def test_output_limit_cut_reply_and_named_worker_failures():
    """-609: a reply cut at the output limit is AI_OUTPUT_LIMIT, and runner errors name the worker that ran."""
    from pathlib import Path
    from ai.toby.failures import failure_code
    from api.catalog_runner import timeout_error
    assert failure_code(ValueError('LLM returned invalid JSON (finish_reason=length, chars=10)')) == 'AI_OUTPUT_LIMIT'
    assert failure_code(ValueError('LLM returned invalid JSON (finish_reason=stop, chars=10)')) == 'AI_RESPONSE_INVALID'
    assert 'PM 후보' in timeout_error(Path('pm_candidate_worker.py')).message
    assert 'AI 후보 규칙' in timeout_error(Path('proposal_check_worker.py')).message
    assert '경로 조회' in timeout_error(Path('catalog_worker.py')).message


def test_crashed_worker_is_named_not_reported_as_a_log_path_problem(tmp_path):
    import asyncio
    from api.catalog_runner import CatalogRunner
    from api.errors import ApiError
    worker = tmp_path / 'api' / 'proposal_check_worker.py'
    worker.parent.mkdir()
    worker.write_text('import sys\nsys.exit(3)\n', encoding='utf-8')
    with pytest.raises(ApiError) as raised:
        asyncio.run(CatalogRunner(timeout=30).run({}, worker=worker))
    assert raised.value.code == 'ROOT_UNAVAILABLE' and 'AI 후보 규칙 검사' in raised.value.message
    assert '경로' not in raised.value.message and '네트워크' not in (raised.value.action or '')
