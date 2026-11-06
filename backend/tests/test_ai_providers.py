"""-193: AI connection over the private bootstrap and start-time provider injection."""
import json
import os
import queue
import secrets
import sys
import threading
import types

import pytest

from api.ai_providers import create_providers
from api.config import AiConnection, LocalConfig
from tests.test_api_process import start_process

KEY = 'sk-PRIVATE-AI-KEY-' + 'x' * 20


@pytest.mark.parametrize('url', ['https://gms.ssafy.io/gmsapi/api.openai.com/v1', 'http://127.0.0.1:8000/v1', 'http://localhost:8000/v1'])
def test_connection_accepts_https_or_loopback_http_and_hides_key(url):
    connection = AiConnection(url, 'gpt-4.1', KEY)
    assert KEY not in repr(connection) and KEY not in repr(LocalConfig('s' * 32, ai=connection))


def test_connection_accepts_the_keyless_in_house_http_endpoint():
    """-287: the in-house LLM is plain http with no key (mentor MM 2026-11-04)."""
    assert AiConnection('http://10.0.0.5:8000/v1', 'in-house-model').api_key == ''
    assert AiConnection('http://10.0.0.5:8000/v1', 'private model 120b').model == 'private model 120b'


@pytest.mark.parametrize('url,model,key', [
    ('http://10.0.0.5:8000/v1', 'm', 'key-1'), ('https://user:pw@host/v1', 'm', ''), ('https://host/v1?key=1', 'm', ''),
    ('ftp://host', 'm', ''), ('https://host', '', ''), ('https://host', 'm', 'has space'), ('https://host', 1, ''),
    ('https://host', ' leading', ''), ('https://host', 'trailing ', ''), ('https://host', 'bad\nmodel', ''),
])
def test_connection_rejects_unsafe_or_malformed_values(url, model, key):
    with pytest.raises(ValueError):
        AiConnection(url, model, key)


def fake_module(monkeypatch, create):
    monkeypatch.setitem(sys.modules, 'fake_ai_provider', types.SimpleNamespace(create_providers=create))
    return 'fake_ai_provider'


def test_no_connection_or_missing_module_keeps_ai_unavailable():
    assert create_providers(None) == {}
    assert create_providers(AiConnection('https://host/v1', 'm'), module='missing_ai_provider_module') == {}


def test_ready_module_receives_connection_and_ports_are_injected(monkeypatch):
    seen, provider = [], object()
    module = fake_module(monkeypatch, lambda connection: seen.append(connection) or {'analysis_provider': provider})
    connection = AiConnection('https://host/v1', 'm', KEY)
    assert create_providers(connection, module=module) == {'analysis_provider': provider}
    assert seen == [connection]


@pytest.mark.parametrize('create', [lambda c: {'other': 1}, lambda c: (_ for _ in ()).throw(RuntimeError(c.api_key))])
def test_broken_module_never_logs_key_and_leaves_ai_unavailable(monkeypatch, caplog, create):
    assert create_providers(AiConnection('https://host/v1', 'm', KEY), module=fake_module(monkeypatch, create)) == {}
    assert 'AI provider unavailable' in caplog.text and KEY not in caplog.text


def run_bootstrap(tmp_path, ai, env=None):
    process = start_process(env=env)
    lines = queue.Queue()
    threading.Thread(target=lambda: [*map(lines.put, process.stdout), lines.put(None)], daemon=True).start()  # None: stdout closed
    try:
        process.stdin.write(json.dumps({'session': secrets.token_urlsafe(32), 'result_directory': str(tmp_path / 'results'), 'ai': ai}) + '\n')
        process.stdin.flush()
        try:
            line = lines.get(timeout=15)  # a rejected bootstrap exits without ready -> None right away, not after 15 s (-350)
        except queue.Empty:
            line = None
        return (json.loads(line) if line else None), process
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except Exception:
            process.kill()
            process.wait(timeout=5)


@pytest.mark.parametrize('ai,expected', [
    ({'base_url': 'https://host/v1', 'model': 'm', 'api_key': KEY}, ['https://host/v1', 'm', True]),
    ({'base_url': 'http://10.0.0.5:8000/v1', 'model': 'm'}, ['http://10.0.0.5:8000/v1', 'm', False]),  # -287 in-house
])
def test_real_process_injects_bootstrap_connection_without_exposing_key(tmp_path, ai, expected):
    package = tmp_path / 'fake' / 'ai' / 'toby'
    package.mkdir(parents=True)
    (package.parent / '__init__.py').write_text('')
    (package / '__init__.py').write_text('')
    marker = tmp_path / 'called.json'
    (package / 'provider.py').write_text(
        'import json\n'
        f'def create_providers(c):\n    open({str(marker)!r}, "w").write(json.dumps([c.base_url, c.model, c.api_key == {KEY!r}]))\n'
        '    return {}\n')
    env = {**os.environ, 'PYTHONPATH': str(tmp_path / 'fake')}
    ready, process = run_bootstrap(tmp_path, ai, env)
    stderr = process.stderr.read()
    assert ready and ready['type'] == 'ready'
    assert json.loads(marker.read_text()) == expected
    assert KEY not in stderr


def test_real_process_starts_without_ai_on_invalid_connection_value(tmp_path):
    ready, process = run_bootstrap(tmp_path, {'base_url': 'http://10.0.0.5/v1', 'model': 'm', 'api_key': KEY})
    stderr = process.stderr.read()
    assert ready and ready['type'] == 'ready'
    assert 'AI connection rejected' in stderr and KEY not in stderr


@pytest.mark.parametrize('ai', [[], {'base_url': 'https://host/v1'}, {'base_url': 'https://host/v1', 'model': 'm', 'extra': KEY}])
def test_real_process_rejects_malformed_connection_fields_without_echoing_them(tmp_path, ai):
    ready, process = run_bootstrap(tmp_path, ai)
    stderr = process.stderr.read()
    assert ready is None and process.returncode == 2
    assert stderr.strip() == 'SHERLOG bootstrap rejected.' and KEY not in stderr
