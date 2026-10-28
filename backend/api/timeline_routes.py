import re
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.errors import ApiError
from api.event_models import NonEmpty
from api.execution_models import LocalTime
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid
from api.timeline_models import Timeline
from api.timeline_service import TimelineService
from parsing.models import EventType, Level

router = APIRouter(prefix='/api/jobs')
FIELDS = {'execution_id', 'log_type', 'submodule', 'level', 'event_type', 'start', 'end',
          'near_errors', 'anchor_event_id', 'limit', 'cursor'}


async def timeline_input(request: Request):
    for name in request.query_params:
        if name not in FIELDS or len(request.query_params.getlist(name)) != 1:
            invalid('query')
        if name == 'limit' and re.fullmatch('[0-9]+', request.query_params[name]) is None:
            invalid(name)
        if name == 'near_errors' and request.query_params[name] not in ('true', 'false'):
            invalid(name)
    async for chunk in request.stream():
        if chunk:
            invalid('body')
    # CSV is -75. Never return JSON disguised as a successful CSV export.
    accepted = False
    for item in request.headers.get('accept', '*/*').lower().split(','):
        media, *options = item.strip().split(';')
        quality = 1.0
        try:
            for option in options:
                if option.strip().startswith('q='):
                    quality = float(option.strip()[2:])
        except ValueError:
            quality = 0
        accepted |= media.strip() in ('application/json', 'application/*', '*/*') and 0 < quality <= 1
    if not accepted:
        raise ApiError(406, 'NOT_ACCEPTABLE', '현재 타임라인은 application/json을 지원합니다. CSV는 후속 작업입니다.')


def service(request: Request) -> TimelineService:
    result = getattr(get_runtime(request), 'timeline', None)
    if result is None:
        raise ApiError(503, 'NOT_READY', '타임라인 조회 서비스가 준비되지 않았습니다.', retryable=True)
    return result


OptionalId = Annotated[str | None, Query(min_length=1)]


@router.get('/{job_id}/timeline', operation_id='getTimeline', response_model=Timeline,
    dependencies=[Depends(timeline_input)], responses={code: {'model': ErrorResponse} for code in (400, 401, 403, 404, 406, 409, 422, 500, 503)})
def get_timeline(job_id: Annotated[str, Path(min_length=1)], response: Response,
    timeline: Annotated[TimelineService, Depends(service)], execution_id: Annotated[NonEmpty, Query()],
    log_type: str | None = None, submodule: str | None = None, level: Level | None = None,
    event_type: EventType | None = None, start: Annotated[LocalTime | None, Query()] = None,
    end: Annotated[LocalTime | None, Query()] = None, near_errors: bool = False,
    anchor_event_id: OptionalId = None, limit: Annotated[int, Query(ge=1, le=500)] = 100,
    cursor: OptionalId = None):
    response.headers['Cache-Control'] = 'no-store'
    filters = dict(log_type=log_type, submodule=submodule, level=level.value if level else None,
        event_type=event_type.value if event_type else None, start=start, end=end, near_errors=near_errors)
    return timeline.page(job_id, execution_id, filters, limit, cursor, anchor_event_id)
