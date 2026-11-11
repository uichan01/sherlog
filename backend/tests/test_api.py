"""HTTP behavior against the published contract; no DATA or user DB mutation."""
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import secrets

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from api import LocalConfig, create_app
from api.errors import ApiError
from api.models import ApiModel, Health
from api.runtime import PlatformRuntime, get_runtime
from storage import StorageError
from storage.database import SCHEMA_VERSION

CONTRACT = json.loads((Path(__file__).resolve().parents[2] / 'docs/api/API_CONTRACT.json').read_text(encoding='utf-8'))


@pytest.fixture
def config(tmp_path):
    return LocalConfig(session_token=secrets.token_urlsafe(32), result_directory=tmp_path)


def client_for(app, config, **kwargs):
    return TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': config.session_token}, **kwargs)


def assert_error(response, status, code):
    assert response.status_code == status
    payload = response.json()
    Draft202012Validator({'$ref': '#/components/schemas/ErrorResponse', 'components': CONTRACT['components']}).validate(payload)
    assert payload['error']['code'] == code
    assert payload['error']['request_id'] == response.headers['x-request-id']
    return payload


def test_health_and_runtime_schema_match_implemented_contract(config):
    app = create_app(config)
    with client_for(app, config) as client:
        response = client.get('/api/health')
        assert response.status_code == 200 and response.json() == {'status': 'ok'}
        Draft202012Validator({'$ref': '#/components/schemas/Health', 'components': CONTRACT['components']}).validate(response.json())
        schema = client.get('/api/openapi.json').json()
        assert set(schema['paths']) == {'/api/health', '/api/settings', '/api/modules/check',
                                       '/api/error-dictionaries', '/api/error-dictionaries/detail',
                                       '/api/modules/path-template', '/api/modules/pm-candidates', '/api/modules/discover', '/api/modules/dates', '/api/modules/files',
                                       '/api/profiles','/api/profiles/detail','/api/profiles/draft',
                                       '/api/profiles/validate','/api/profiles/approve','/api/profiles/proposals','/api/profiles/proposals/progress','/api/profiles/imports',
                                       '/api/jobs','/api/jobs/{job_id}','/api/jobs/{job_id}/cancel','/api/jobs/{job_id}/files',
                                       '/api/jobs/{job_id}/event','/api/jobs/{job_id}/source',
                                       '/api/jobs/{job_id}/executions','/api/jobs/{job_id}/executions/{execution_id}',
                                       '/api/jobs/{job_id}/incidents','/api/jobs/{job_id}/incidents/{incident_id}',
                                       '/api/jobs/{job_id}/incidents/{incident_id}/feedback',
                                       '/api/jobs/{job_id}/incidents/{incident_id}/analyses','/api/jobs/{job_id}/analyses/{analysis_id}',
                                       '/api/jobs/{job_id}/analyses/{analysis_id}/cancel',
                                       '/api/jobs/{job_id}/summary','/api/jobs/{job_id}/timeline','/api/jobs/{job_id}/timeline/overview',
                                       '/api/normal-baselines/parameters','/api/normal-baselines','/api/normal-baselines/preview','/api/normal-baselines/{baseline_id}',
                                       '/api/normal-baselines/{baseline_id}/compare','/api/comparisons/modules',
                                       '/api/comparisons/patches'}
        assert schema['paths']['/api/health']['get']['operationId'] == 'getHealth'
        assert schema['paths']['/api/health']['get']['security'] == [{'LocalSession': []}]
        assert schema['components']['securitySchemes']['LocalSession']['name'] == 'X-Sherlog-Session'


@pytest.mark.parametrize('token', [None, '', 'wrong-session', b'\xff'])
def test_missing_or_invalid_session_uses_common_401(config, token):
    with client_for(create_app(config), config) as client:
        headers = {} if token is None else {'X-Sherlog-Session': token}
        client.headers.pop('X-Sherlog-Session')
        assert_error(client.get('/api/health', headers=headers), 401, 'SESSION_REQUIRED')


def test_duplicate_session_headers_are_rejected(config):
    with client_for(create_app(config), config) as client:
        assert_error(client.get('/api/health', headers=[('X-Sherlog-Session', config.session_token)] * 2), 401, 'SESSION_REQUIRED')


@pytest.mark.parametrize('headers,code', [
    ({'Host': 'example.com'}, 'HOST_NOT_ALLOWED'),
    ({'Host': '127.0.0.1.evil.test'}, 'HOST_NOT_ALLOWED'),
    ({'Host': '127.0.0.1:0'}, 'HOST_NOT_ALLOWED'),
    ({'Host': '127.0.0.1:99999'}, 'HOST_NOT_ALLOWED'),
    ({'Origin': 'https://example.com'}, 'ORIGIN_NOT_ALLOWED'),
    ({'Origin': 'http://127.0.0.1'}, 'ORIGIN_NOT_ALLOWED'),
    ({'Origin': 'null'}, 'ORIGIN_NOT_ALLOWED'),
])
def test_host_and_browser_origin_are_rejected(config, headers, code):
    with client_for(create_app(config), config) as client:
        response = client.get('/api/health', headers=headers)
        assert_error(response, 403, code)
        assert 'access-control-allow-origin' not in response.headers


def test_unimplemented_routes_and_methods_are_not_success_mocks(config):
    with client_for(create_app(config), config) as client:
        assert_error(client.post('/api/comparisons/unknown'), 404, 'RESOURCE_NOT_FOUND')
        assert_error(client.put('/api/jobs'), 405, 'METHOD_NOT_ALLOWED')
        method_error = client.post('/api/health')
        assert_error(method_error, 405, 'METHOD_NOT_ALLOWED')
        assert method_error.headers['allow'] == 'GET'
        assert_error(client.get('/docs'), 404, 'RESOURCE_NOT_FOUND')
        client.headers.pop('X-Sherlog-Session')
        assert_error(client.get('/api/openapi.json'), 401, 'SESSION_REQUIRED')


def test_unknown_query_body_and_framework_validation_are_safe(config):
    app = create_app(config)

    class Input(ApiModel):
        count: int

    @app.post('/api/test-input')
    def input_route(payload: Input):
        return payload

    marker = 'PRIVATE_LOG_OR_KEY'
    with client_for(app, config) as client:
        responses = [
            client.get('/api/health', params={'unexpected': marker}),
            client.request('GET', '/api/health', json={'secret': marker}),
            client.post('/api/test-input', json={'count': marker}),
            client.post('/api/test-input', json={'count': '1'}),
            client.post('/api/test-input', json={'count': 1, marker: marker}),
            client.post('/api/test-input', content=marker + '{', headers={'content-type': 'application/json'}),
        ]
        for response in responses:
            assert_error(response, 422, 'VALIDATION_ERROR')
            assert marker not in response.text and config.session_token not in response.text


def test_unexpected_exception_is_redacted_and_request_ids_correlate(config, caplog):
    app = create_app(config)
    marker = 'PRIVATE_STACK_LOG_OR_KEY'

    @app.get('/api/test-crash')
    def crash():
        raise RuntimeError(marker + config.session_token)

    caplog.set_level(logging.INFO, logger='sherlog.api')
    with client_for(app, config) as client:
        response = client.get('/api/test-crash', headers={'X-Request-ID': marker})
        assert_error(response, 500, 'INTERNAL_ERROR')
        assert marker not in response.text and config.session_token not in response.text
        request_id = response.headers['x-request-id']
        records = [r.getMessage() for r in caplog.records if r.name == 'sherlog.api']
        assert records == [f'request_id={request_id} status=500']
        assert client.get('/api/health').status_code == 200
        assert client.get('/api/health').headers['x-request-id'] != request_id


def test_framework_exception_detail_is_not_public(config):
    app = create_app(config)

    @app.get('/api/test-http-error')
    def fail():
        raise HTTPException(404, detail=config.session_token, headers={'X-Secret': config.session_token})

    with client_for(app, config) as client:
        response = client.get('/api/test-http-error')
        assert_error(response, 404, 'RESOURCE_NOT_FOUND')
        assert config.session_token not in response.text and 'x-secret' not in response.headers


def test_runtime_injection_and_not_ready_status(config):
    app = create_app(config)
    app.dependency_overrides[get_runtime] = lambda: PlatformRuntime(ready=False)
    with client_for(app, config) as client:
        payload = assert_error(client.get('/api/health'), 503, 'NOT_READY')
        assert payload['error']['retryable'] is True
    app.dependency_overrides.clear()
    # A client that bypasses startup must not receive a false-ready response.
    with_missing_lifespan = client_for(app, config)
    try:
        assert_error(with_missing_lifespan.get('/api/health'), 503, 'NOT_READY')
    finally:
        with_missing_lifespan.close()


def test_lifespan_repeated_startup_exception_and_cleanup(config):
    opened, closed = [], []

    @asynccontextmanager
    async def runtime_factory():
        runtime = PlatformRuntime(ready=True)
        opened.append(runtime)
        try:
            yield runtime
        finally:
            runtime.ready = False
            closed.append(runtime)

    app = create_app(config, runtime_factory=runtime_factory)
    for _ in range(3):
        with pytest.raises(RuntimeError, match='client exited'):
            with client_for(app, config) as client:
                assert client.get('/api/health').status_code == 200
                raise RuntimeError('client exited')
        assert app.state.runtime is None
    assert opened == closed and len(closed) == 3
    assert all(not runtime.is_ready() for runtime in closed)


def test_response_validation_failures_and_domain_errors_use_common_envelope(config):
    app = create_app(config)

    @app.get('/api/test-bad-response', response_model=Health)
    def bad_response():
        return {'status': config.session_token}

    @app.get('/api/test-domain-error')
    def domain_error():
        raise ApiError(503, 'BUSY', '다른 작업을 처리 중입니다.', retryable=True)

    with client_for(app, config) as client:
        response = client.get('/api/test-bad-response')
        assert_error(response, 500, 'INTERNAL_ERROR')
        assert config.session_token not in response.text
        assert_error(client.get('/api/test-domain-error'), 503, 'BUSY')


@pytest.mark.parametrize('token', ['', 'short', '\uac00' * 32, 'x' * 513, 'x' * 31 + '\n'])
def test_config_rejects_bad_sessions_without_echo(token):
    with pytest.raises(ValueError) as error:
        LocalConfig(session_token=token)
    assert token not in str(error.value) if token else True


def test_config_repr_never_contains_the_session(config):
    assert config.session_token not in repr(config)


def test_failed_startup_cleans_partial_runtime_and_resets_state(config):
    cleaned = []

    @asynccontextmanager
    async def fail_startup():
        try:
            raise RuntimeError('startup failed')
            yield  # pragma: no cover - makes this an async context manager
        finally:
            cleaned.append(True)

    app = create_app(config, runtime_factory=fail_startup)
    with pytest.raises(RuntimeError, match='startup failed'):
        with client_for(app, config):
            pass
    assert cleaned == [True] and app.state.runtime is None


def test_health_requires_initialized_db_and_shutdown_closes_it(config):
    app = create_app(config)
    with client_for(app, config) as client:
        database = app.state.runtime.database
        assert database.path == config.result_directory / 'sherlog.db'
        assert client.get('/api/health').status_code == 200
        assert database.write(lambda unit: unit.scalar("PRAGMA user_version")) == SCHEMA_VERSION
    assert not database.is_ready()
    with pytest.raises(StorageError) as error:
        database.write(lambda unit: unit.scalar('SELECT 1'))
    assert error.value.code == 'DB_NOT_READY'


def test_async_repository_error_uses_common_http_envelope_without_sql_or_values(config):
    app = create_app(config)
    marker = 'PRIVATE_SQL_LOG_OR_KEY'

    @app.post('/api/test-storage-error')
    async def bad_write(request: Request):
        await request.app.state.runtime.database.awrite(lambda unit: unit.execute(
            'INSERT INTO log_file(job_id,file_id,source_root,source_file,size_bytes,mtime) VALUES (?,?,?,?,?,?)',
            (marker, 'f1', 'Module1', 'test.log', 1, 0)))

    with client_for(app, config) as client:
        response = client.post('/api/test-storage-error')
        assert_error(response, 409, 'DB_CONSTRAINT')
        assert marker not in response.text and 'INSERT' not in response.text
        assert client.get('/api/health').status_code == 200
