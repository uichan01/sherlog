"""BE 1 bounded transport. BE 2 DTO/segment semantics remain owned by -180.

At most two DATA FileResults are resident: the one being stored and the next one
DATA is already producing (-552). No day-wide collection, JSON hydration on read,
schema change, deeper prefetch queue, or implicit job completion is performed here.
"""
from dataclasses import asdict, dataclass
import asyncio
import json
from pathlib import Path
import time
import threading
import uuid

from api.errors import ApiError
from api.event_rows import COLUMNS, EVENT_TYPE, OFFSET, RowRead, read_rows, to_rows
from api.job_repository import JobCancelled, file_record, job_row
from parsing.models import PROCESS_EVENTS
from parsing.engine import MAX_ALARM_FILE_BYTES, MAX_FILE_BYTES
from storage import encode_json


PROCESS_TYPES = frozenset(event.value for event in PROCESS_EVENTS)  # row values are plain strings
DEFAULT_FIELDS = ('event_id', 'line_no', 'byte_offset', 'ts', 'submodule',
                  'function', 'event_type', 'process_type', 'status')
INSERT = ('INSERT INTO parsed_event(job_id,file_id,' + ','.join(COLUMNS) +
          ') VALUES (' + ','.join('?' for _ in range(len(COLUMNS) + 2)) + ')')


async def data_results(jobs, profile, **options):
    """Offload blocking DATA pipe reads, keeping one next() running one file ahead.

    -552: the next file is parsed and received while the caller stores this one,
    so DATA time overlaps storage instead of adding to it. Relay cancellation into
    DATA, then drain the in-flight next() before close. Repeated task cancellation
    must not close a still-running Python generator.
    -560: workers send parsed_event rows (api.event_rows), not ParsedEvent objects.
    """
    from parsing.runner import parse_files
    options.setdefault('workers', 1)
    own_cancel = options.get('cancel_event') is None
    cancel = threading.Event() if own_cancel else options['cancel_event']
    options['cancel_event'] = cancel
    iterator = parse_files(jobs, profile, reader=read_rows, **options)
    request = lambda: asyncio.create_task(asyncio.to_thread(next, iterator, None))
    work = request()
    try:
        while True:
            try:
                item = await asyncio.shield(work)
            except asyncio.CancelledError:
                cancel.set()
                raise
            if item is None:
                return
            work = request()
            yield item
            del item
    finally:
        if own_cancel:
            cancel.set()
        interrupted = False
        while not work.done():
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                interrupted = True  # shutdown may follow a user cancellation
            except Exception:
                break
        if not work.cancelled():
            work.exception()  # consume DATA's cancellation/worker failure
        del work
        await asyncio.to_thread(iterator.close)
        if interrupted:
            raise asyncio.CancelledError()


@dataclass(frozen=True)
class BatchLimits:
    max_rows: int = 5000
    max_bytes: int = 4 * 1024 * 1024

    def __post_init__(self):
        if (type(self.max_rows) is not int or not 1 <= self.max_rows <= 5000 or
                type(self.max_bytes) is not int or not 256 <= self.max_bytes <= 16 * 1024 * 1024):
            raise ValueError('Batch limits must be 1..5000 rows and 256..16777216 bytes.')


@dataclass
class IngestMetrics:
    files: int = 0
    failed_files: int = 0
    events: int = 0
    batches: int = 0
    input_wait_seconds: float = 0
    parse_reported_seconds: float = 0
    elapsed_seconds: float = 0
    serialization_seconds: float = 0
    write_wait_seconds: float = 0
    sql_seconds: float = 0
    max_batch_rows: int = 0
    max_batch_bytes: int = 0
    db_bytes: int | None = None
    wal_bytes: int | None = None
    shm_bytes: int | None = None
    max_observed_db_bytes: int | None = None
    max_observed_wal_bytes: int | None = None
    max_observed_shm_bytes: int | None = None

    def sample(self, database):
        for name, suffix in (('db', ''), ('wal', '-wal'), ('shm', '-shm')):
            try:
                size = Path(str(database.path) + suffix).stat().st_size
            except FileNotFoundError:
                size = 0
            except OSError:
                size = None
            setattr(self, name + '_bytes', size)
            peak = 'max_observed_' + name + '_bytes'
            if size is not None:
                setattr(self, peak, max(getattr(self, peak) or 0, size))


def invalid(code='INVALID_EVENT_INPUT'):
    return ApiError(409, code, '이벤트 입력·파일 처리 상태를 확인하세요.')


def row_bytes(values):
    """Batch budget of one row: UTF-8 bytes of its text values plus 8 per column.

    -547: measured from the values instead of JSON-encoding the whole row a second time.
    """
    text = ''.join([v for v in values if type(v) is str])
    return (len(text) if text.isascii() else len(text.encode('utf-8'))) + 8 * len(values)


class EventIngest:
    def __init__(self, context, limits=None):
        self.context = context
        self.database = context.service.database
        self.limits = limits or BatchLimits()
        self.metrics = IngestMetrics()
        self.job = None  # (profile_version, mode): fixed for a job, re-checked by every write

    async def _write(self, callback):
        def measured(unit, row):
            start = time.perf_counter()
            try:
                return callback(unit, row)
            finally:
                self.metrics.sql_seconds += time.perf_counter() - start
        start = time.perf_counter()
        try:
            return await self.context.service.repository.batch(self.context.job_id, measured)
        finally:
            self.metrics.write_wait_seconds += time.perf_counter() - start
            self.metrics.sample(self.database)

    async def consume(self, source):
        """Own/close an async FileResult iterator; await every commit before anext.

        Exceptions leave committed batches and pending file metadata for the job
        failure/cancellation path. Callers must propagate them to JobService.
        """
        iterator = aiter(source)
        started = time.perf_counter()
        try:
            while True:
                # -547: the in-memory signal, not a writer round trip per file. JobService.cancel
                # sets it after the DB; every write below re-checks the job in the DB anyway.
                if self.context.cancellation.is_set():
                    raise JobCancelled()
                start = time.perf_counter()
                try:
                    result = await anext(iterator)
                except StopAsyncIteration:
                    break
                finally:
                    self.metrics.input_wait_seconds += time.perf_counter() - start
                try:
                    await self._file(result)
                finally:
                    del result  # release before waiting for the next DATA result
            self.metrics.elapsed_seconds = time.perf_counter() - started
            return asdict(self.metrics)
        finally:
            close = getattr(iterator, 'aclose', None)
            if close is not None:
                await close()

    async def _file(self, result):
        """One writer transaction per stored batch (-547; before: check, reserve, stats, batches, finish).

        The first write reserves the file and records its read state and stats, the last one marks
        it stored. A file whose events fit one batch is reserved, stored and finished in one commit.
        """
        job = result.job
        log = job.log_file
        if job.state is not None:
            raise invalid('INCREMENTAL_REUSE_UNSUPPORTED')
        if self.job is None:
            self.job = await self._write(lambda u, r: (r['profile_version'], json.loads(r['config_json'])['mode']))
        profile, mode = self.job
        token = uuid.uuid4().hex
        file_id = None

        def write(unit, row, values=(), *, finish=False, state=None, stats=None, error=None, last_line=0):
            if row['status'] != 'parsing' or row['profile_version'] != profile:
                raise invalid()
            if file_id is None:  # first write: reserve the file
                file = unit.fetchone('SELECT * FROM log_file WHERE job_id=? AND source_root=? AND source_file=?',
                                     (self.context.job_id, log.source_root, log.source_file))
                if file is None:
                    raise invalid()
                meta = json.loads(file['parse_stats_json'])
                if file_record(file).state != 'pending' or '_event_stream' in meta:
                    raise invalid('FILE_ALREADY_INGESTED')
                if (file['log_type'], file['size_bytes'], file['mtime'], file['read_offset'], file['line_count']) != (log.log_type, log.size, log.mtime, 0, 0):
                    raise invalid('SOURCE_CHANGED')
                stream = meta['_event_stream'] = dict(token=token, phase='writing', stored_events=0, last_line=0)
                target = file['file_id']
            else:
                target = file_id
                meta = json.loads(unit.fetchone('SELECT parse_stats_json FROM log_file WHERE job_id=? AND file_id=?',
                                                (self.context.job_id, target))['parse_stats_json'])
                stream = meta.get('_event_stream', {})
                if stream.get('token') != token or stream.get('phase') != 'writing' or meta.get('state', 'pending') != 'pending':
                    raise invalid('FILE_ALREADY_INGESTED')
            if values:
                prefix = (self.context.job_id, target)
                unit.executemany(INSERT, [prefix + value for value in values])
                stream['stored_events'] += len(values)
                stream['last_line'] = last_line
            if state is not None:
                meta.update(stats=stats, error=error, state='failed' if error else ('parsed' if finish else 'pending'))
                unit.execute('UPDATE log_file SET size_bytes=?,mtime=?,read_offset=?,line_count=? WHERE job_id=? AND file_id=?',
                             (state.size, state.mtime, state.read_offset, state.line_count, self.context.job_id, target))
            elif error:
                meta.update(state='failed', stats=None, error=error)
            if finish:
                stream['phase'] = 'failed' if error else 'stored'
            unit.execute('UPDATE log_file SET parse_stats_json=? WHERE job_id=? AND file_id=?',
                         (encode_json(meta), self.context.job_id, target))
            return target

        if result.error is not None or result.read is None:
            code = {'timeout': 'PARSE_TIMEOUT', 'unknown_log_type': 'UNKNOWN_LOG_TYPE',
                    'too_large': 'FILE_TOO_LARGE'}.get(result.error, 'FILE_PARSE_FAILED')
            await self._write(lambda u, r: write(u, r, finish=True, error=code))
            limit_mib = (MAX_ALARM_FILE_BYTES if log.log_type == 'alarm' else MAX_FILE_BYTES) // (1024 * 1024)
            await self.context.issue(code, f'크기 상한({limit_mib}MiB)을 넘어 이 파일만 분석에서 뺐습니다.' if code == 'FILE_TOO_LARGE'
                                     else '파일 파싱을 완료하지 못했습니다.', source_root=log.source_root)
            self.metrics.failed_files += 1
            self.metrics.files += 1
            return
        read = result.read
        if not isinstance(read, RowRead):  # in-process callers (tests, scripts) still pass ParsedEvent objects
            start = time.perf_counter()
            read = to_rows(read)
            self.metrics.serialization_seconds += time.perf_counter() - start
        state = read.state
        if ((state.source_root, state.source_file, state.log_type, state.profile_version, state.size, state.mtime) !=
                (log.source_root, log.source_file, log.log_type, profile, log.size, log.mtime) or
                (read.stats.source_root, read.stats.source_file) != (log.source_root, log.source_file)):
            raise invalid('SOURCE_CHANGED')
        # Every event must be this file's, in this job's profile version: checked once per file,
        # before any write, from the distinct identities the worker reports (-560).
        if read.identities - {(log.source_root, log.source_file, log.log_type, profile)}:
            raise invalid()
        stats = read.stats.model_dump(mode='json', exclude={'source_root', 'source_file'})
        self.metrics.parse_reported_seconds += read.stats.elapsed_ms / 1000
        batch, size, previous_line, previous_offset, stored_line = [], 0, 0, -1, 0

        async def flush(finish):
            nonlocal batch, size, file_id
            rows, line = batch, stored_line
            # The read state and stats go with the first write (partial-file evidence) and the last.
            first = file_id is None
            file_id = await self._write(lambda u, r: write(u, r, rows, last_line=line, finish=finish,
                                                           **(dict(state=state, stats=stats) if first or finish else {})))
            if rows:
                self.metrics.events += len(rows)
                self.metrics.batches += 1
                self.metrics.max_batch_rows = max(self.metrics.max_batch_rows, len(rows))
                self.metrics.max_batch_bytes = max(self.metrics.max_batch_bytes, size)
            batch, size = [], 0

        for line_no, values in read.rows:
            offset = values[OFFSET]
            if (line_no <= previous_line or offset <= previous_offset or
                    line_no > state.line_count + 1 or offset >= state.size):
                raise invalid()
            previous_line, previous_offset = line_no, offset
            if mode == 'process_index' and values[EVENT_TYPE] not in PROCESS_TYPES:
                continue
            start = time.perf_counter()
            cost = row_bytes(values)
            self.metrics.serialization_seconds += time.perf_counter() - start
            if cost > self.limits.max_bytes:
                raise ApiError(413, 'EVENT_TOO_LARGE', '단일 이벤트가 저장 배치 크기를 초과했습니다.')
            if batch and (len(batch) >= self.limits.max_rows or size + cost > self.limits.max_bytes):
                await flush(False)
            batch.append(values)
            size += cost
            stored_line = line_no
        await flush(True)
        self.metrics.files += 1


def iter_file_batches(context, file_id, *, fields=DEFAULT_FIELDS, limits=None):
    """Internal primitive DB projection, in physical line order, short snapshots.

    Numeric source-line key windows use the existing (job_id,event_id) PK.
    They avoid a day-wide sort/scan and do not require a schema-v2 index change.
    JSON columns stay TEXT; the -180 adapter chooses/decodes only needed fields.
    """
    limits = limits or BatchLimits()
    fields = tuple(fields)
    if not fields or len(set(fields)) != len(fields) or set(fields) - set(COLUMNS + ('line_no',)):
        raise ValueError('Select unique, allowlisted event fields.')
    database = context.service.database
    after, seen = 0, 0
    while True:
        with database.reader() as unit, unit.query_budget(5):
            row = job_row(unit, context.job_id)
            if (row['status'] not in ('parsing', 'analyzing') or context.cancellation.is_set() or
                    json.loads(row['error_json'] or '{}').get('cancel_requested')):
                raise invalid('INVALID_JOB_STATE')
            file = unit.fetchone('SELECT * FROM log_file WHERE job_id=? AND file_id=?', (context.job_id, file_id))
            if file is None:
                raise invalid()
            stream = json.loads(file['parse_stats_json']).get('_event_stream', {})
            if stream.get('phase') != 'stored' or file_record(file).state != 'parsed':
                raise invalid('FILE_NOT_READY')
            end = stream['last_line']
            if after >= end:
                if seen != stream['stored_events']:
                    raise invalid('EVENT_COUNT_MISMATCH')
                return
            # Digits never need JSON escaping, so a key's encoded size is the prefix's plus its digit count.
            prefix = f"{file['source_root']}/{file['source_file']}:"
            base = len(json.dumps(prefix, ensure_ascii=False).encode('utf-8')) + 1
            keys, key_bytes = [], 2
            for line in range(after + 1, min(end, after + limits.max_rows) + 1):
                cost = base + len(str(line))
                if key_bytes + cost > limits.max_bytes:
                    break
                keys.append(prefix + str(line))
                key_bytes += cost
            if not keys:
                raise ApiError(413, 'EVENT_TOO_LARGE', '이벤트 키가 조회 배치 크기를 초과했습니다.')
            expressions = {c: ('CAST(q.key AS INTEGER)+?' if c == 'line_no' else 'e.' + c) for c in fields}
            costs = '+'.join('24' if c == 'line_no' else f'coalesce(length(CAST(e.{c} AS BLOB)),0)+24' for c in fields)
            # CROSS JOIN keeps the bounded key list outermost, then PK lookups. One pass: rows stream in line
            # order with their size and stop at the byte limit, so rows past the cut never reach Python.
            sql = ('SELECT ' + ','.join(expressions[c] + ' AS ' + c for c in fields) +
                   ',CAST(q.key AS INTEGER) AS _ordinal,' + costs + ' AS _bytes'
                   ' FROM json_each(?) q CROSS JOIN parsed_event e'
                   ' ON e.job_id=? AND e.event_id=q.value AND e.file_id=? ORDER BY CAST(q.key AS INTEGER)')
            params = ((after + 1,) if 'line_no' in fields else ()) + (encode_json(keys), context.job_id, file_id)
            rows, take, used = [], len(keys), 0
            for item in unit.iterate(sql, params):
                if used + item['_bytes'] > limits.max_bytes:
                    take = item['_ordinal']
                    break
                used += item['_bytes']
                rows.append({c: item[c] for c in fields})
            if not rows and take < len(keys):
                raise ApiError(413, 'EVENT_TOO_LARGE', '단일 이벤트가 조회 배치 크기를 초과했습니다.')
            after += take
            seen += len(rows)
            # The last page settles the count in its own snapshot instead of opening one more.
            done = after >= end
            if done and seen != stream['stored_events']:
                raise invalid('EVENT_COUNT_MISMATCH')
        if rows:
            yield rows
        if done:
            return
        del rows, keys
