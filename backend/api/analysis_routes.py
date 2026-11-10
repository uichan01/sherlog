import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.analysis_models import Analysis, AnalysisCreate, AnalysisSummaryPage
from api.analysis_service import AnalysisService
from api.catalog_routes import connected
from api.errors import ApiError
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/jobs')
ERRORS = {code: {'model': ErrorResponse} for code in (401, 403, 404, 422, 500, 503)}
LOCATION = {'Location': {'schema': {'type': 'string'}}}


async def analysis_input(request: Request):
    allowed = {'limit', 'cursor'} if request.scope['route'].operation_id == 'listAnalyses' else set()
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
    if 'limit' in request.query_params and re.fullmatch('[0-9]+', request.query_params['limit']) is None:
        invalid('limit')
    if request.method == 'GET' or request.scope['route'].operation_id == 'cancelAnalysis':
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def service(request: Request) -> AnalysisService:
    value = getattr(get_runtime(request), 'analyses', None)
    if value is None:
        raise ApiError(503, 'NOT_READY', 'AI 요청 서비스가 준비되지 않았습니다.', retryable=True)
    return value


Service = Annotated[AnalysisService, Depends(service)]
JobId = Annotated[str, Path(min_length=1)]
ResourceId = Annotated[str, Path(min_length=1)]


def headers(response, job_id, analysis_id=None):
    response.headers['Cache-Control'] = 'no-store'
    if analysis_id is not None:
        response.headers['Location'] = '/api/jobs/' + quote(job_id, safe='') + '/analyses/' + quote(analysis_id, safe='')


@router.post('/{job_id}/incidents/{incident_id:path}/analyses', operation_id='createAnalysis', status_code=202, response_model=Analysis,
    dependencies=[Depends(analysis_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (409, 413, 504)}, 202: {'headers': LOCATION}})
async def create_analysis(job_id: JobId, incident_id: ResourceId, body: AnalysisCreate, request: Request, response: Response, analyses: Service):
    value = await connected(request, analyses.create(job_id, incident_id, body))
    headers(response, job_id, value.analysis_id)
    return value


@router.get('/{job_id}/incidents/{incident_id:path}/analyses', operation_id='listAnalyses', response_model=AnalysisSummaryPage,
    dependencies=[Depends(analysis_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (400, 409)}})
def list_analyses(job_id: JobId, incident_id: ResourceId, response: Response, analyses: Service,
                  limit: Annotated[int, Query(ge=1, le=500)] = 100, cursor: Annotated[str | None, Query(min_length=1)] = None):
    headers(response, job_id)
    return analyses.list(job_id, incident_id, limit, cursor)


@router.get('/{job_id}/analyses/{analysis_id}', operation_id='getAnalysis', response_model=Analysis,
    dependencies=[Depends(analysis_input)], responses=ERRORS)
def get_analysis(job_id: JobId, analysis_id: ResourceId, response: Response, analyses: Service):
    headers(response, job_id)
    return analyses.get(job_id, analysis_id)


@router.post('/{job_id}/analyses/{analysis_id}/cancel', operation_id='cancelAnalysis', status_code=202, response_model=Analysis,
    dependencies=[Depends(analysis_input)], responses={**ERRORS, 200: {'model': Analysis}, 202: {'headers': LOCATION}})
async def cancel_analysis(job_id: JobId, analysis_id: ResourceId, response: Response, analyses: Service):
    value, response.status_code = await analyses.cancel(job_id, analysis_id)
    headers(response, job_id, value.analysis_id if response.status_code == 202 else None)
    return value
