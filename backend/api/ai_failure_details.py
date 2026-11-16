"""Reviewed AI diagnostics shared by immediate errors and stored analysis failures."""
from api.errors import ApiError
from api.models import ErrorDetail


MESSAGES = {
    'AI_AUTH_FAILED': 'AI 서버가 인증을 거부했습니다. AI 접속 설정의 API 키를 확인한 뒤 연결 확인을 실행하세요.',
    'AI_ACCESS_DENIED': 'AI 서버가 접근을 거부했습니다. 사내망 접속, PC의 IP 허용 목록과 모델 사용 권한을 관리자에게 확인하세요.',
    'AI_MODEL_NOT_FOUND': 'AI 모델 또는 요청 경로를 찾지 못했습니다. 전체 요청 URL과 서버에 등록된 모델 ID를 확인하세요.',
    'AI_REDIRECT_BLOCKED': 'AI 요청 주소가 다른 주소로 이동하도록 응답했습니다. 관리자에게 최종 API 요청 URL을 확인해 설정하세요.',
    'AI_REQUEST_REJECTED': 'AI 서버가 요청을 거부했습니다. 모델의 채팅 API, JSON 응답 형식과 출력 토큰 옵션 지원 여부를 확인하세요.',
    'AI_RATE_LIMITED': 'AI 서버의 호출량 또는 사용량 한도에 걸렸습니다. 잠시 후 재시도하고 계속되면 사용량 한도를 확인하세요.',
    'AI_SERVER_ERROR': 'AI 서버에서 오류 응답이 왔습니다. 서버 상태를 확인한 뒤 다시 요청하세요.',
    'AI_CONNECTION_FAILED': 'AI 서버에 연결하지 못했습니다. 전체 요청 URL, 사내망·VPN, 방화벽과 인증서를 확인하고 연결 확인을 실행하세요.',
    'AI_WORKER_FAILED': 'AI 작업 프로세스에서 처리를 완료하지 못했습니다. 앱을 다시 실행하고 반복되면 오류 코드와 분석 ID를 전달하세요.',
    'AI_TOKENIZER_FAILED': '모델 요청 전 토큰 계산에 실패했습니다. 설치본의 토크나이저 파일·캐시 손상과 실행 환경을 확인하세요. 연결 확인만으로는 토크나이저가 검사되지 않습니다.',
    'AI_TOKENIZER_DOWNLOAD_FAILED': '토크나이저 파일을 다운로드하지 못했습니다. 폐쇄망에서는 토큰 캐시가 포함된 설치본을 사용하고 캐시 경로 설정을 확인하세요.',
    'AI_TOKENIZER_CACHE_DENIED': '토크나이저 캐시에 접근할 권한이 없습니다. 설치 폴더와 토큰 캐시의 읽기·쓰기 권한을 확인하세요.',
    'AI_STORAGE_FAILED': 'AI 결과를 저장하지 못했습니다. 결과 저장 폴더의 권한·디스크 공간과 DB 상태를 확인하세요.',
    'AI_UNAVAILABLE': 'AI 기능을 준비하지 못했습니다. AI 접속 설정을 저장하고 앱을 재시작하세요. 반복되면 오류 상세를 전달하세요.',
    'AI_INPUT_INVALID': 'AI 요청 입력을 구성하지 못했습니다. 표본과 파싱 결과를 확인하고 반복되면 오류 상세를 전달하세요.',
    'AI_TIMEOUT': '허용 시간 안에 AI 작업을 마치지 못했습니다. 서버 응답 속도·혼잡을 확인하고 표본이나 분석 범위를 줄여 다시 요청하세요.',
    'AI_RESPONSE_INVALID': 'AI 응답이 필요한 형식이 아니거나, 응답을 근거와 맞춰 보는 처리에서 실패했습니다. 같은 요청을 다시 해 반복되면 오류 코드와 디버그 로그를 전달하세요.',
    'AI_OUTPUT_LIMIT': 'AI 응답이 출력 토큰 한도에서 잘렸습니다. 모델의 출력·추론 토큰 설정을 관리자에게 확인하세요.',
    'TOKEN_BUDGET_EXCEEDED': '요청의 입력과 예약 출력을 합친 30,000토큰 한도를 초과했습니다. 표본 또는 분석 범위를 줄여 다시 요청하세요.',
    'EVIDENCE_BUDGET_EXCEEDED': '이 사건의 필수 근거 또는 조회 기록이 AI에 한 번에 보낼 수 있는 양을 넘었습니다. 이 사건은 타임라인과 원문으로 확인하세요.',
    'EVIDENCE_TOO_LARGE': '이 사건의 근거가 AI에 한 번에 보낼 수 있는 양을 넘었습니다. 이 사건은 타임라인과 원문으로 확인하세요.',
}


def proposal_failure(reason, *, stage, kind=None, http_status=None, error=None):
    reason = reason if reason in MESSAGES else 'AI_UNAVAILABLE'
    details = [ErrorDetail(field='generation.stage', reason=stage),
               ErrorDetail(field='ai.reason', reason=reason)]
    if kind in ('sequence', 'submodule', 'alarm'):
        details.append(ErrorDetail(field='generation.log_type', reason=kind))
    if type(http_status) is int and 100 <= http_status <= 599:
        details.append(ErrorDetail(field='ai.http_status', reason=str(http_status)))
    error_type = type(error).__name__
    if error_type in {'ValueError', 'TypeError', 'KeyError', 'AttributeError', 'RuntimeError',
                      'OSError', 'PermissionError', 'ImportError', 'ModuleNotFoundError', 'MemoryError'}:
        details.append(ErrorDetail(field='ai.exception_type', reason=error_type))
    code, status = ('TOKEN_BUDGET_EXCEEDED', 422) if reason == 'TOKEN_BUDGET_EXCEEDED' else (
        ('AI_TIMEOUT', 504) if reason == 'AI_TIMEOUT' else ('AI_UNAVAILABLE', 503))
    message = MESSAGES[reason]
    if reason == 'TOKEN_BUDGET_EXCEEDED' and stage != 'preparing_input':
        # -609: one later call (a very long line of one log form, or a long repair request) went over; fewer files do not help
        message = ('모델에 보낼 요청 한 번이 입력 한도(18,000토큰)를 넘었습니다. 한 줄이 매우 긴 로그 형식이 있거나 수정 요청이 길어졌을 수 있습니다. '
                   '한 줄이 비정상적으로 긴 파일을 표본에서 빼고 다시 생성하세요.')
    elif reason == 'TOKEN_BUDGET_EXCEEDED':
        message = '프로파일 입력 한도를 초과했습니다. 호출 하나의 입력은 18,000토큰 이하여야 합니다(출력 8,000토큰 예약, 서버 토크나이저 차이 여유 포함). 대표 표본 파일 수와 서로 다른 로그 형식을 줄여 다시 요청하세요.'
    return ApiError(status, code, message, details=details,
                    retryable=reason in {'AI_TIMEOUT', 'AI_SERVER_ERROR', 'AI_CONNECTION_FAILED', 'AI_RATE_LIMITED'})
