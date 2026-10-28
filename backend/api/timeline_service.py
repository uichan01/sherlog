"""Session-bound navigation over one short read snapshot; no event-list cache."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
import hmac
from itertools import islice
import json
import secrets
import time

from analysis.ordering import ts_micros
from api.catalog_paging import digest, invalid_cursor, stale
from api.event_models import EventRecord
from api.event_repository import restore_event
from api.execution_service import ExecutionService
from api.job_repository import ACTIVE, job_row
from api.settings_service import invalid
from api.timeline_models import Timeline
from api.timeline_repository import TimelineRepository, key, normalized


class TimelineService:
    def __init__(self, database):
        # Reuse the shared SQLite/Python deadline and response-size guard, not
        # execution cursors or its terminal-summary cache.
        self.budget = ExecutionService(database)
        self.key = secrets.token_bytes(32)
        self.ttl = 120

    def cursor(self, binding, signature, position, direction):
        body = urlsafe_b64encode(json.dumps(dict(b=binding, s=signature, k=position, d=direction,
            t=time.monotonic()), separators=(',', ':')).encode()).rstrip(b'=')
        return (body + b'.' + urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')).decode()

    def resolve(self, token, binding, signature):
        try:
            if len(token) > 8192:
                invalid_cursor()
            body, mac = token.encode('ascii').split(b'.')
            if not hmac.compare_digest(mac, urlsafe_b64encode(hmac.digest(self.key, body, 'sha256')).rstrip(b'=')):
                invalid_cursor()
            value = json.loads(urlsafe_b64decode(body + b'=' * (-len(body) % 4)))
            position = value['k']
            if (set(value) != {'b', 's', 'k', 'd', 't'} or value['b'] != binding
                or value['d'] not in ('after', 'before') or type(value['t']) not in (float, int)
                or not isinstance(position, list) or len(position) != 5 or type(position[0]) is not int
                or position[0] not in (0, 1) or not isinstance(position[1], str)
                or not isinstance(position[2], str) or not position[2] or type(position[3]) is not int
                or position[3] < 0 or not isinstance(position[4], str) or not position[4]):
                invalid_cursor()
            if (position[0] == 1 and position[1] != '') or (position[0] == 0 and (ts_micros(position[1]) is None or normalized(position[1]) != position[1])):
                invalid_cursor()
            if value['s'] != signature or time.monotonic() - value['t'] >= self.ttl:
                stale()
            return position, value['d']
        except (ValueError, TypeError, KeyError, UnicodeError):
            invalid_cursor()

    def page(self, job_id, process_id, filters, limit, cursor, anchor):
        if cursor and anchor:
            from api.errors import ApiError
            raise ApiError(400, 'INVALID_CURSOR', 'cursor와 anchor를 동시에 사용할 수 없습니다.')
        filters = dict(filters)
        for name in ('start', 'end'):
            if filters[name] is not None:
                if ts_micros(filters[name]) is None:
                    invalid(name)
                filters[name] = normalized(filters[name])
        if filters['start'] and filters['end'] and filters['start'] >= filters['end']:
            invalid('end')
        with self.budget.snapshot() as unit:
            job = job_row(unit, job_id)
            repository = TimelineRepository(unit, job_id, process_id, filters)
            binding = digest(dict(path='timeline:json', job=job_id, process=process_id, filters=filters, limit=limit))
            signature = digest([job, repository.process])
            provisional = job['status'] in ACTIVE
            bound, direction = self.resolve(cursor, binding, signature) if cursor else (None, 'after')
            if cursor and provisional:
                stale()
            if anchor:
                bound = repository.anchor(anchor)
            rows = list(islice(repository.selected(direction, bound, inclusive=bool(anchor)), limit + 1))
            more, rows = len(rows) > limit, rows[:limit]
            if direction == 'before':
                rows.reverse()
            previous = following = None
            previous_error = next_error = None
            if rows:
                first, last = key(rows[0]), key(rows[-1])
                if not provisional:
                    other = next(repository.selected('before' if direction == 'after' else 'after',
                        first if direction == 'after' else last), None) is not None
                    has_previous, has_next = (other, more) if direction == 'after' else (more, other)
                    if has_previous:
                        previous = self.cursor(binding, signature, first, 'before')
                    if has_next:
                        following = self.cursor(binding, signature, last, 'after')
                before = next(repository.scan('before', first, error_only=True), None)
                after = next(repository.scan('after', last, error_only=True), None)
                previous_error = before['event_id'] if before else None
                next_error = after['event_id'] if after else None
            records = [EventRecord(job_id=job_id, file_id=row['file_id'], execution_id=row['execution_id'],
                event=restore_event(row)) for row in repository.hydrate(rows)]
            result = Timeline(items=records, page=dict(previous_cursor=previous, next_cursor=following,
                provisional=provisional), untimed_count=repository.untimed_count(),
                previous_error_event_id=previous_error, next_error_event_id=next_error)
            self.budget.bounded(result)
            return result

    def close(self):
        self.key = secrets.token_bytes(32)
        self.budget.close()
