"""Synthetic DATA -> executor port -> real SQLite boundaries, not a BE 2 mock."""
import gc
import asyncio
import json
import weakref
import threading

import pytest

from api.errors import ApiError
from api.event_ingest import BatchLimits, EventIngest, data_results
from api.event_rows import RowRead
from api.event_repository import event_row, restore_event
from api.job_repository import JobCancelled
from parsing.engine import IncrementalRead, read_incremental
from parsing.models import FileState, LogFile, ParseStats, ParsedEvent
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, FileResult
from test_jobs_api import prepared, running, create, call, context, file, rows
from test_profiles_api import profile


def test_data_bridge_does_not_set_borrowed_cancel_event_on_success(monkeypatch):
    from parsing import runner
    signal=threading.Event()
    def source(*args,**kwargs):
        assert kwargs['cancel_event'] is signal
        yield 'synthetic transport item'
    monkeypatch.setattr(runner,'parse_files',source)
    async def consume():return [item async for item in data_results([],None,cancel_event=signal)]
    assert asyncio.run(consume())==['synthetic transport item']
    assert not signal.is_set()


def test_repeated_cancel_drains_data_thread_before_closing_generator(monkeypatch):
    from parsing import runner
    entered=threading.Event();cancelling=threading.Event();release=threading.Event();closed=threading.Event()
    def source(*args,**kwargs):
        try:
            entered.set()
            assert kwargs['cancel_event'].wait(3)
            cancelling.set()
            assert release.wait(3)
            return
            yield
        finally:closed.set()
    monkeypatch.setattr(runner,'parse_files',source)
    async def check():
        stream=data_results([],None)
        work=asyncio.create_task(anext(stream))
        try:
            while not entered.is_set():await asyncio.sleep(.01)
            work.cancel()
            while not cancelling.is_set():await asyncio.sleep(.01)
            work.cancel()
            release.set()
            with pytest.raises(asyncio.CancelledError):await work
            await stream.aclose()
            assert closed.is_set()
        finally:release.set()
    asyncio.run(asyncio.wait_for(check(),5))


def test_next_file_is_requested_while_the_caller_stores_the_previous_one(monkeypatch):
    from parsing import runner
    asked=threading.Event()
    def source(*args,**kwargs):
        yield 'first'
        asked.set()  # DATA was asked for the second file before the caller came back
        yield 'second'
    monkeypatch.setattr(runner,'parse_files',source)
    async def check():
        stream=data_results([],None)
        assert await anext(stream)=='first'
        while not asked.is_set():await asyncio.sleep(.01)  # the caller is still "storing" the first file
        assert [item async for item in stream]==['second']
    asyncio.run(asyncio.wait_for(check(),5))


def test_closing_early_cancels_and_drains_the_file_already_requested(monkeypatch):
    from parsing import runner
    running=threading.Event();closed=threading.Event()
    def source(*args,**kwargs):
        try:
            yield 'first'
            running.set()
            assert kwargs['cancel_event'].wait(3)  # DATA stops on its own cancel signal, like run_jobs
            raise InterruptedError('File work cancelled.')
        finally:closed.set()
    monkeypatch.setattr(runner,'parse_files',source)
    async def check():
        stream=data_results([],None)
        assert await anext(stream)=='first'
        while not running.is_set():await asyncio.sleep(.01)
        await stream.aclose()  # must not close the generator while another thread runs it
        assert closed.is_set()
    asyncio.run(asyncio.wait_for(check(),5))


def setup(prepared, *, mode='full'):
    client, runtime, day = prepared
    key = create(client, mode=mode).json()['job_id']
    call(client, runtime.jobs.repository.start, key)
    return client, runtime, day, key, context(runtime, key)


def result(day, number=1, lines=12, message='한글 value', gaps=False):
    name = f'20261006/sequence{number}.log'
    events = [ParsedEvent(event_id=f'Module1/{name}:{i}', source_root='Module1', source_file=name,
                          line_no=i, byte_offset=(i-1)*100, pm='Module1', log_type='sequence',
                          ts=f'2026-10-06T01:00:{(lines-i)%60:02d}.120000',
                          event_type='info', parse_status='ok', message=message,
                          args=['a', '한글'], params=[dict(name='P', value=1.2)], attrs={'x': ['y']},
                          profile_version='synthetic-v1') for i in range(1, lines+1)
              if not gaps or i % 3 == 1]
    log = LogFile(source_root='Module1', source_file=name, date='20261006', log_type='sequence', size=lines*100, mtime=0)
    state = FileState(**log.model_dump(exclude={'is_process_file'}), pm='Module1', read_offset=lines*100,
                      line_count=lines, profile_version='synthetic-v1')
    stats = ParseStats(source_root='Module1', source_file=name, ok=len(events), partial=0, unparsed=0,
                       continued=lines-len(events), elapsed_ms=12)
    return FileResult(FileJob(day / name, log), IncrementalRead(events, stats, state, False))


def register(client, ctx, item, number=1):
    log = item.job.log_file
    call(client, ctx.put_file, file(number, source_file=log.source_file, log_type=log.log_type,
                                    size_bytes=log.size, mtime=log.mtime))


async def once(item):
    yield item


def test_roundtrip_order_projection_and_metrics(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, gaps=True)
    register(client, ctx, item)
    metrics = call(client, ctx.persist_files, once(item), limits=BatchLimits(2, 1024))
    assert (metrics['files'], metrics['events'], metrics['batches']) == (1, 4, 2)
    assert metrics['max_batch_rows'] == 2 and metrics['max_batch_bytes'] <= 1024
    assert metrics['write_wait_seconds'] >= metrics['sql_seconds'] > 0
    assert metrics['db_bytes'] > 0 and metrics['wal_bytes'] >= 0 and metrics['shm_bytes'] >= 0
    pages = list(ctx.event_batches('f1', fields=('line_no', 'event_id', 'ts'), limits=BatchLimits(3, 512)))
    projected = [r for page in pages for r in page]
    assert [r['line_no'] for r in projected] == [1, 4, 7, 10]  # numeric, with gaps, TS inversion
    assert all(set(r) == {'line_no', 'event_id', 'ts'} for r in projected)
    with runtime.database.reader() as unit:
        for event in item.read.events:
            assert restore_event(event_row(unit, key, event.event_id)) == event
    response = client.get(f'/api/jobs/{key}/event', params={'event_id': item.read.events[0].event_id})
    assert response.status_code == 200, response.text
    assert response.json()['record']['event'] == item.read.events[0].model_dump(mode='json')
    saved = rows(runtime, 'log_file')[0]
    meta = json.loads(saved['parse_stats_json'])
    assert meta['state'] == 'parsed' and meta['stats']['continued'] == 8
    assert meta['_event_stream']['stored_events'] == 4 and saved['line_count'] == 12
    assert runtime.jobs.repository.get(key).status == 'parsing'  # no fabricated completion
    with pytest.raises(ApiError) as error:
        call(client, ctx.persist_files, once(item))
    assert error.value.code == 'FILE_ALREADY_INGESTED'


def test_a_file_that_fits_one_batch_is_stored_in_one_writer_transaction(prepared, monkeypatch):
    client, runtime, day, key, ctx = setup(prepared)
    items = [result(day, n) for n in (1, 2)]
    for n, item in enumerate(items, 1):
        register(client, ctx, item, n)
    writes, original = [], type(runtime.database).awrite
    async def counting(self, operation):
        writes.append(1)
        return await original(self, operation)
    monkeypatch.setattr(type(runtime.database), 'awrite', counting)
    async def source():
        for item in items:
            yield item
    metrics = call(client, ctx.persist_files, source())
    # -547: one read of the job's profile/mode, then one commit per file (before: check, reserve, stats, batch, finish)
    assert len(writes) == 3 and metrics['events'] == 24 and metrics['batches'] == 2
    saved = [json.loads(r['parse_stats_json']) for r in rows(runtime, 'log_file')]
    assert [(m['state'], m['_event_stream']['phase'], m['_event_stream']['stored_events']) for m in saved] == [('parsed', 'stored', 12)] * 2


def test_row_budget_counts_utf8_bytes_of_text_values():
    from api.event_ingest import row_bytes
    assert row_bytes(('ab', None, 3)) == 2 + 8 * 3
    assert row_bytes(('가', 'b')) == 3 + 1 + 8 * 2  # Hangul is 3 bytes in UTF-8


def test_failure_before_the_first_batch_leaves_no_reservation(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=3)
    item.read.events[0] = item.read.events[0].model_copy(update={'profile_version': 'other'})
    register(client, ctx, item)
    with pytest.raises(ApiError):
        call(client, ctx.persist_files, once(item))
    saved = json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])
    assert saved['state'] == 'pending' and '_event_stream' not in saved and not rows(runtime, 'parsed_event')


def test_workers_send_rows_not_event_objects(prepared):
    client, runtime, day = prepared
    value = ParsingProfile.model_validate(profile())
    path = day / 'sequence.log'
    stat = path.stat()
    log = LogFile(source_root='Module1', source_file='20261006/sequence.log', date='20261006',
                  log_type='sequence', size=stat.st_size, mtime=stat.st_mtime)
    async def first():
        stream = data_results([FileJob(path, log, pm='Module1')], value)
        try:
            return await anext(stream)
        finally:
            await stream.aclose()
    item = asyncio.run(first())
    assert isinstance(item.read, RowRead) and item.read.rows
    assert all(type(line) is int and type(row) is tuple for line, row in item.read.rows)
    assert item.read.identities == {('Module1', '20261006/sequence.log', 'sequence', value.version_id)}


def test_an_event_from_another_profile_mid_file_stores_nothing(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=6)
    item.read.events[4] = item.read.events[4].model_copy(update={'profile_version': 'other'})
    register(client, ctx, item)
    with pytest.raises(ApiError) as error:
        call(client, ctx.persist_files, once(item), limits=BatchLimits(2, 2048))
    assert error.value.code == 'INVALID_EVENT_INPUT' and not rows(runtime, 'parsed_event')


def test_put_files_registers_all_or_none(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    with pytest.raises(ApiError) as error:
        call(client, ctx.put_files, [file(1), file(2, source_root='elsewhere')])
    assert error.value.code == 'INVALID_JOB_STATE' and not rows(runtime, 'log_file')
    call(client, ctx.put_files, [file(1), file(2)])
    assert sorted(r['file_id'] for r in rows(runtime, 'log_file')) == ['f1', 'f2']


def test_actual_data_and_final_incomplete_line(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    path = day / 'sequence1.log'
    path.write_bytes(b'2026-10-06 10:00:00 hello\n2026-10-06 10:00:01 tail')
    stat = path.stat()
    log = LogFile(source_root='Module1', source_file='20261006/sequence1.log', date='20261006',
                  log_type='sequence', size=stat.st_size, mtime=stat.st_mtime)
    value = ParsingProfile.model_validate(profile())
    read = read_incremental(path, log_file=log, log_profile=value.log_types[0],
                            profile_version=value.version_id, pm='Module1')
    item = FileResult(FileJob(path, log), read)
    register(client, ctx, item)
    call(client, ctx.persist_files, once(item))
    projected = [r for p in ctx.event_batches('f1') for r in p]
    assert [r['line_no'] for r in projected] == [1, 2]
    assert read.state.line_count == 1
    with runtime.database.reader() as unit:
        assert [restore_event(event_row(unit, key, e.event_id)) for e in read.events] == read.events


def test_actual_worker_runner_to_sqlite(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    value = ParsingProfile.model_validate(profile())
    path = day / 'sequence.log'
    stat = path.stat()
    log = LogFile(source_root='Module1', source_file='20261006/sequence.log', date='20261006',
                  log_type='sequence', size=stat.st_size, mtime=stat.st_mtime)
    register(client, ctx, FileResult(FileJob(path, log), None))
    metrics = call(client, ctx.persist_parsed_files, [FileJob(path, log, pm='Module1')], value, workers=1)
    assert metrics['files'] == metrics['events'] == 1
    assert next(ctx.event_batches('f1'))[0]['event_id'] == 'Module1/20261006/sequence.log:1'


def test_query_uses_existing_pk_and_not_full_event_scan(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    with runtime.database.reader() as unit:
        plan = unit.fetchall('EXPLAIN QUERY PLAN SELECT e.event_id FROM json_each(?) q CROSS JOIN parsed_event e '
                             'ON e.job_id=? AND e.event_id=q.value AND e.file_id=? ORDER BY CAST(q.key AS INTEGER)',
                             ('["Module1/20261006/sequence.log:1"]', key, 'f1'))
    detail = ' '.join(r['detail'] for r in plan)
    assert 'SEARCH e USING INDEX sqlite_autoindex_parsed_event_1 (job_id=? AND event_id=?)' in detail
    assert 'SCAN e' not in detail


def test_releases_result_before_requesting_next_and_no_prefetch(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    for i in range(1, 17):
        register(client, ctx, result(day, i), i)
    async def source():
        prior = None
        for i in range(1, 17):
            gc.collect()
            if prior:
                assert prior() is None
            assert len(rows(runtime, 'parsed_event')) == (i-1)*12  # writer drained
            item = result(day, i)
            prior = weakref.ref(item.read.events[0])
            yield item
            del item
    metrics = call(client, ctx.persist_files, source(), limits=BatchLimits(3, 1024))
    assert metrics['events'] == 192 and metrics['max_batch_rows'] <= 3


def test_cancel_after_committed_batch_stops_input_and_closes_source(prepared, monkeypatch):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day)
    register(client, ctx, item)
    ingest = EventIngest(ctx, BatchLimits(2, 2048))
    original = ingest._write
    async def write(fn):
        value = await original(fn)
        if len(rows(runtime, 'parsed_event')) == 2:
            await runtime.jobs.cancel(key)
        return value
    monkeypatch.setattr(ingest, '_write', write)
    closed = []
    async def source():
        try:
            yield item
            pytest.fail('must not request another file')
        finally:
            closed.append(True)
    with pytest.raises(JobCancelled):
        call(client, ingest.consume, source())
    assert closed == [True] and len(rows(runtime, 'parsed_event')) == 2
    assert json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])['state'] == 'cancelled'


def test_mid_batch_sql_failure_rolls_back_only_current_batch(prepared, monkeypatch):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=6)
    register(client, ctx, item)
    from storage import UnitOfWork
    original = UnitOfWork.executemany
    def fail(unit, sql, values):
        if sql.startswith('INSERT INTO parsed_event') and values[0][2].endswith(':3'):
            original(unit, sql, values[:1])
            raise RuntimeError('synthetic failure')
        return original(unit, sql, values)
    monkeypatch.setattr(UnitOfWork, 'executemany', fail)
    with pytest.raises(RuntimeError):
        call(client, ctx.persist_files, once(item), limits=BatchLimits(2, 2048))
    assert len(rows(runtime, 'parsed_event')) == 2
    meta = json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])
    assert meta['state'] == 'pending' and meta['_event_stream']['stored_events'] == 2
    with pytest.raises(ApiError):
        list(ctx.event_batches('f1'))


def test_executor_failure_finalizes_partial_file_and_preserves_evidence(prepared):
    client, runtime, day = prepared
    item = result(day, lines=5)
    # A position error is caught mid-file (identities are checked once up front, -560).
    item.read.events[4] = item.read.events[4].model_copy(update={'byte_offset': 0, 'message': 'PRIVATE'})
    async def executor(ctx):
        await ctx.put_file(file(size_bytes=500))
        await ctx.persist_files(once(item), limits=BatchLimits(2, 2048))
    runtime.jobs.executor = executor
    key = create(client).json()['job_id']
    async def finished():
        await asyncio.gather(*tuple(runtime.jobs.tasks.values()))
    call(client, finished)
    assert runtime.jobs.repository.get(key).status == 'failed'
    assert len(rows(runtime, 'parsed_event')) == 2
    saved = json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])
    assert saved['state'] == 'failed' and saved['stats']['ok'] == 5
    assert saved['_event_stream']['stored_events'] == 2
    assert 'PRIVATE' not in json.dumps(rows(runtime))


def test_cancel_requested_in_db_prevents_further_projection(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=1)
    register(client, ctx, item)
    call(client, ctx.persist_files, once(item))
    call(client, runtime.jobs.repository.cancel, key)  # signal is intentionally unset
    with pytest.raises(ApiError) as exc:
        list(ctx.event_batches('f1'))
    assert exc.value.code == 'INVALID_JOB_STATE'


def test_byte_limits_oversize_and_primitive_json(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=4, message='가'*100)
    register(client, ctx, item)
    metrics = call(client, ctx.persist_files, once(item), limits=BatchLimits(5000, 1000))
    assert metrics['batches'] == 4 and metrics['max_batch_bytes'] <= 1000
    pages = list(ctx.event_batches('f1', fields=('message', 'attrs_json'), limits=BatchLimits(5000, 700)))
    assert len(pages) == 4 and all(isinstance(p[0]['attrs_json'], str) for p in pages)
    with pytest.raises(ApiError) as exc:
        list(ctx.event_batches('f1', fields=('message',), limits=BatchLimits(1, 256)))
    assert exc.value.code == 'EVENT_TOO_LARGE'
    with pytest.raises(ValueError):
        list(ctx.event_batches('f1', fields=('event_id; DELETE FROM parsed_event',)))


def test_oversized_input_never_truncates_or_marks_parsed(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=1, message='가'*1000)
    register(client, ctx, item)
    with pytest.raises(ApiError) as exc:
        call(client, ctx.persist_files, once(item), limits=BatchLimits(2, 1000))
    assert exc.value.code == 'EVENT_TOO_LARGE' and not rows(runtime, 'parsed_event')
    assert json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])['state'] == 'pending'


@pytest.mark.parametrize('reason', ['timeout', 'unknown_log_type', 'PRIVATE/path/error/token'])
def test_parser_failures_use_reviewed_codes(prepared, reason):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day)
    register(client, ctx, item)
    metrics = call(client, ctx.persist_files, once(FileResult(item.job, None, reason)))
    assert metrics['failed_files'] == 1 and not rows(runtime, 'parsed_event')
    assert json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])['state'] == 'failed'
    assert 'PRIVATE' not in json.dumps(rows(runtime))


def test_process_index_keeps_stats_but_only_process_events(prepared):
    client, runtime, day, key, ctx = setup(prepared, mode='process_index')
    item = result(day, lines=3)
    item.read.events[1] = ParsedEvent.model_validate({**item.read.events[1].model_dump(mode='json'),
                                                    'event_type': 'process_run', 'process_type': 'PROC'})
    register(client, ctx, item)
    metrics = call(client, ctx.persist_files, once(item))
    assert metrics['events'] == 1
    assert [r['line_no'] for p in ctx.event_batches('f1') for r in p] == [2]
    assert json.loads(rows(runtime, 'log_file')[0]['parse_stats_json'])['stats']['ok'] == 3


def test_reader_closes_snapshot_before_yield_and_detects_missing_rows(prepared):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=3)
    register(client, ctx, item)
    call(client, ctx.persist_files, once(item))
    iterator = ctx.event_batches('f1', limits=BatchLimits(1, 2048))
    assert next(iterator)[0]['line_no'] == 1
    runtime.database.write(lambda u: u.execute('DELETE FROM parsed_event WHERE job_id=? AND event_id=?',
                                               (key, item.read.events[2].event_id)))
    with pytest.raises(ApiError) as exc:
        list(iterator)
    assert exc.value.code == 'EVENT_COUNT_MISMATCH'


def test_single_page_file_reads_in_one_snapshot(prepared, monkeypatch):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=3)
    register(client, ctx, item)
    call(client, ctx.persist_files, once(item))
    opened, original = [], type(runtime.database).reader
    def counting(self):
        opened.append(1)
        return original(self)
    monkeypatch.setattr(type(runtime.database), 'reader', counting)
    assert [r['line_no'] for p in ctx.event_batches('f1') for r in p] == [1, 2, 3]
    assert len(opened) == 1  # -300: the last page settles the count without another connection


@pytest.mark.parametrize('change', ['profile', 'order', 'source', 'offset', 'state'])
def test_invalid_input_is_never_silently_accepted(prepared, change):
    client, runtime, day, key, ctx = setup(prepared)
    item = result(day, lines=3)
    register(client, ctx, item)
    if change == 'profile':
        item.read.events[0] = item.read.events[0].model_copy(update={'profile_version': 'other'})
    elif change == 'order':
        item.read.events.reverse()
    elif change == 'source':
        item = item._replace(read=item.read._replace(state=item.read.state.model_copy(update={'source_root': 'other'})))
    elif change == 'offset':
        item.read.events[1] = item.read.events[1].model_copy(update={'byte_offset': 0})
    else:
        item = item._replace(job=item.job._replace(state=item.read.state))
    with pytest.raises(ApiError):
        call(client, ctx.persist_files, once(item))
    assert not rows(runtime, 'parsed_event')
