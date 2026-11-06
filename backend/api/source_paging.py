"""Opaque, session-bound source positions; never accept client paths or byte offsets."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
import hmac
import json
import secrets
import time

from api.catalog_paging import invalid_cursor, stale


class SourceCursors:
    def __init__(self):
        self.key = secrets.token_bytes(32)
        self.ttl = 600

    def create(self, binding, position, direction):
        if position is None:
            return None
        body = urlsafe_b64encode(json.dumps(dict(b=binding, p=position, d=direction,
            t=time.monotonic()), separators=(',', ':')).encode()).rstrip(b'=')
        return (body + b'.' + urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')).decode()

    def resolve(self, token, binding, size):
        try:
            if not isinstance(token, str) or len(token) > 2048:
                invalid_cursor()
            body, mac = token.encode('ascii').split(b'.')
            if not hmac.compare_digest(mac, urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')):
                invalid_cursor()
            value = json.loads(urlsafe_b64decode(body + b'=' * (-len(body) % 4)))
            point = value['p']
            if (set(value) != {'b', 'p', 'd', 't'} or value['d'] not in ('before', 'after')
                    or not isinstance(point, list) or len(point) != 2
                    or type(point[0]) is not int or not 0 <= point[0] < size
                    or type(point[1]) is not int or point[1] < 1
                    or type(value['t']) not in (int, float)):
                invalid_cursor()
            if value['b'] != binding or time.monotonic() - value['t'] >= self.ttl:
                stale()
            return {'page_offset': point[0], 'page_line': point[1], 'page_direction': value['d']}
        except (ValueError, TypeError, KeyError, UnicodeError):
            invalid_cursor()
