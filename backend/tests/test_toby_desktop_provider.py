"""Desktop connection bootstrap uses the real factory and isolated auth pipe."""
import json

import pytest

from api.config import AiConnection
from api.ai_providers import create_providers
from ai.toby.incident_analyzer import _api_key, request_audit
from test_analyses_api import BASE, finish
from test_toby_api import model_server
from test_toby_bridge import prepared, base_prepared
from test_profiles_api import running


def test_factory_does_not_download_or_call_model_at_startup(monkeypatch):
    import tiktoken
    monkeypatch.setattr(tiktoken, 'get_encoding', lambda *_: pytest.fail('startup must stay offline'))
    providers = create_providers(AiConnection('https://host/v1', 'gpt-4o', 'private-test-key'))
    assert set(providers) == {'analysis_provider', 'proposal_provider'}
    plan = providers['analysis_provider'].metadata().model_dump()
    assert plan['rounds'] == 10 and 'private-test-key' not in json.dumps(plan)
    private = create_providers(AiConnection('https://host/v1', 'private-model 120b'))
    assert set(private) == {'analysis_provider', 'proposal_provider'}


def test_private_model_uses_the_existing_gpt4o_budget_estimate():
    private = create_providers(AiConnection('https://host/v1', 'private-model 120b'))
    count = private['analysis_provider'].count_tokens
    assert count('private-model 120b', [{'role': 'user', 'content': 'hello world'}]) > 0
    with pytest.raises(ValueError, match='mismatch'):
        count('other-model', [{'role': 'user', 'content': 'hello world'}])


def test_connection_key_is_request_scoped_and_does_not_change_legacy_auth(monkeypatch):
    monkeypatch.setenv('GMS_API_KEY', 'legacy')
    with request_audit([], api_key='desktop'):
        assert _api_key('https://gms.ssafy.io/v1') == 'desktop'
    assert _api_key('https://gms.ssafy.io/v1') == 'legacy'
    with request_audit([], api_key=''):
        assert _api_key('https://gms.ssafy.io/v1') == 'EMPTY'


def test_desktop_key_reaches_only_http_header_via_worker_pipe(prepared, monkeypatch):
    client, runtime, _ = prepared
    key = 'private-pipe-only-test-key'
    monkeypatch.delenv('GMS_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with model_server(headers=True) as (url, calls, _):
        provider = create_providers(AiConnection(url, 'gpt-4o', key))['analysis_provider']
        # No tokenizer download in a unit test. Live UI validation uses the real tokenizer.
        provider.count_tokens = lambda model, messages: 20
        runtime.analyses.provider = provider
        response = client.post(BASE, json={'purpose': 'explanation'})
        assert response.status_code == 202, response.text
        result = finish(client, response.headers['location'])
    assert result['status'] == 'completed'
    assert len(calls) == 3 and all(c.pop('_test_authorization') == f'Bearer {key}' for c in calls)
    assert key not in json.dumps(result) and key not in json.dumps(calls)
    with runtime.database.reader() as unit:
        stored = unit.scalar('SELECT input_json FROM ai_analysis WHERE analysis_id=?', (result['analysis_id'],))
    assert key not in stored
