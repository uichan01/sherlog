import re
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.errors import ApiError
from api.execution_models import Execution, ExecutionPage, ExecutionType, JobSummary, PairingStatus
from api.execution_service import ExecutionService
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/jobs')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 404, 422, 500, 503)}
FILTERS = {'execution_type', 'parent_execution_id', 'wafer_run_id', 'recipe', 'process_type', 'pairing_status', 'limit', 'cursor'}


async def execution_input(request: Request):
    allowed = FILTERS if request.scope['route'].operation_id == 'listExecutions' else set()
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
        if name == 'limit' and re.fullmatch('[0-9]+', request.query_params[name]) is None:
            invalid(name)
    async for chunk in request.stream():
        if chunk:
            invalid('body')


def service(request: Request) -> ExecutionService:
    result = getattr(get_runtime(request), 'executions', None)
    if result is None:
        raise ApiError(503, 'NOT_READY', '실행 조회 서비스가 준비되지 않았습니다.', retryable=True)
    return result


Service = Annotated[ExecutionService, Depends(service)]
JobId = Annotated[str, Path(min_length=1)]
OptionalId = Annotated[str | None, Query(min_length=1)]


@router.get('/{job_id}/executions', operation_id='listExecutions', response_model=ExecutionPage,
            dependencies=[Depends(execution_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (400, 409)}})
def list_executions(job_id: JobId, response: Response, executions: Service,
                    execution_type: ExecutionType = 'process', parent_execution_id: OptionalId = None,
                    wafer_run_id: OptionalId = None, recipe: str | None = None,
                    process_type: Annotated[str | None, Query(pattern='^(PROC|POST)$')] = None,
                    pairing_status: PairingStatus | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100,
                    cursor: OptionalId = None):
    filters = dict(execution_type=execution_type, parent_execution_id=parent_execution_id, wafer_run_id=wafer_run_id,
                   recipe=recipe, process_type=process_type, pairing_status=pairing_status)
    response.headers['Cache-Control'] = 'no-store'
    return executions.list(job_id, filters, limit, cursor)


@router.get('/{job_id}/executions/{execution_id:path}', operation_id='getExecution', response_model=Execution,
            dependencies=[Depends(execution_input)], responses=ERRORS)
def get_execution(job_id: JobId, execution_id: Annotated[str, Path(min_length=1)], response: Response, executions: Service):
    response.headers['Cache-Control'] = 'no-store'
    return executions.detail(job_id, execution_id)


@router.get('/{job_id}/summary', operation_id='getJobSummary', response_model=JobSummary,
            dependencies=[Depends(execution_input)], responses={**ERRORS, 409: {'model': ErrorResponse}})
def get_summary(job_id: JobId, response: Response, executions: Service):
    response.headers['Cache-Control'] = 'no-store'
    return executions.summary(job_id)
