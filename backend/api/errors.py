from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from api.models import ErrorBody, ErrorDetail, ErrorResponse


class ApiError(Exception):
    """Only caller-reviewed public messages belong here; never wrap str(error)."""
    def __init__(self, status_code: int, code: str, message: str, *, details: list[ErrorDetail] | None = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.retryable = retryable


def error_response(request_id: str, error: ApiError) -> JSONResponse:
    payload = ErrorResponse(error=ErrorBody(
        code=error.code, message=error.message, request_id=request_id,
        details=error.details, retryable=error.retryable,
    ))
    return JSONResponse(payload.model_dump(mode='json'), status_code=error.status_code)


async def handle_api_error(request: Request, error: ApiError):
    return error_response(request.state.request_id, error)


async def handle_validation_error(request: Request, error: RequestValidationError):
    # Pydantic's input/msg/ctx can contain keys, raw log text or secrets.
    # Report only the input section; DTO-specific safe field mapping can follow.
    sections = sorted({str(item['loc'][0]) for item in error.errors()
                       if item.get('loc') and item['loc'][0] in {'body', 'query', 'path', 'header', 'cookie'}})
    details = [ErrorDetail(field=section, reason='입력 형식 또는 허용 필드를 확인하세요.') for section in sections]
    return error_response(request.state.request_id, ApiError(422, 'VALIDATION_ERROR', '요청 입력이 올바르지 않습니다.', details=details))


async def handle_http_error(request: Request, error: HTTPException):
    code, message = {
        404: ('RESOURCE_NOT_FOUND', '요청한 리소스를 찾을 수 없습니다.'),
        405: ('METHOD_NOT_ALLOWED', '허용하지 않는 HTTP 메서드입니다.'),
    }.get(error.status_code, ('HTTP_ERROR', '요청을 처리할 수 없습니다.'))
    # Framework detail/headers are not a public error payload.
    response = error_response(request.state.request_id, ApiError(error.status_code, code, message))
    if error.status_code == 405 and error.headers and 'Allow' in error.headers:
        response.headers['Allow'] = error.headers['Allow']
    return response
