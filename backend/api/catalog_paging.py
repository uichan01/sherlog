"""Session-lifetime signed cursors and a bounded, expiring metadata snapshot cache."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import hmac
import json
import secrets
import time

from api.errors import ApiError, budget_details


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                             separators=(',', ':')).encode('ascii')).hexdigest()


def stale():
    raise ApiError(409, 'CURSOR_STALE', '조회 대상이 변경되었거나 만료되었습니다. 처음부터 다시 조회하세요.')


def invalid_cursor():
    raise ApiError(400, 'INVALID_CURSOR', '현재 요청에 사용할 수 없는 커서입니다.')


@dataclass
class Snapshot:
    binding: str
    context: str
    signature: str
    items: list
    created: float
    size: int


class CatalogPaging:
    def __init__(self, *, ttl=120, max_entries=16, max_bytes=16 * 1024 * 1024):
        self.key = secrets.token_bytes(32)
        self.snapshots = OrderedDict()
        self.ttl = ttl
        self.max_entries = max_entries
        self.max_bytes = max_bytes

    def _cursor(self, sid, offset, binding):
        data = json.dumps({'s': sid, 'o': offset, 'b': binding}, separators=(',', ':')).encode('ascii')
        payload = urlsafe_b64encode(data).rstrip(b'=')
        signature = urlsafe_b64encode(hmac.digest(self.key, payload, 'sha256')).rstrip(b'=')
        return (payload + b'.' + signature).decode('ascii')

    def resolve(self, token, binding, limit):
        if not isinstance(token, str) or len(token) > 2048:
            invalid_cursor()
        try:
            payload, mac = token.encode('ascii').split(b'.')
            expected = urlsafe_b64encode(hmac.digest(self.key, payload, 'sha256')).rstrip(b'=')
            if not hmac.compare_digest(mac, expected):
                invalid_cursor()
            data = json.loads(urlsafe_b64decode(payload + b'=' * (-len(payload) % 4)))
            if (set(data) != {'s', 'o', 'b'} or not isinstance(data['s'], str)
                    or type(data['o']) is not int or data['o'] < 0 or data['o'] % limit or data['b'] != binding):
                invalid_cursor()
        except (ValueError, TypeError, UnicodeError, KeyError):
            invalid_cursor()
        snapshot = self.snapshots.get(data['s'])
        if snapshot is None or time.monotonic() - snapshot.created >= self.ttl:
            if snapshot is not None:
                del self.snapshots[data['s']]
            stale()
        if snapshot.binding != binding or data['o'] >= len(snapshot.items):
            invalid_cursor()
        self.snapshots.move_to_end(data['s'])
        return data['s'], data['o'], snapshot

    def create(self, binding, context, signature, items):
        size = len(json.dumps(items, ensure_ascii=True).encode('ascii'))
        if size > self.max_bytes:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '찾은 목록이 한도보다 큽니다.', details=budget_details('size_limit'),
                           retryable=True, action='날짜·모듈 범위를 좁혀 다시 조회하세요.')
        now = time.monotonic()
        for sid, snapshot in tuple(self.snapshots.items()):
            if now - snapshot.created >= self.ttl:
                del self.snapshots[sid]
        while self.snapshots and (len(self.snapshots) >= self.max_entries
                                  or sum(s.size for s in self.snapshots.values()) + size > self.max_bytes):
            self.snapshots.popitem(last=False)
        sid = secrets.token_urlsafe(24)
        self.snapshots[sid] = Snapshot(binding, context, signature, items, now, size)
        return sid

    def page(self, sid, offset, limit):
        snapshot = self.snapshots[sid]
        count = len(snapshot.items)
        return snapshot.items[offset:offset + limit], {
            'next_cursor': self._cursor(sid, offset + limit, snapshot.binding) if offset + limit < count else None,
            'previous_cursor': self._cursor(sid, max(0, offset - limit), snapshot.binding) if offset else None,
            'provisional': False,
        }

    def close(self):
        self.snapshots.clear()
        self.key = secrets.token_bytes(32)
