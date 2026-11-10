import asyncio
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from api.catalog_models import (AccessCheck, DateItemPage, LogFilePage, PathTemplateRequest, PathTemplateResult,
                                PmCandidateRequest, PmCandidateResult, ModuleDiscoveryRequest, ModuleDiscoveryResult)
from api.catalog_service import CatalogService
from api.errors import ApiError
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/modules')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 404, 422, 500, 503)}
PAGED_ERRORS = {**ERRORS, **{status: {'model': ErrorResponse} for status in (400, 409)}}
ModuleId = Annotated[str, Query(min_length=1)]
Limit = Annotated[int, Query(ge=1, le=500)]
Cursor = Annotated[str | None, Query(min_length=1)]


async def catalog_input(request: Request):
    # Pre-registration calls have no module yet and take a JSON body instead.
    unregistered = request.url.path.endswith(('/path-template', '/pm-candidates', '/discover'))
    allowed = set() if unregistered else {'module_id'}
    if request.url.path.endswith('/dates'):
        allowed |= {'month', 'limit', 'cursor'}
    if request.url.path.endswith('/files'):
        allowed |= {'target_date', 'profile_version', 'limit', 'cursor', 'source'}
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
    if 'limit' in request.query_params and re.fullmatch(r'[0-9]+', request.query_params['limit']) is None:
        invalid('limit')
    if not unregistered:
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def get_catalog(request: Request) -> CatalogService:
    service = getattr(get_runtime(request), 'catalog', None)
    if service is None:
        raise ApiError(503, 'NOT_READY', '카탈로그가 준비되지 않았습니다.', retryable=True)
    return service


Service = Annotated[CatalogService, Depends(get_catalog)]


async def connected(request, operation):
    task = asyncio.create_task(operation)
    try:
        while not task.done():
            if await request.is_disconnected():
                raise ApiError(503, 'REQUEST_CANCELLED', '경로 조회 요청이 취소되었습니다.')
            await asyncio.wait({task}, timeout=0.05)
        return await task
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@router.post('/check', operation_id='checkModule', response_model=AccessCheck,
             dependencies=[Depends(catalog_input)], responses={**ERRORS, 409: {'model': ErrorResponse}})
async def check_module(module_id: ModuleId, request: Request, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.check(module_id))


@router.post('/path-template', operation_id='inferPathTemplate', response_model=PathTemplateResult,
             dependencies=[Depends(catalog_input)], responses={**ERRORS, 409: {'model': ErrorResponse}})
async def infer_path_template(body: PathTemplateRequest, request: Request, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.infer(body))


@router.post('/pm-candidates', operation_id='findPmCandidates', response_model=PmCandidateResult,
             dependencies=[Depends(catalog_input)], responses={**ERRORS, 409: {'model': ErrorResponse}})
async def find_pm_candidates(body: PmCandidateRequest, request: Request, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.pm_candidates(body))


@router.post('/discover', operation_id='discoverModules', response_model=ModuleDiscoveryResult,
             dependencies=[Depends(catalog_input)], responses=ERRORS)
async def discover_modules(body: ModuleDiscoveryRequest, request: Request, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.discover(body))


@router.get('/dates', operation_id='listLogDates', response_model=DateItemPage,
            dependencies=[Depends(catalog_input)], responses=PAGED_ERRORS)
async def list_log_dates(module_id: ModuleId, month: Annotated[str, Query(pattern=r'^\d{6}$')],
                         request: Request, response: Response, service: Service, limit: Limit = 100, cursor: Cursor = None):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.listing(operation='dates', module_id=module_id, month=month, limit=limit, cursor=cursor))


@router.get('/files', operation_id='listCatalogFiles', response_model=LogFilePage,
            dependencies=[Depends(catalog_input)], responses=PAGED_ERRORS)
async def list_catalog_files(module_id: ModuleId, target_date: Annotated[str, Query(pattern=r'^\d{8}$')],
                             request: Request, response: Response, service: Service, limit: Limit = 100,
                             cursor: Cursor = None, profile_version: Annotated[str | None, Query(min_length=1)] = None,
                             source: Literal['module', 'alarm'] = 'module'):
    response.headers['Cache-Control'] = 'no-store'
    return await connected(request, service.listing(operation='files', module_id=module_id, target_date=target_date, profile_version=profile_version,
                                                    limit=limit, cursor=cursor, source=source))
