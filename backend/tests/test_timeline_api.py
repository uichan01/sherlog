"""Stored synthetic evidence through real HTTP/SQLite; not the -72 engine."""
from contextlib import contextmanager
from datetime import datetime, timedelta
from itertools import islice
import json
import os
import time

import pytest

from analysis.ordering import timeline_key
from storage import encode_json
from storage.database import UnitOfWork
from test_executions_api import seed, run, event, valid
from test_profiles_api import running, error

URL = '/api/jobs/j1/timeline'


def get(client, **query):
    return client.get(URL, params={'execution_id': 'p1', **query})


@pytest.fixture
def timeline(running):
    client, runtime, day = running
    seed(runtime, day)
    def save(unit):
        run(unit, 'p1', start=None, end=None, pairing='range_cut')
        run(unit, 'child', parent='p1', execution_type='function', start=None, end=None, pairing='range_cut')
        run(unit, 'p2', ordinal=2, start=None, end=None, pairing='range_cut')
        unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime)
            VALUES ('j1','f2','Module1','20261006/submodule.log','submodule',100000,0)''')
        # Dense fractional ties, midnight, sparse days and a substantial untimed tail.
        stamps = ['2026-10-06T23:59:59.5', '2026-10-06T23:59:59.500000',
                  '2026-10-06T23:59:59.500', '2026-10-07T00:00:00',
                  '2026-10-07T00:00:00.000000', '2026-10-09T11:00:00.000001', None]
        for i in range(210):
            file_id = 'f2' if i % 3 == 0 else 'f'
            path = 'submodule.log' if file_id == 'f2' else 'sequence.log'
            event_id = f'Module1/20261006/{path}:{i + 1}'
            kind = 'error' if i in (25, 26, 140) else 'alarm_act' if i in (70, 150) else 'info'
            level = 'ERROR' if i in (13, 190) else 'INFO'
            owner = None if i in (8, 16) else 'p2' if i % 17 == 0 else 'child' if i % 2 else 'p1'
            unit.execute('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,submodule,
                level,level_source,event_type,parse_status,message) VALUES ('j1',?,?,?,?,?,'SM',?,'log',?,'ok','synthetic')''',
                (event_id, file_id, owner, i * 10, stamps[min(i // 30, 6)], level, kind))
        shared = 'Module1/20261006/sequence.log:9'
        unit.execute('UPDATE execution SET metrics_json=? WHERE job_id=? AND execution_id=?',
                     (encode_json({'metadata_refs': [shared, shared]}), 'j1', 'p1'))
    runtime.database.write(save)
    with runtime.database.reader() as unit:
        rows = unit.fetchall('''SELECT e.*,f.log_type FROM parsed_event e JOIN log_file f
            ON f.job_id=e.job_id AND f.file_id=e.file_id WHERE e.job_id='j1' AND
            (e.execution_id IN ('p1','child') OR e.event_id='Module1/20261006/sequence.log:9')''')
    expected = sorted(rows, key=lambda r: timeline_key(r['ts'], r['file_id'], r['byte_offset'], r['event_id']))
    return client, runtime, day, expected


def test_hierarchy_metadata_refs_preserve_same_timeline(timeline):
    client, runtime, _, _ = timeline
    before = get(client).json()
    runtime.database.write(lambda unit: unit.execute(
        "UPDATE execution SET metrics_json=? WHERE job_id='j1' AND execution_id='p1'",
        (encode_json({'metadata_refs': {'recipe': {'status': 'confirmed',
            'event_ids': ['Module1/20261006/sequence.log:9']},
            'lot': {'status': 'missing', 'event_ids': []}}}),)))
    response = get(client)
    assert response.status_code == 200, response.text
    after = response.json()
    # Cursors contain an issuance time; compare returned evidence, not tokens.
    assert after['items'] == before['items']
    assert bool(after['page']['next_cursor']) == bool(before['page']['next_cursor'])


def walk(client, query, limit):
    pages = []
    cursor = None
    while True:
        page = valid(get(client, **query, limit=limit, **({'cursor': cursor} if cursor else {})), 'Timeline')
        pages.append(page)
        cursor = page['page']['next_cursor']
        if not cursor:
            break
        assert len(pages) < 500
    reverse = []
    page = pages[-1]
    while True:
        reverse.insert(0, page)
        cursor = page['page']['previous_cursor']
        if not cursor:
            break
        page = valid(get(client, **query, limit=limit, cursor=cursor), 'Timeline')
        assert len(reverse) < 500
    assert [item['event']['event_id'] for p in reverse for item in p['items']] == [item['event']['event_id'] for p in pages for item in p['items']]
    return pages


def reference(rows, query):
    selected = rows
    if query.get('near_errors') == 'true':
        positions = [i for i, row in enumerate(rows) if row['level'] == 'ERROR' or row['event_type'] in ('error', 'alarm_act', 'alarm_clr', 'alarm_rcv')]
        selected = [row for i, row in enumerate(rows) if any(abs(i - center) <= 15 for center in positions)]
    for name in ('log_type', 'submodule', 'level', 'event_type'):
        if name in query:
            selected = [row for row in selected if row[name] == query[name]]
    if query.get('start'):
        selected = [row for row in selected if row['ts'] and datetime.fromisoformat(row['ts']) >= datetime.fromisoformat(query['start'])]
    if query.get('end'):
        selected = [row for row in selected if row['ts'] and datetime.fromisoformat(row['ts']) < datetime.fromisoformat(query['end'])]
    return selected


@pytest.mark.parametrize('query,limit', [({}, 17), ({}, 1), ({}, 128),
    ({'near_errors': 'true'}, 9), ({'near_errors': 'true', 'log_type': 'submodule', 'level': 'INFO'}, 7),
    ({'log_type': 'sequence', 'submodule': 'SM', 'event_type': 'info'}, 13),
    ({'start': '2026-10-06T23:59:59.500000', 'end': '2026-10-07T00:00:00.000000'}, 7),
    ({'start': '2026-10-08T00:00:00', 'end': '2026-10-09T00:00:00'}, 5),
    ({'near_errors': 'true', 'start': '2026-10-07T00:00:00', 'end': '2026-10-09T11:00:00.000002'}, 11)])
def test_all_pages_both_directions_match_unfiltered_neighborhood_reference(timeline, query, limit):
    client, _, day, rows = timeline
    (day / 'sequence.log').unlink()  # Stored evidence queries never reopen source files.
    expected = reference(rows, query)
    pages = walk(client, query, limit)
    assert [item['event']['event_id'] for page in pages for item in page['items']] == [row['event_id'] for row in expected]
    untimed = sum(row['ts'] is None for row in expected)
    assert all(page['untimed_count'] == untimed for page in pages)
    for page in pages:
        if not page['items']:
            assert page['previous_error_event_id'] is page['next_error_event_id'] is None
            continue
        ids = [row['event_id'] for row in expected]
        low, high = ids.index(page['items'][0]['event']['event_id']), ids.index(page['items'][-1]['event']['event_id'])
        errors = [i for i, row in enumerate(expected) if row['level'] == 'ERROR' or row['event_type'] == 'error']
        before = [i for i in errors if i < low]; after = [i for i in errors if i > high]
        assert page['previous_error_event_id'] == (ids[before[-1]] if before else None)
        assert page['next_error_event_id'] == (ids[after[0]] if after else None)


@pytest.mark.parametrize('position', [0, 38, 165, -1])
def test_anchor_includes_exact_event_in_timed_and_untimed_sections(timeline, position):
    client, _, _, rows = timeline
    anchor = rows[position]['event_id']
    page = valid(get(client, anchor_event_id=anchor, limit=7), 'Timeline')
    assert page['items'][0]['event']['event_id'] == anchor
    assert page['items'][0]['event']['ts'] == rows[position]['ts']
    if page['page']['previous_cursor']:
        before = valid(get(client, limit=7, cursor=page['page']['previous_cursor']), 'Timeline')
        assert all(item['event']['event_id'] != anchor for item in before['items'])


def test_invalid_anchor_scope_cursor_bindings_and_expiry(timeline):
    client, runtime, day, rows = timeline
    first = valid(get(client, limit=5), 'Timeline')
    cursor = first['page']['next_cursor']
    error(get(client, limit=5, cursor=cursor, anchor_event_id=rows[0]['event_id']), 400, 'INVALID_CURSOR')
    for changed in ({'limit': 6}, {'limit': 5, 'level': 'ERROR'}, {'limit': 5, 'near_errors': 'true'}):
        error(get(client, cursor=cursor, **changed), 400, 'INVALID_CURSOR')
    error(get(client, limit=5, cursor=cursor + 'x'), 400, 'INVALID_CURSOR')
    error(get(client, execution_id='child'), 422, 'VALIDATION_ERROR')
    error(get(client, execution_id='missing'), 404, 'RESOURCE_NOT_FOUND')
    hidden = runtime.database.write(lambda u: event(u, owner='p2'))
    error(get(client, anchor_event_id=hidden), 422, 'VALIDATION_ERROR')
    error(get(client, anchor_event_id=rows[0]['event_id'], submodule='other'), 422, 'VALIDATION_ERROR')
    error(get(client, anchor_event_id='missing:1'), 404, 'RESOURCE_NOT_FOUND')
    seed(runtime, day, job='j2')
    foreign = runtime.database.write(lambda u: event(u, job='j2'))
    assert foreign not in {r['event_id'] for r in rows}
    error(get(client, anchor_event_id=foreign), 404, 'RESOURCE_NOT_FOUND')
    runtime.timeline.ttl = -1
    error(get(client, limit=5, cursor=cursor), 409, 'CURSOR_STALE')


def test_cursor_changed_snapshot_and_session(timeline):
    client, runtime, _, _ = timeline
    cursor = valid(get(client, limit=5), 'Timeline')['page']['next_cursor']
    runtime.database.write(lambda u: u.execute("UPDATE execution SET metrics_json='{}' WHERE execution_id='p1'"))
    error(get(client, limit=5, cursor=cursor), 409, 'CURSOR_STALE')
    cursor = valid(get(client, limit=5), 'Timeline')['page']['next_cursor']
    runtime.timeline.close()
    error(get(client, limit=5, cursor=cursor), 400, 'INVALID_CURSOR')


@pytest.mark.parametrize('query', [{'limit': 0}, {'limit': 501}, {'limit': '1.0'}, {'limit': '+2'},
    {'near_errors': '1'}, {'level': 'WARNN'}, {'event_type': 'broken'}, {'unknown': 'x'},
    {'start': '2026-02-30T00:00:00'}, {'end': '2026-01-01T00:00:00Z'},
    {'start': '2026-10-07T00:00:00', 'end': '2026-10-07T00:00:00.000000'}])
def test_strict_inputs(timeline, query):
    error(get(timeline[0], **query), 422, 'VALIDATION_ERROR')


def test_body_duplicate_queries_and_csv_content_negotiation(timeline):
    client = timeline[0]
    error(client.get(URL, params=[('execution_id', 'p1'), ('level', 'INFO'), ('level', 'ERROR')]), 422, 'VALIDATION_ERROR')
    error(client.request('GET', URL, params={'execution_id': 'p1'}, content=b'{}'), 422, 'VALIDATION_ERROR')
    assert client.get(URL, params={'execution_id':'p1'}, headers={'accept':'text/csv'}).content.startswith(b'\xef\xbb\xbfjob_id,')
    error(client.get(URL, params={'execution_id':'p1'}, headers={'accept':'text/html'}),406,'NOT_ACCEPTABLE')
    valid(client.get(URL, params={'execution_id': 'p1'}, headers={'accept': 'application/json'}), 'Timeline')


def test_active_results_have_no_cursors_and_budget_or_response_limit_recovers(timeline):
    client, runtime, day, _ = timeline
    seed(runtime, day, job='active', status='analyzing')
    runtime.database.write(lambda u: run(u, job='active'))
    page = valid(client.get('/api/jobs/active/timeline', params={'execution_id': 'p1', 'limit': 1}), 'Timeline')
    assert page['page'] == {'provisional': True, 'next_cursor': None, 'previous_cursor': None}
    runtime.timeline.budget.query_seconds = 0
    error(get(client), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.timeline.budget.query_seconds = 2
    runtime.timeline.budget.max_response_bytes = 1
    error(get(client), 503, 'QUERY_BUDGET_EXCEEDED')
    runtime.timeline.budget.max_response_bytes = 1024 * 1024
    valid(get(client), 'Timeline')


def test_shared_refs_reject_other_process_and_boundary_evidence_can_be_unowned(timeline):
    client, runtime, _, _ = timeline
    foreign = runtime.database.write(lambda u: event(u, owner='p2'))
    runtime.database.write(lambda u: u.execute('UPDATE execution SET metrics_json=? WHERE execution_id=?',
        (encode_json({'metadata_refs': [foreign]}), 'p1')))
    error(get(client), 500, 'EXECUTION_METADATA_INVALID')
    shared = runtime.database.write(lambda u: event(u))
    runtime.database.write(lambda u: u.execute("UPDATE execution SET metrics_json='{}',start_event_id=? WHERE execution_id='p1'", (shared,)))
    page = valid(get(client, anchor_event_id=shared), 'Timeline')
    assert page['items'][0]['execution_id'] is None


def test_corrupt_nonnull_calendar_time_is_not_fabricated_or_reordered(timeline):
    client, runtime, _, _ = timeline
    broken = runtime.database.write(lambda u: event(u, owner='p1', ts='2026-02-30T00:00:00'))
    error(get(client), 500, 'EXECUTION_METADATA_INVALID')
    error(get(client, anchor_event_id=broken), 500, 'EXECUTION_METADATA_INVALID')


def test_page_hydrates_once_not_per_row_and_uses_ts_index(timeline, monkeypatch):
    client, _, _, _ = timeline
    calls = []
    original = UnitOfWork.fetchall
    def measured(self, sql, *args, **kwargs):
        calls.append(sql)
        return original(self, sql, *args, **kwargs)
    monkeypatch.setattr(UnitOfWork, 'fetchall', measured)
    valid(get(client, limit=20), 'Timeline')
    assert sum('SELECT e.*,f.source_root' in sql for sql in calls) == 1
    assert sum('WITH RECURSIVE' in sql for sql in calls) == 1  # -511: 공정 범위는 페이지마다 한 번만 찾는다
    assert any('INDEXED BY ix_parsed_event_2' in sql and 'e.ts>=:bucket' in sql for sql in calls)
    assert not any('OFFSET ' in sql or 'row_number(' in sql.lower() for sql in calls)


def test_dense_one_second_and_untimed_batches_exceed_internal_fetch_size(running):
    client, runtime, day = running
    seed(runtime, day)
    def save(unit):
        run(unit, start=None, end=None, pairing='range_cut')
        for i in range(400):
            event(unit, owner='p1', ts=None if i>=200 else '2026-10-06T18:00:00'+('.5' if i%2 else '.500000'))
    runtime.database.write(save)
    pages = walk(client, {}, 150)
    assert sum(len(page['items']) for page in pages) == 400
    assert all(page['untimed_count']==200 for page in pages)
    assert valid(get(client, near_errors='true'), 'Timeline')['items'] == []
    error(get(client, near_errors='true', anchor_event_id=pages[0]['items'][0]['event']['event_id']), 422, 'VALIDATION_ERROR')


def test_first_and_deep_pages_scale_with_candidate_windows(running):
    client, runtime, day = running
    seed(runtime, day)
    count = int(os.environ.get('SHERLOG_TIMELINE_SCALE', '2000'))
    start = datetime(2026, 10, 6)
    def save(unit):
        run(unit, start=None, end=None, pairing='range_cut')
        unit.executemany('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,event_type,parse_status,message)
            VALUES ('j1',?,'f','p1',?,?,'info','ok','synthetic')''',
            ((f'Module1/20261006/sequence.log:{i+1}', i*10, (start+timedelta(microseconds=i*250000)).isoformat()) for i in range(count)))
    runtime.database.write(save)
    elapsed = []
    for index in (0, count-300):
        started = time.perf_counter()
        query = {'anchor_event_id': f'Module1/20261006/sequence.log:{index+1}'} if index else {}
        page = valid(get(client, **query, limit=200), 'Timeline')
        elapsed.append(time.perf_counter()-started)
        assert len(page['items']) == 200
        assert page['items'][0]['event']['event_id'].endswith(':'+str(index+1))
        # Exercise a real opaque keyset at the deep boundary as well.
        following = valid(get(client, limit=200, cursor=page['page']['next_cursor']), 'Timeline')
        assert following['items'][0]['event']['event_id'].endswith(':'+str(index+201))
    print(json.dumps({'events': count, 'first_and_deep_seconds': elapsed}))


def test_short_process_navigation_skips_unrelated_job_tail(running, monkeypatch):
    client, runtime, day = running
    seed(runtime, day)

    def save(unit):
        run(unit, start=None, end=None, pairing='range_cut')
        run(unit, 'p2', ordinal=2, start=None, end=None, pairing='range_cut')
        shared = event(unit, kind='error', ts='2026-10-06T00:00:00.500000')
        owned = event(unit, owner='p1', ts='2026-10-06T00:00:01')
        unit.execute("UPDATE execution SET metrics_json=? WHERE job_id='j1' AND execution_id='p1'",
                     (encode_json({'metadata_refs': [shared]}),))
        unit.executemany('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,event_type,parse_status,message)
            VALUES ('j1',?,'f','p2',?,'2026-10-06T23:00:00','error','ok','synthetic')''',
            ((f'Module1/20261006/sequence.log:{i}', i * 10) for i in range(3, 20003)))
        return shared, owned

    shared, owned = runtime.database.write(save)
    ticks = 0
    original_budget = UnitOfWork.query_budget

    def tick():
        nonlocal ticks
        ticks += 1
        return 0

    @contextmanager
    def measured_budget(unit, seconds):
        with original_budget(unit, seconds):
            unit._connection.set_progress_handler(tick, 1000)
            yield

    monkeypatch.setattr(UnitOfWork, 'query_budget', measured_budget)
    page = valid(get(client), 'Timeline')
    assert [item['event']['event_id'] for item in page['items']] == [shared, owned]
    assert page['page']['next_cursor'] is page['next_error_event_id'] is None
    assert ticks < 100
    ticks = 0
    overview = valid(client.get(URL + '/overview', params={'execution_id': 'p1'}), 'TimelineOverview')
    assert sum(bin['events'] for bin in overview['bins']) == 2
    assert sum(bin['errors'] for bin in overview['bins']) == 1
    assert ticks < 100


def test_large_execution_scope_is_not_cut_off_at_reference_code_limit(running):
    client, runtime, day = running
    seed(runtime, day)
    def save(unit):
        run(unit, start=None, end=None, pairing='range_cut')
        unit.executemany('''INSERT INTO execution(job_id,execution_id,parent_execution_id,execution_type,ordinal,pairing_status)
            VALUES ('j1',?,'p1','function',?,'range_cut')''', ((f'child-{i}',i+1) for i in range(10005)))
        return event(unit, owner='child-10004')
    expected = runtime.database.write(save)
    result = valid(get(client), 'Timeline')
    assert [item['event']['event_id'] for item in result['items']] == [expected]
