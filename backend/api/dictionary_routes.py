import re
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dictionary_models import DictionaryStatus, ErrorDictionaryPage, ErrorDictionaryRecord, ErrorDictionaryWrite
from api.dictionary_service import ErrorDictionaryService
from api.errors import ApiError
from api.models import ErrorResponse
from api.runtime import get_runtime
from api.settings_service import invalid

router = APIRouter(prefix='/api/error-dictionaries')
ERRORS = {status: {'model': ErrorResponse} for status in (401, 403, 422, 500, 503)}


async def dictionary_input(request: Request):
    allowed = ({'dictionary_version'} if request.url.path.endswith('/detail') else
               {'status', 'limit', 'cursor'} if request.method == 'GET' else set())
    for name in request.query_params:
        if name not in allowed or len(request.query_params.getlist(name)) != 1:
            invalid('query')
    if 'limit' in request.query_params and re.fullmatch(r'[0-9]+', request.query_params['limit']) is None:
        invalid('limit')
    if request.method == 'GET':
        async for chunk in request.stream():
            if chunk:
                invalid('body')


def get_dictionaries(request: Request):
    service = getattr(get_runtime(request), 'dictionaries', None)
    if service is None:
        raise ApiError(503, 'NOT_READY', '에러 사전 서비스가 준비되지 않았습니다.', retryable=True)
    return service


Service = Annotated[ErrorDictionaryService, Depends(get_dictionaries)]


@router.post('', operation_id='createErrorDictionary', status_code=201,
             response_model=ErrorDictionaryRecord, response_model_exclude_unset=True,
             dependencies=[Depends(dictionary_input)], responses={**ERRORS, 409: {'model': ErrorResponse},
             201: {'headers': {'Location': {'schema': {'type': 'string'}}}}})
async def create_dictionary(body: ErrorDictionaryWrite, response: Response, service: Service):
    result = await service.create(body.dictionary)
    response.headers['Location'] = '/api/error-dictionaries/detail?' + urlencode({'dictionary_version': result.dictionary_version})
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.get('/detail', operation_id='getErrorDictionary', response_model=ErrorDictionaryRecord,
            response_model_exclude_unset=True, dependencies=[Depends(dictionary_input)],
            responses={**ERRORS, 404: {'model': ErrorResponse}})
def get_dictionary(dictionary_version: Annotated[str, Query(min_length=1)], response: Response, service: Service):
    response.headers['Cache-Control'] = 'no-store'
    return service.get(dictionary_version)


@router.get('', operation_id='listErrorDictionaries', response_model=ErrorDictionaryPage,
            dependencies=[Depends(dictionary_input)],
            responses={**ERRORS, 400: {'model': ErrorResponse}, 409: {'model': ErrorResponse}})
def list_dictionaries(response: Response, service: Service,
                      status: Annotated[DictionaryStatus | None, Query()] = None,
                      limit: Annotated[int, Query(ge=1, le=500)] = 100,
                      cursor: Annotated[str | None, Query(min_length=1)] = None):
    response.headers['Cache-Control'] = 'no-store'
    return service.listing(status, limit, cursor)
