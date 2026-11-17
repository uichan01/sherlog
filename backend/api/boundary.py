"""ASGI boundary: authenticate before routing and never log request contents."""
import hmac
import logging
import re
from uuid import uuid4

from starlette.types import ASGIApp, Receive, Scope, Send

from api.config import LocalConfig
from api.errors import ApiError, error_response
from parsing import debug_log

logger = logging.getLogger('sherlog.api')
HOST = re.compile(rb'127\.0\.0\.1(?::([0-9]{1,5}))?')


class LocalBoundary:
    def __init__(self, app: ASGIApp, config: LocalConfig):
        self.app = app
        self.session = config.session_token.encode('ascii')

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex
        scope.setdefault('state', {})['request_id'] = request_id
        status = 500
        started = False

        async def tracked_send(message):
            nonlocal status, started
            if message['type'] == 'http.response.start':
                started = True
                status = message['status']
                headers = [(k, v) for k, v in message.get('headers', []) if k.lower() != b'x-request-id']
                message = {**message, 'headers': [*headers, (b'x-request-id', request_id.encode('ascii'))]}
            await send(message)

        try:
            self.authorize(scope)
            await self.app(scope, receive, tracked_send)
        except ApiError as error:
            if started:
                raise
            await error_response(request_id, error)(scope, receive, tracked_send)
        except Exception:
            route = scope.get('route')
            debug_log.exception('api_request', request_id=request_id, method=scope.get('method'),
                                route=getattr(route, 'path', None))
            if started:
                raise RuntimeError('Response stream failed.') from None
            await error_response(request_id, ApiError(500, 'INTERNAL_ERROR', '요청 처리 중 오류가 발생했습니다.'))(scope, receive, tracked_send)
        finally:
            # No URL/query, body, headers, exception text or stack in this log.
            logger.info('request_id=%s status=%s', request_id, status)

    def authorize(self, scope: Scope):
        def values(name):
            return [v for k, v in scope['headers'] if k.lower() == name]

        tokens = values(b'x-sherlog-session')
        if len(tokens) != 1 or not hmac.compare_digest(tokens[0], self.session):
            raise ApiError(401, 'SESSION_REQUIRED', '유효한 로컬 세션이 필요합니다.')
        hosts = values(b'host')
        match = HOST.fullmatch(hosts[0]) if len(hosts) == 1 else None
        if match is None or (match[1] is not None and not 1 <= int(match[1]) <= 65535):
            raise ApiError(403, 'HOST_NOT_ALLOWED', '허용하지 않는 호스트입니다.')
        if values(b'origin'):
            raise ApiError(403, 'ORIGIN_NOT_ALLOWED', '브라우저에서 직접 호출할 수 없습니다.')
