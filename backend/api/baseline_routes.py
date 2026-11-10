"""Explicit baseline operations exposed through the generated operation bridge."""
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.baseline_models import (Baseline, BaselineCompareRequest, BaselineComparison, BaselineCreate, BaselinePreview,
                                 BaselineSummaryPage, ModuleComparison, ModuleComparisonRequest, PatchComparison,
                                 PatchComparisonRequest, ProcessType)
from api.baseline_models import BaselineSelection, BaselineParameters
from api.baseline_service import BaselineService
from api.errors import ApiError
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/normal-baselines')
comparison_router = APIRouter(prefix='/api/comparisons')
ERRORS = {s: {'model': ErrorResponse} for s in (401, 403, 422, 500)}


async def baseline_input(request: Request):
    allowed = {'module_id', 'recipe', 'process_type', 'profile_version', 'limit', 'cursor'} if request.scope['route'].operation_id == 'listBaselines' else set()
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
        if name == 'limit' and re.fullmatch('[0-9]+', request.query_params[name]) is None:
            invalid(name)
    if request.method == 'GET':
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def get_baselines(request: Request) -> BaselineService:
    service = getattr(get_runtime(request), 'baselines', None)
    if service is None:
        raise ApiError(503, 'NOT_READY', '정상 기준 서비스가 준비되지 않았습니다.', retryable=True)
    return service


Service = Annotated[BaselineService, Depends(get_baselines)]


@router.get('', operation_id='listBaselines', response_model=BaselineSummaryPage,
            dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (400, 409, 503)}})
def list_baselines(response: Response, service: Service, module_id: str | None = None, recipe: str | None = None,
                   process_type: ProcessType | None = None, profile_version: str | None = None,
                   limit: Annotated[int, Query(ge=1, le=500)] = 100,
                   cursor: Annotated[str | None, Query(min_length=1)] = None):
    response.headers['Cache-Control'] = 'no-store'
    return service.list(dict(module_id=module_id, recipe=recipe, process_type=process_type, profile_version=profile_version), limit, cursor)


@router.post('/preview', operation_id='previewBaseline', response_model=BaselinePreview,
             dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def preview_baseline(body: BaselineCreate, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.preview(body)


@router.post('/parameters', operation_id='discoverBaselineParameters', response_model=BaselineParameters,
             dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def discover_baseline_parameters(body: BaselineSelection, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.discover_parameters(body)


@router.post('', operation_id='createBaseline', response_model=Baseline, status_code=201,
             dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)},
                 201: {'headers': {'Location': {'schema': {'type': 'string'}}}}})
def create_baseline(body: BaselineCreate, response: Response, service: Service):
    result = service.create(body)
    response.headers['Location'] = '/api/normal-baselines/' + result.baseline_id
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/{baseline_id}', operation_id='getBaseline', response_model=Baseline,
            dependencies=[Depends(baseline_input)], responses={**ERRORS, 404: {'model': ErrorResponse}, 503: {'model': ErrorResponse}})
def get_baseline(baseline_id: Annotated[str, Path(min_length=1)], response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.detail(baseline_id)


@router.delete('/{baseline_id}', operation_id='deleteBaseline', status_code=204,
               dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def delete_baseline(baseline_id: Annotated[str, Path(min_length=1)], service: Service):
    service.delete(baseline_id)
    return Response(status_code=204, headers={'Cache-Control': 'no-store'})


@router.post('/{baseline_id}/compare', operation_id='compareBaseline', response_model=BaselineComparison,
             dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def compare_baseline(baseline_id: Annotated[str, Path(min_length=1)], body: BaselineCompareRequest, response: Response,
                     service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.compare(baseline_id, body)


@comparison_router.post('/modules', operation_id='compareModules', response_model=ModuleComparison,
                        dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def compare_modules(body: ModuleComparisonRequest, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.compare_modules(body)


@comparison_router.post('/patches', operation_id='comparePatches', response_model=PatchComparison,
                        dependencies=[Depends(baseline_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (404, 409, 503)}})
def compare_patches(body: PatchComparisonRequest, response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.compare_patches(body)
