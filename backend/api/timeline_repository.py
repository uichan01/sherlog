"""Index-bounded second buckets; never sort or materialize a whole process."""
from collections import deque
from datetime import datetime, timedelta
from functools import cached_property
from itertools import islice
import json

from analysis.ordering import ts_micros
from api.errors import ApiError
from api.execution_repository import invalid_evidence, metadata_event_refs
from api.settings_service import invalid

TIME_KEY = "substr(e.ts,1,19)||'.'||substr(substr(e.ts,21)||'000000',1,6)"
ERROR = "(e.level='ERROR' OR e.event_type='error')"
LIGHT = 'e.event_id,e.ts,e.file_id,e.byte_offset,e.level,e.event_type,e.submodule,f.log_type'


def normalized(value):
    return datetime.fromisoformat(value).isoformat(timespec='microseconds')


def normalize_filters(filters):
    result = dict(filters)
    for name in ('start', 'end'):
        if result[name] is not None:
            if ts_micros(result[name]) is None:
                invalid(name)
            result[name] = normalized(result[name])
    if result['start'] and result['end'] and result['start'] >= result['end']:
        invalid('end')
    return result


def key(row):
    if row['ts'] is not None and ts_micros(row['ts']) is None:
        invalid_evidence()
    return [1 if row['ts'] is None else 0, normalized(row['ts']) if row['ts'] else '',
            row['file_id'], row['byte_offset'], row['event_id']]


def second_after(value):
    point = datetime.fromisoformat(value[:19])
    return '~' if point == datetime.max.replace(microsecond=0) else (point + timedelta(seconds=1)).isoformat()


def is_error(row):
    return row['level'] == 'ERROR' or row['event_type'] == 'error'


def near_seed(row):
    return is_error(row) or row['event_type'] in ('alarm_act', 'alarm_clr', 'alarm_rcv')


class TimelineRepository:
    batch_size = 128
    def __init__(self, unit, job_id, process_id, filters):
        self.unit, self.filters = unit, filters
        process = unit.fetchone('SELECT * FROM execution WHERE job_id=? AND execution_id=?', (job_id, process_id))
        if process is None:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '공정 실행을 찾을 수 없습니다.')
        if process['execution_type'] != 'process':
            raise ApiError(422, 'VALIDATION_ERROR', 'process 실행을 선택하세요.')
        self.process = process
        refs = metadata_event_refs(json.loads(process['metrics_json']))
        # -511: 공정 범위(하위 실행)는 한 번만 찾는다. 쿼리마다 재귀로 다시 찾으면 실행 1만4천 개 공정에서 쿼리당 0.06초라
        # 한 페이지(쿼리 20번 안팎)가 결과 조회 한도 2초를 넘었다
        scope = unit.fetchall('''WITH RECURSIVE scope(execution_id,start_event_id,end_event_id) AS (
            SELECT execution_id,start_event_id,end_event_id FROM execution WHERE job_id=:job AND execution_id=:process
            UNION ALL
            SELECT c.execution_id,c.start_event_id,c.end_event_id FROM scope p
              CROSS JOIN execution c INDEXED BY ix_execution_4 WHERE c.job_id=:job
              AND c.parent_execution_id=p.execution_id AND c.execution_type<>'process')
            SELECT execution_id,start_event_id,end_event_id FROM scope''', dict(job=job_id, process=process_id))
        shared = set(refs) | {row[name] for row in scope for name in ('start_event_id', 'end_event_id') if row[name] is not None}
        self.params = dict(job=job_id, scope=json.dumps([row['execution_id'] for row in scope]),
                           shared=json.dumps(sorted(shared)), **filters)
        self.params.update(coarse_start=filters['start'][:19] if filters['start'] else None,
                           coarse_end=second_after(filters['end']) if filters['end'] else None)
        self.cte = '''WITH scope(execution_id) AS (SELECT value FROM json_each(:scope)),
            shared(event_id) AS (SELECT value FROM json_each(:shared)) '''
        self.source = ''' FROM parsed_event e INDEXED BY ix_parsed_event_2
            JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id '''
        self.scope = ''' e.job_id=:job AND (e.execution_id IN (SELECT execution_id FROM scope)
            OR e.event_id IN (SELECT event_id FROM shared)) '''
        # A shared ID is evidence, not authority to include another process.
        if self.query('''SELECT 1 FROM shared s LEFT JOIN parsed_event e
            ON e.job_id=:job AND e.event_id=s.event_id WHERE e.event_id IS NULL
            OR (e.execution_id IS NOT NULL AND e.execution_id NOT IN (SELECT execution_id FROM scope)) LIMIT 1'''):
            invalid_evidence()

    def query(self, sql, **values):
        return self.unit.fetchall(self.cte + sql, {**self.params, **values})

    @cached_property
    def timed_bounds(self):
        # Seek the endpoints in (job, execution, ts) for each owner. Shared
        # evidence can be unowned and can lie outside the execution boundaries.
        row = self.query('''SELECT min(first) AS first,max(last) AS last FROM (
            SELECT (SELECT e.ts FROM parsed_event e INDEXED BY ix_parsed_event_3
                    WHERE e.job_id=:job AND e.execution_id=s.execution_id AND e.ts IS NOT NULL
                    ORDER BY e.ts ASC LIMIT 1) AS first,
                   (SELECT e.ts FROM parsed_event e INDEXED BY ix_parsed_event_3
                    WHERE e.job_id=:job AND e.execution_id=s.execution_id AND e.ts IS NOT NULL
                    ORDER BY e.ts DESC LIMIT 1) AS last
            FROM scope s
            UNION ALL
            SELECT min(e.ts),max(e.ts) FROM shared s CROSS JOIN parsed_event e
                WHERE e.job_id=:job AND e.event_id=s.event_id)''')[0]
        if row['first'] is None:
            return None
        # Keep the full final second so alternate spellings of the same
        # fractional timestamp remain in the exact-key bucket.
        return row['first'][:19], row['last'][:19] + '~'

    def predicates(self, filtered, error_only):
        terms = [self.scope]
        if filtered:
            for name, column in [('log_type', 'f.log_type'), ('submodule', 'e.submodule'),
                                 ('level', 'e.level'), ('event_type', 'e.event_type')]:
                if self.filters[name] is not None:
                    terms.append(column + '=:' + name)
            if self.filters['start'] is not None:
                terms.append(f'({TIME_KEY})>=:start')
                terms.append('e.ts>=:coarse_start')
            if self.filters['end'] is not None:
                terms.append(f'({TIME_KEY})<:end')
                terms.append('e.ts<:coarse_end')
        if error_only:
            terms.append(ERROR)
        return ' AND '.join(terms)

    def matches(self, row):
        for name in ('log_type', 'submodule', 'level', 'event_type'):
            if self.filters[name] is not None and self.filters[name] != row[name]:
                return False
        if self.filters['start'] or self.filters['end']:
            if row['ts'] is None:
                return False
            stamp = normalized(row['ts'])
            if self.filters['start'] is not None and stamp < self.filters['start']:
                return False
            if self.filters['end'] is not None and stamp >= self.filters['end']:
                return False
        return True

    def scan(self, direction='after', bound=None, *, inclusive=False, filtered=True, error_only=False, untimed=False):
        """Yield small ID/position batches; comparisons always use exact derived keys."""
        forward = direction == 'after'
        order, compare = ('ASC', '>') if forward else ('DESC', '<')
        op = compare + ('=' if inclusive else '')
        sections = [0, 1] if forward else [1, 0]
        if bound:
            sections = sections[sections.index(bound[0]):]
        if untimed:
            sections = [1]
        where = self.predicates(filtered, error_only)
        for section in sections:
            if section == 1:
                if filtered and (self.filters['start'] or self.filters['end']):
                    continue
                position = bound[2:] if bound and bound[0] == 1 else None
                first = True
                while True:
                    tail = '' if position is None else f' AND (e.file_id,e.byte_offset,e.event_id){op if first else compare}(:file,:offset,:event)'
                    values = dict(zip(('file', 'offset', 'event'), position or ('', 0, '')))
                    rows = self.query('SELECT ' + LIGHT + self.source + ' WHERE ' + where
                        + ' AND e.ts IS NULL' + tail + f' ORDER BY e.file_id {order},e.byte_offset {order},e.event_id {order} LIMIT {self.batch_size}', **values)
                    yield from rows
                    if len(rows) < self.batch_size:
                        break
                    position, first = key(rows[-1])[2:], False
                continue
            bounds = self.timed_bounds
            if bounds is None:
                continue
            low, high = bounds
            if filtered and self.filters['start']:
                low = max(low, self.filters['start'][:19])
            if filtered and self.filters['end']:
                high = min(high, second_after(self.filters['end']))
            coarse = (bound[1][:19] if forward else second_after(bound[1])) if bound and bound[0] == 0 else (low if forward else high)
            coarse = max(low, coarse) if forward else min(high, coarse)
            position = bound[1:] if bound and bound[0] == 0 else None
            first = True
            while (low <= coarse < high if forward else low < coarse <= high):
                # Skip empty seconds/days using the existing raw-ts index.
                window = 'e.ts>=:coarse AND e.ts<:high' if forward else 'e.ts<:coarse AND e.ts>=:low'
                found = self.query('SELECT e.ts' + self.source + ' WHERE ' + where + ' AND ' + window
                                   + f' ORDER BY e.ts {order} LIMIT 1', coarse=coarse, low=low, high=high)
                if not found:
                    break
                raw = found[0]['ts']
                if ts_micros(raw) is None:
                    invalid_evidence()
                bucket, end = raw[:19], second_after(raw)
                tail = '' if position is None else f' AND (({TIME_KEY}),e.file_id,e.byte_offset,e.event_id){op if first else compare}(:time,:file,:offset,:event)'
                values = dict(zip(('time', 'file', 'offset', 'event'), position or ('', '', 0, '')))
                rows = self.query('SELECT ' + LIGHT + self.source + ' WHERE ' + where
                    + ' AND e.ts>=:bucket AND e.ts<:bucket_end' + tail
                    + f' ORDER BY ({TIME_KEY}) {order},e.file_id {order},e.byte_offset {order},e.event_id {order} LIMIT {self.batch_size}',
                    bucket=bucket, bucket_end=end, **values)
                yield from rows
                if len(rows) == self.batch_size:
                    position, first = key(rows[-1])[1:], False
                    coarse = bucket if forward else min(high, end)
                else:
                    coarse = end if forward else bucket

    def selected(self, direction='after', bound=None, *, inclusive=False):
        if not self.filters['near_errors']:
            yield from self.scan(direction, bound, inclusive=inclusive)
            return
        forward = direction == 'after'
        if bound is None:
            edge = self.filters['start'] if forward else self.filters['end']
            if edge:
                bound, inclusive = [0, edge, '', 0, ''], forward
        previous = deque(maxlen=15)
        if bound:
            prefix = list(islice(self.scan('before' if forward else 'after', bound, inclusive=not inclusive, filtered=False), 15))
            previous.extend(reversed(prefix))
        stream = self.scan(direction, bound, inclusive=inclusive, filtered=False)
        upcoming = deque(islice(stream, 16))
        while upcoming:
            row = upcoming[0]
            if ((forward and self.filters['end'] and (row['ts'] is None or normalized(row['ts']) >= self.filters['end']))
                or (not forward and self.filters['start'] and row['ts'] is not None and normalized(row['ts']) < self.filters['start'])):
                break
            if self.matches(row) and any(near_seed(event) for event in (*previous, *upcoming)):
                yield row
            previous.append(upcoming.popleft())
            following = next(stream, None)
            if following is not None:
                upcoming.append(following)

    def untimed_count(self):
        if self.filters['start'] or self.filters['end']:
            return 0
        if self.filters['near_errors']:
            return sum(1 for _ in self.selected(bound=[1, '', '', 0, ''], inclusive=True))
        return self.query('SELECT count(*) AS n' + self.source + ' WHERE '
                          + self.predicates(True, False) + ' AND e.ts IS NULL')[0]['n']

    def anchor(self, event_id):
        source = self.source.replace(' INDEXED BY ix_parsed_event_2', '')
        rows = self.query('SELECT ' + LIGHT + source + ' WHERE e.job_id=:job AND e.event_id=:anchor', anchor=event_id)
        if not rows:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '이벤트를 찾을 수 없습니다.')
        row = rows[0]
        if not self.matches(row) or not self.query('SELECT 1' + source + ' WHERE ' + self.scope + ' AND e.event_id=:anchor', anchor=event_id):
            raise ApiError(422, 'VALIDATION_ERROR', 'anchor가 현재 공정 또는 필터 범위 밖입니다.')
        selected = next(self.selected(bound=key(row), inclusive=True), None)
        if selected is None or selected['event_id'] != event_id:
            raise ApiError(422, 'VALIDATION_ERROR', 'anchor가 현재 필터 범위 밖입니다.')
        return key(row)

    def hydrate(self, rows):
        ids = json.dumps([row['event_id'] for row in rows])
        records = self.query('''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version
            FROM parsed_event e JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
            JOIN analysis_job j ON j.job_id=e.job_id
            WHERE e.job_id=:job AND e.event_id IN (SELECT value FROM json_each(:ids))''', ids=ids)
        indexed = {row['event_id']: row for row in records}
        return [indexed[row['event_id']] for row in rows]
