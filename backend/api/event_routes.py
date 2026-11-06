import re
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.catalog_routes import connected
from api.errors import ApiError
from api.event_models import EventDetail, SourceExcerpt
from api.event_service import EventService
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/jobs')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 404, 422, 500, 503)}


async def evidence_input(request: Request):
    allowed = {'event_id', 'before', 'after', 'cursor'} if request.url.path.endswith('/source') else {'event_id'}
    if 'cursor' in request.query_params and any(name in request.query_params for name in ('before', 'after')):
        invalid('query')
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
        if name in {'before', 'after'} and re.fullmatch('[0-9]+', request.query_params[name]) is None:
            invalid(name)
    async for chunk in request.stream():
        if chunk:
            invalid('body')


def service(request: Request) -> EventService:
    value = getattr(get_runtime(request), 'events', None)
    if value is None:
        raise ApiError(503, 'NOT_READY', '근거 조회 서비스가 준비되지 않았습니다.', retryable=True)
    return value


Service = Annotated[EventService, Depends(service)]
JobId = Annotated[str, Path(min_length=1)]
EventId = Annotated[str, Query(min_length=1)]
Context = Annotated[int, Query(ge=0, le=15)]


@router.get('/{job_id}/event', operation_id='getEvent', response_model=EventDetail,
            dependencies=[Depends(evidence_input)], responses=ERRORS)
def get_event(job_id: JobId, event_id: EventId, response: Response, events: Service):
    response.headers['Cache-Control'] = 'no-store'
    return events.detail(job_id, event_id)


@router.get('/{job_id}/source', operation_id='getSource', response_model=SourceExcerpt,
            dependencies=[Depends(evidence_input)],
            responses={**ERRORS, **{status: {'model': ErrorResponse} for status in (400, 409, 410, 413)}})
async def get_source(job_id: JobId, event_id: EventId, request: Request, response: Response,
                     events: Service, before: Context = 15, after: Context = 15,
                     cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None):
    result = await connected(request, events.source(job_id, event_id, before, after, cursor))
    response.headers['Cache-Control'] = 'no-store'
    return result
