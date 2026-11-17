import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from api.errors import ApiError
from api.incident_models import CandidateType, ClassificationFilter, Feedback, FeedbackRequest, IncidentDetail, IncidentSummaryPage
from api.execution_models import LocalTime
from analysis.ordering import ts_micros
from api.incident_service import IncidentService
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/jobs')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 404, 422, 500, 503)}
FILTERS = {'execution_id', 'candidate_type', 'classification', 'search', 'start', 'end', 'limit', 'cursor'}


async def incident_input(request: Request):
    allowed = FILTERS if request.scope['route'].operation_id == 'listIncidents' else set()
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
        if name == 'limit' and re.fullmatch('[0-9]+', request.query_params[name]) is None:
            invalid(name)
    if request.method == 'GET':
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def service(request: Request) -> IncidentService:
    result = getattr(get_runtime(request), 'incidents', None)
    if result is None:
        raise ApiError(503, 'NOT_READY', '사건 조회 서비스가 준비되지 않았습니다.', retryable=True)
    return result


Service = Annotated[IncidentService, Depends(service)]
JobId = Annotated[str, Path(min_length=1)]
OptionalId = Annotated[str | None, Query(min_length=1)]


@router.get('/{job_id}/incidents', operation_id='listIncidents', response_model=IncidentSummaryPage,
            dependencies=[Depends(incident_input)], responses={**ERRORS, **{s: {'model': ErrorResponse} for s in (400, 409)}})
def list_incidents(job_id: JobId, response: Response, incidents: Service,
                   execution_id: OptionalId = None, candidate_type: CandidateType | None = None,
                   classification: ClassificationFilter | None = None,
                   search: Annotated[str | None, Query(max_length=200)] = None,
                   start: LocalTime | None = None, end: LocalTime | None = None,
                   limit: Annotated[int, Query(ge=1, le=500)] = 100, cursor: OptionalId = None):
    if (start is None) != (end is None) or (start is not None and
            (ts_micros(start) is None or ts_micros(end) is None or ts_micros(start) >= ts_micros(end))):
        invalid('time_range')
    response.headers['Cache-Control'] = 'no-store'
    filters = dict(execution_id=execution_id, candidate_type=candidate_type, classification=classification)
    if search is not None:
        filters['search'] = search
    if start is not None:
        filters.update(start=start, end=end)
    return incidents.list(job_id, filters, limit, cursor)


@router.get('/{job_id}/incidents/{incident_id:path}', operation_id='getIncident', response_model=IncidentDetail,
            dependencies=[Depends(incident_input)], responses=ERRORS)
def get_incident(job_id: JobId, incident_id: Annotated[str, Path(min_length=1)], response: Response, incidents: Service):
    response.headers['Cache-Control'] = 'no-store'
    return incidents.detail(job_id, incident_id)


def feedback_service(request: Request):
    value = getattr(get_runtime(request), 'feedback', None)
    if value is None:
        raise ApiError(503, 'NOT_READY', '사용자 판단 저장 서비스가 준비되지 않았습니다.', retryable=True)
    return value


@router.post('/{job_id}/incidents/{incident_id:path}/feedback', operation_id='appendFeedback', response_model=Feedback,
             status_code=201, dependencies=[Depends(incident_input)],
             responses={**ERRORS, 409: {'model': ErrorResponse},
                        201: {'headers': {'Location': {'schema': {'type': 'string'}}}}})
def append_feedback(job_id: JobId, incident_id: Annotated[str, Path(min_length=1)], body: FeedbackRequest,
                    response: Response, feedback: Annotated[object, Depends(feedback_service)]):
    result, index = feedback.append(job_id, incident_id, body)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Location'] = '/api/jobs/' + quote(job_id, safe='') + '/incidents/' + quote(incident_id, safe='') + '#feedback-' + str(index)
    return result
