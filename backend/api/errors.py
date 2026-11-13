from __future__ import annotations

from typing import TYPE_CHECKING

from api.models import ErrorBody, ErrorDetail, ErrorResponse

if TYPE_CHECKING:  # fastapi is imported only when a response is built
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException


_RESTART = '앱을 다시 시작한 뒤 다시 시도하세요. 계속되면 진단 로그(%APPDATA%\\SHERLOG\\logs)와 요청 ID를 담당자에게 전달하세요.'
_REFRESH = '목록을 새로 고친 뒤 다시 시도하세요.'
_NARROW = '조회 범위(기간·모듈·필터)를 좁혀 다시 시도하세요.'
_JOB_DONE = '분석이 끝난 뒤 다시 시도하세요.'
_DB_SPACE = '결과 저장 폴더가 있는 디스크의 여유 공간과 쓰기 권한을 확인하세요.'

# -569: the default next step per code, shown under the message. A raise site that knows the
# exact cause passes its own action instead. Codes a user cannot act on (local security
# boundary, protocol misuse) have none.
ACTIONS = {
    'NOT_READY': '분석 엔진이 아직 시작 중입니다. 잠시 기다린 뒤 다시 시도하고, 계속되면 앱을 다시 시작하세요.',
    'BUSY': '다른 작업이 끝난 뒤 다시 시도하세요.',
    'RESOURCE_NOT_FOUND': _REFRESH,
    'VALIDATION_ERROR': '입력값을 확인하세요. 계속되면 앱을 다시 시작하세요.',
    'UNSUPPORTED_PROFILE': '파싱 기준 단계에서 프로파일 규칙을 확인하거나 다른 프로파일을 선택하세요.',
    'QUERY_BUDGET_EXCEEDED': _NARROW,
    'RESOURCE_IN_USE': '이 항목을 쓰고 있는 분석·기준을 먼저 정리한 뒤 다시 시도하세요.',
    'PROFILE_IN_USE': '이 프로파일을 쓰는 분석·기준을 먼저 정리한 뒤 다시 시도하세요.',
    'BASELINE_IN_USE': '이 기준을 쓰는 비교를 먼저 정리한 뒤 다시 시도하세요.',
    'AI_UNAVAILABLE': '분석 설정 > AI 연결에서 연결 시험을 눌러 서버 주소와 이 PC의 IP 승인 여부를 확인하세요.',
    'AI_TIMEOUT': 'AI 서버 응답이 늦습니다. 잠시 뒤 다시 요청하세요.',
    'TOKEN_BUDGET_EXCEEDED': '표본 파일 수나 근거 범위를 줄여 다시 요청하세요.',
    'EVIDENCE_BUDGET_EXCEEDED': '근거 범위를 줄여 다시 요청하세요.',
    'EVIDENCE_TOO_LARGE': '근거 범위를 줄여 다시 요청하세요.',
    'EVENT_TOO_LARGE': _NARROW,
    'EXPORT_TOO_LARGE': '내보낼 범위(필터·구간)를 좁혀 다시 시도하세요.',
    'INVALID_JOB_STATE': _JOB_DONE,
    'JOB_NOT_TERMINAL': _JOB_DONE,
    'JOB_NOT_READY': _JOB_DONE,
    'ANALYSIS_IN_PROGRESS': '진행 중인 요청이 끝난 뒤 다시 시도하세요.',
    'JOB_ACTIVE': '진행 중인 분석을 취소하거나 끝난 뒤 다시 시도하세요.',
    'JOB_IN_PROGRESS': '진행 중인 같은 분석의 결과를 확인하세요.',
    'JOB_TERMINAL': '이미 끝난 분석입니다. 결과 화면에서 확인하세요.',
    'SOURCE_CHANGED': '원문 로그가 분석 뒤에 바뀌었습니다. 같은 기간을 다시 분석하세요.',
    'ROOT_UNAVAILABLE': '로그 폴더 경로가 맞는지, 공유 폴더라면 네트워크 연결을 확인하세요.',
    'ROOT_NOT_FOUND': '모듈·경로 관리에서 로그 폴더 경로가 맞는지 확인하세요.',
    'ROOT_ACCESS_DENIED': '이 PC 사용자 계정에 로그 폴더 읽기 권한이 있는지 확인하세요.',
    'ALARM_ROOT_NOT_CONFIGURED': '모듈·경로 관리에서 알람 폴더 경로를 등록하세요.',
    'PROFILE_NOT_APPROVED': '파싱 기준 단계에서 프로파일을 검증하고 승인한 뒤 진행하세요.',
    'REVALIDATION_REQUIRED': '파싱 기준 단계에서 프로파일을 다시 검증하세요.',
    'BASELINE_SCOPE_MISMATCH': '같은 모듈·레시피의 완료된 분석끼리 선택하세요.',
    'BASELINE_SAMPLE_INVALID': '표본에서 이 공정을 빼거나, 정상 완료(SUCCESS)되고 파싱이 끝난 다른 공정을 고르세요.',
    'BASELINE_SAMPLE_REVIEW_REQUIRED': '표본에 넣는 이유를 적은 뒤 다시 시도하세요.',
    'BASELINE_ITEMS_INVALID': '기준으로 쓸 수행 시간·센서 항목을 다시 고르세요.',
    'CURSOR_STALE': _REFRESH,
    'INVALID_CURSOR': _REFRESH,
    'EDIT_CONFLICT': '다른 곳에서 먼저 바뀌었습니다. 새로 고친 뒤 다시 수정하세요.',
    'IF_MATCH_REQUIRED': '새로 고친 뒤 다시 수정하세요.',
    'FEEDBACK_LIMIT_REACHED': '이 분석에 남길 수 있는 판단 수를 넘었습니다. 기존 판단을 정리하세요.',
    'PURPOSE_NOT_SUPPORTED': '사건 화면의 AI 해석 요청을 사용하세요.',
    'INCIDENT_EVIDENCE_REQUIRED': '원문 근거가 있는 사건을 선택하세요.',
    'RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION': '진행 중인 분석이 없을 때 결과 저장 폴더를 바꾸세요.',
    'REQUEST_CANCELLED': '다시 요청하세요.',
    'DB_BUSY': '잠시 뒤 다시 시도하세요.',
    'DB_IN_USE': '같은 결과 저장 폴더를 쓰는 다른 SHERLOG 창을 닫으세요.',
    'DB_DISK_FULL': _DB_SPACE,
    'DB_READ_ONLY': _DB_SPACE,
    'DB_ACCESS_DENIED': _DB_SPACE,
    'DB_PATH_NOT_LOCAL': '분석 설정에서 결과 저장 폴더를 이 PC의 로컬 디스크로 지정하세요.',
    'DB_QUERY_TIMEOUT': _NARROW,
    'DB_JOB_IN_USE': 'CSV 내보내기가 끝난 뒤 다시 시도하세요.',
    **dict.fromkeys((
        'INTERNAL_ERROR', 'DELETE_FAILED', 'FEEDBACK_FAILED', 'SETTINGS_INVALID', 'SETTINGS_WRITE_FAILED',
        'SETTINGS_UNAVAILABLE', 'PROFILE_DATA_INVALID', 'DICTIONARY_DATA_INVALID', 'SOURCE_METADATA_INVALID',
        'INCIDENT_EVIDENCE_INVALID', 'EXECUTION_METADATA_INVALID', 'ANALYSIS_METADATA_INVALID',
        'FEEDBACK_ANALYSIS_INVALID', 'DB_NOT_READY', 'DB_UNSUPPORTED_VERSION', 'DB_SCHEMA_MISMATCH',
        'DB_UNSUPPORTED_SQLITE', 'DB_CORRUPT', 'DB_IO_ERROR', 'DB_CONSTRAINT', 'DB_OPERATION_NOT_ALLOWED',
        'DB_INVALID_JSON', 'DB_QUERY_ERROR'), _RESTART),
}


def budget_details(cause: str) -> list[ErrorDetail]:
    """QUERY_BUDGET_EXCEEDED covers several limits; the cause tells the screen which one hit."""
    return [ErrorDetail(field='budget', reason=cause)]


class ApiError(Exception):
    """Only caller-reviewed public messages belong here; never wrap str(error)."""
    def __init__(self, status_code: int, code: str, message: str, *, details: list[ErrorDetail] | None = None,
                 retryable: bool = False, action: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.retryable = retryable
        self.action = action


def error_response(request_id: str, error: ApiError) -> JSONResponse:
    from starlette.responses import JSONResponse
    payload = ErrorResponse(error=ErrorBody(
        code=error.code, message=error.message, request_id=request_id,
        details=error.details, retryable=error.retryable,
        action=error.action or ACTIONS.get(error.code),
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
