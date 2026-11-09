"""Public-safe failure identities; never transport remote bodies or secrets."""
import urllib.error

FAILURE_CODES = frozenset({
    'AI_AUTH_FAILED', 'AI_MODEL_NOT_FOUND', 'AI_REQUEST_REJECTED', 'AI_RATE_LIMITED',
    'AI_SERVER_ERROR', 'AI_CONNECTION_FAILED', 'AI_TIMEOUT', 'TOKEN_BUDGET_EXCEEDED',
    'EVIDENCE_BUDGET_EXCEEDED', 'AI_RESPONSE_INVALID', 'AI_WORKER_FAILED',
    'AI_STORAGE_FAILED', 'AI_TOKENIZER_FAILED',
})


class TobyFailure(ValueError):
    def __init__(self, code):
        self.code = code if isinstance(code, str) and code in FAILURE_CODES else 'AI_WORKER_FAILED'
        super().__init__(self.code)


def failure_code(error):
    if isinstance(error, TobyFailure):
        return error.code
    if isinstance(error, urllib.error.HTTPError):
        return ({401: 'AI_AUTH_FAILED', 403: 'AI_AUTH_FAILED', 404: 'AI_MODEL_NOT_FOUND',
                 429: 'AI_RATE_LIMITED'}.get(error.code)
                or ('AI_SERVER_ERROR' if error.code >= 500 else 'AI_REQUEST_REJECTED'))
    if isinstance(error, TimeoutError):
        return 'AI_TIMEOUT'
    if isinstance(error, urllib.error.URLError):
        return 'AI_TIMEOUT' if isinstance(error.reason, TimeoutError) else 'AI_CONNECTION_FAILED'
    if isinstance(error, (ValueError, TypeError, KeyError, AttributeError, IndexError)):
        return 'AI_RESPONSE_INVALID'
    return 'AI_WORKER_FAILED'
