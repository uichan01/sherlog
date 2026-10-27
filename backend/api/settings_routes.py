from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from api.errors import ApiError
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_models import Settings
from api.settings_service import SettingsService

router = APIRouter(prefix='/api')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 422, 500, 503)}
ETAG = {200: {'headers': {'ETag': {'schema': {'type': 'string'}}}}}


async def settings_input(request: Request):
    if request.query_params:
        raise ApiError(422, 'VALIDATION_ERROR', '설정 요청은 쿼리를 받지 않습니다.')
    if request.method == 'GET':
        async for chunk in request.stream():
            if chunk:
                raise ApiError(422, 'VALIDATION_ERROR', '설정 조회는 본문을 받지 않습니다.')


def get_settings(request: Request) -> SettingsService:
    service = getattr(get_runtime(request), 'settings', None)
    if service is None:
        raise ApiError(503, 'NOT_READY', '설정이 준비되지 않았습니다.', retryable=True)
    return service


@router.get('/settings', operation_id='getSettings', response_model=Settings,
            dependencies=[Depends(settings_input)], responses={**ERRORS, **ETAG})
def read_settings(response: Response, service: Annotated[SettingsService, Depends(get_settings)]):
    settings, tag = service.get()
    response.headers['ETag'] = tag
    return settings


@router.put('/settings', operation_id='replaceSettings', response_model=Settings,
            dependencies=[Depends(settings_input)],
            openapi_extra={'parameters': [{'name': 'If-Match', 'in': 'header', 'required': True,
                                          'schema': {'type': 'string', 'minLength': 1}}]},
            responses={**ERRORS, **ETAG, **{s: {'model': ErrorResponse} for s in (409, 412, 428)}})
def replace_settings(settings: Settings, request: Request, response: Response,
                     service: Annotated[SettingsService, Depends(get_settings)]):
    values = request.headers.getlist('if-match')
    # Only the single strong ETag returned by GET is a supported edit token.
    expected = None if not values else values[0] if len(values) == 1 else ''
    settings, tag = service.replace(settings, expected)
    response.headers['ETag'] = tag
    return settings
