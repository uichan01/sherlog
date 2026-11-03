from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyHeader
from starlette.exceptions import HTTPException

from api.boundary import LocalBoundary
from api.config import LocalConfig
from api.errors import ApiError, handle_api_error, handle_http_error, handle_validation_error
from api.models import ErrorDetail, ErrorResponse, Health
from api.runtime import Runtime, RuntimeFactory, get_runtime, open_runtime
from storage import StorageError
from api.settings_routes import router as settings_router
from api.catalog_routes import router as catalog_router
from api.profile_routes import router as profile_router
from api.proposal_provider import ProposalProvider
from api.execution_routes import router as execution_router
from api.timeline_routes import router as timeline_router
from api.job_routes import router as job_router
from api.event_routes import router as event_router
from api.incident_routes import router as incident_router
from api.analysis_routes import router as analysis_router
from api.baseline_routes import comparison_router, router as baseline_router
from api.dictionary_routes import router as dictionary_router

SESSION_HEADER = APIKeyHeader(name='X-Sherlog-Session', scheme_name='LocalSession', auto_error=False)


def create_app(config: LocalConfig, *, runtime_factory: RuntimeFactory | None = None,
               proposal_provider: ProposalProvider | None = None, job_executor=None, analysis_provider=None) -> FastAPI:
    if runtime_factory is not None and (proposal_provider is not None or job_executor is not None or analysis_provider is not None):
        raise ValueError('Configure the provider in the custom runtime factory.')
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            factory = runtime_factory or (lambda: open_runtime(config,proposal_provider=proposal_provider,job_executor=job_executor,analysis_provider=analysis_provider))
            async with factory() as runtime:
                app.state.runtime = runtime
                yield
        finally:
            app.state.runtime = None

    app = FastAPI(
        title='SHERLOG Local API', version='0.1.0', debug=False,
        lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url='/api/openapi.json',
        dependencies=[Security(SESSION_HEADER)],
    )
    app.state.runtime = None
    app.add_middleware(LocalBoundary, config=config)
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_error)
    async def handle_storage_error(request: Request, error: StorageError):
        return await handle_api_error(request, ApiError(error.status_code, error.code, error.message, retryable=error.retryable))
    app.add_exception_handler(StorageError, handle_storage_error)
    router = APIRouter(prefix='/api')

    @router.get('/health', operation_id='getHealth', response_model=Health,
                responses={status: {'model': ErrorResponse} for status in (401, 403, 422, 500, 503)})
    async def health(request: Request, runtime: Annotated[Runtime, Depends(get_runtime)]):
        if request.query_params:
            raise ApiError(422, 'VALIDATION_ERROR', 'health 요청은 쿼리와 본문을 받지 않습니다.',
                           details=[ErrorDetail(field=None, reason='쿼리와 본문을 제거하세요.')])
        async for chunk in request.stream():
            if chunk:
                raise ApiError(422, 'VALIDATION_ERROR', 'health 요청은 쿼리와 본문을 받지 않습니다.',
                               details=[ErrorDetail(field=None, reason='쿼리와 본문을 제거하세요.')])
        if not runtime.is_ready():
            raise ApiError(503, 'NOT_READY', '백엔드가 준비되지 않았습니다.', retryable=True)
        return Health(status='ok')

    app.include_router(router)
    app.include_router(settings_router)
    app.include_router(catalog_router)
    app.include_router(profile_router)
    app.include_router(job_router)
    app.include_router(event_router)
    app.include_router(execution_router)
    app.include_router(timeline_router)
    app.include_router(incident_router)
    app.include_router(analysis_router)
    app.include_router(baseline_router)
    app.include_router(comparison_router)
    app.include_router(dictionary_router)
    return app
