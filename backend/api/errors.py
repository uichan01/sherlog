from __future__ import annotations

from typing import TYPE_CHECKING

from api.models import ErrorBody, ErrorDetail, ErrorResponse

if TYPE_CHECKING:  # -551: the Windows 7 profile tool imports ApiError without the web stack
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException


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
    from starlette.responses import JSONResponse
    payload = ErrorResponse(error=ErrorBody(
        code=error.code, message=error.message, request_id=request_id,
        details=error.details, retryable=error.retryable,
    ))
    return JSONResponse(payload.model_dump(mode='json'), status_code=error.status_code)


async def handle_api_error(request: Request, error: ApiError):
    return error_response(request.state.request_id, error)


def profile_input_details(errors: list[dict]) -> list[ErrorDetail]:
    """Expose schema-owned locations only, not Pydantic input/msg/ctx or user map keys."""
    from parsing.profile import ParsingProfile, LogTypeProfile, HeaderRule, MessageRule

    fields = set().union(*(model.model_fields for model in (ParsingProfile, LogTypeProfile, HeaderRule, MessageRule)))
    details = []
    for item in errors[:8]:
        loc = item.get('loc', ())
        if tuple(loc[:2]) != ('body', 'profile'):
            continue
        path = 'body.profile'
        leaf = 'profile'
        for part in loc[2:]:
            if type(part) is int and 0 <= part <= 1_000_000:
                path += f'[{part}]'
            elif isinstance(part, str) and part in fields:
                path += '.' + part
                leaf = part
            else:
                break
        kind = item.get('type')
        reason = '필수 항목을 입력해 주세요.' if kind == 'missing' else (
            '정규식 문법을 확인해 주세요.' if kind == 'value_error' and leaf in {'regex', 'file_patterns', 'process_file_patterns'}
            else '값의 형식과 규칙 조건을 확인해 주세요.')
        detail = ErrorDetail(field=path, reason=reason)
        if detail not in details:
            details.append(detail)
    return details


async def handle_validation_error(request: Request, error: RequestValidationError):
    # Pydantic's input/msg/ctx can contain keys, raw log text or secrets.
    # Report only the input section; DTO-specific safe field mapping can follow.
    sections = sorted({str(item['loc'][0]) for item in error.errors()
                       if item.get('loc') and item['loc'][0] in {'body', 'query', 'path', 'header', 'cookie'}})
    details = [ErrorDetail(field=section, reason='입력 형식 또는 허용 필드를 확인하세요.') for section in sections]
    # -476: manual create/draft edits need an actionable location. Other endpoints keep their existing policy.
    if (request.method, request.url.path) in {('POST', '/api/profiles'), ('PUT', '/api/profiles/draft')}:
        details = profile_input_details(error.errors()) or details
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
