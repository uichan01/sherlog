"""Public-safe failure identities; never transport remote bodies or secrets."""
import urllib.error

FAILURE_CODES = frozenset({
    'AI_AUTH_FAILED', 'AI_MODEL_NOT_FOUND', 'AI_REQUEST_REJECTED', 'AI_RATE_LIMITED',
    'AI_SERVER_ERROR', 'AI_CONNECTION_FAILED', 'AI_TIMEOUT', 'TOKEN_BUDGET_EXCEEDED',
    'EVIDENCE_BUDGET_EXCEEDED', 'AI_RESPONSE_INVALID', 'AI_WORKER_FAILED',
    'AI_STORAGE_FAILED', 'AI_TOKENIZER_FAILED',
    'AI_ACCESS_DENIED', 'AI_REDIRECT_BLOCKED',
    'AI_TOKENIZER_DOWNLOAD_FAILED', 'AI_TOKENIZER_CACHE_DENIED', 'AI_OUTPUT_LIMIT',
})


class TobyFailure(ValueError):
    def __init__(self, code, *, http_status=None):
        self.code = code if isinstance(code, str) and code in FAILURE_CODES else 'AI_WORKER_FAILED'
        self.http_status = http_status if type(http_status) is int and 100 <= http_status <= 599 else None
        super().__init__(self.code)


def http_failure_code(status):
    if 300 <= status < 400:
        return 'AI_REDIRECT_BLOCKED'
    return ({401: 'AI_AUTH_FAILED', 403: 'AI_ACCESS_DENIED', 404: 'AI_MODEL_NOT_FOUND',
             429: 'AI_RATE_LIMITED'}.get(status)
            or ('AI_SERVER_ERROR' if status >= 500 else 'AI_REQUEST_REJECTED'))


def tokenizer_failure(error):
    # Only exception identities are inspected. Their text may contain private paths/URLs.
    from requests.exceptions import RequestException
    if isinstance(error, TobyFailure):
        return error
    if isinstance(error, PermissionError):
        return TobyFailure('AI_TOKENIZER_CACHE_DENIED')
    if isinstance(error, RequestException):
        return TobyFailure('AI_TOKENIZER_DOWNLOAD_FAILED')
    return TobyFailure('AI_TOKENIZER_FAILED')


def failure_code(error):
    if isinstance(error, TobyFailure):
        return error.code
    if isinstance(error, urllib.error.HTTPError):
        return http_failure_code(error.code)
    if isinstance(error, TimeoutError):
        return 'AI_TIMEOUT'
    if isinstance(error, urllib.error.URLError):
        return 'AI_TIMEOUT' if isinstance(error.reason, TimeoutError) else 'AI_CONNECTION_FAILED'
    if isinstance(error, ValueError) and str(error).startswith('LLM returned invalid JSON (finish_reason=length'):
        return 'AI_OUTPUT_LIMIT'  # -609: incident_analyzer's own message after its retry at 6,000 output tokens
    if isinstance(error, (ValueError, TypeError, KeyError, AttributeError, IndexError)):
        return 'AI_RESPONSE_INVALID'
    return 'AI_WORKER_FAILED'
