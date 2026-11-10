"""Real stored evidence, CSV stream lifetime and minimap/JSON set equality."""
import asyncio
import csv
from datetime import datetime, timedelta
from io import StringIO
import json
import os
import time
import threading

import pytest
from starlette.requests import ClientDisconnect

from api.timeline_export import COLUMNS, CsvResponse
from api.timeline_repository import TimelineRepository
from storage import StorageError, encode_json
from test_executions_api import seed, run, event, valid
from test_profiles_api import running, error
from test_timeline_api import timeline, reference

URL='/api/jobs/j1/timeline'


def overview(client,**query):
    return client.get(URL+'/overview',params={'execution_id':'p1',**query})


def exported(client,**query):
    return client.get(URL,params={'execution_id':'p1',**query},headers={'accept':'text/csv'})


def filters(**values):
    return dict(log_type=None,submodule=None,level=None,event_type=None,start=None,end=None,near_errors=False,**values)


def read_csv(response):
    assert response.status_code==200,response.text
    assert response.headers['content-type']=='text/csv; charset=utf-8'
    assert response.headers['cache-control']=='no-store'
    assert response.headers['content-disposition']=='attachment; filename="sherlog-timeline.csv"'
    reader=csv.DictReader(StringIO(response.content.decode('utf-8-sig'),newline=''))
    assert tuple(reader.fieldnames)==COLUMNS
    return list(reader)


@pytest.mark.parametrize('query',[{}, {'near_errors':'true'}, {'log_type':'submodule','level':'INFO'},
    {'near_errors':'true','log_type':'sequence','event_type':'info'},
    {'start':'2026-10-06T23:59:59.500000','end':'2026-10-07T00:00:00.000000'},
    {'start':'2026-10-08T00:00:00','end':'2026-10-09T00:00:00'}])
def test_json_reference_overview_and_csv_have_same_filtered_evidence(timeline,query):
    client,runtime,_,rows=timeline
    expected=reference(rows,query)
    result=valid(overview(client,**query),'TimelineOverview')
    csv_rows=read_csv(exported(client,**query))
    assert [r['event_id'] for r in csv_rows]==[r['event_id'] for r in expected]
    assert [r['ts'] for r in csv_rows]==[r['ts'] or '' for r in expected]
    assert sum(b['events'] for b in result['bins'])+result['untimed_count']==len(expected)
    assert len(result['bins'])<=120 and result['provisional'] is False
    assert any(item['source_root']=='Module1' and item['state']=='partial' for item in result['coverage'])
    for b in result['bins']:
        subset=[r for r in expected if r['ts'] and datetime.fromisoformat(b['start'])<=datetime.fromisoformat(r['ts'])<datetime.fromisoformat(b['end'])]
        assert b['events']==len(subset)
        assert b['errors']==sum(r['level']=='ERROR' or r['event_type']=='error' for r in subset)
        assert b['alarms']==sum(r['event_type'] in ('alarm_act','alarm_clr','alarm_rcv') for r in subset)
    widths=[datetime.fromisoformat(b['end'])-datetime.fromisoformat(b['start']) for b in result['bins']]
    if widths:
        assert max(widths)-min(widths)<=timedelta(microseconds=1)
        assert all(a['end']==b['start'] for a,b in zip(result['bins'],result['bins'][1:]))
    assert not runtime.database._job_leases and not runtime.timeline.exports.plans


@pytest.mark.parametrize('stamps,bins,unknown',[([],0,0),([None],0,1),(['2026-10-06T18:00:00.5','2026-10-06T18:00:00.500000'],1,0),
    (['2026-10-06T18:00:00','2026-10-06T18:00:00.000119'],120,0),
    (['0001-01-01T00:00:00','0001-01-01T00:00:00.000120'],120,0),
    (['0001-01-01T00:00:00','9998-12-31T23:59:59.999999'],120,0)])
def test_zero_single_microsecond_and_full_width_bins_use_exact_boundaries(running,stamps,bins,unknown):
    client,runtime,day=running;seed(runtime,day)
    def save(u):
        run(u,start=None,end=None,pairing='range_cut')
        for stamp in stamps:event(u,owner='p1',ts=stamp)
    runtime.database.write(save)
    result=valid(overview(client),'TimelineOverview')
    assert len(result['bins'])==bins and result['untimed_count']==unknown
    assert sum(b['events'] for b in result['bins'])+unknown==len(stamps)


def test_empty_observed_and_unavailable_are_not_the_same(running):
    client,runtime,day=running;seed(runtime,day)
    runtime.database.write(lambda u:run(u,start=None,end=None,pairing='range_cut'))
    first=valid(overview(client),'TimelineOverview')
    assert first['bins']==[] and first['coverage'][0]['state']!='unavailable'
    seed(runtime,day,job='unknown')
    def update(u):
        run(u,job='unknown',start=None,end=None,pairing='range_cut')
        u.execute("UPDATE log_file SET read_offset=0,parse_stats_json='{}' WHERE job_id='unknown'")
    runtime.database.write(update)
    second=valid(client.get('/api/jobs/unknown/timeline/overview',params={'execution_id':'p1'}),'TimelineOverview')
    assert second['bins']==[]
    assert next(c for c in second['coverage'] if c['source_root']=='Module1')['state']=='unavailable'
    assert next(c for c in second['coverage'] if c['source_root']=='Module1')['stats'] is None


def test_cache_copies_terminal_results_only_and_rechecks_existence(timeline,monkeypatch):
    client,runtime,day,_=timeline
    calls=[];original=TimelineRepository.query
    def recorded(self,sql,**kw):
        calls.append(sql);return original(self,sql,**kw)
    monkeypatch.setattr(TimelineRepository,'query',recorded)
    first=valid(overview(client),'TimelineOverview');calls.clear()
    first['bins'][0]['events']=9999
    assert valid(overview(client),'TimelineOverview')['bins'][0]['events']!=9999
    assert not any(' AS first' in sql or 'GROUP BY bin' in sql for sql in calls)
    runtime.timeline.overviews.max_entries=1
    valid(overview(client,level='ERROR'),'TimelineOverview')
    assert len(runtime.timeline.overviews.cache)==1
    seed(runtime,day,job='active',status='analyzing')
    runtime.database.write(lambda u:run(u,job='active',start=None,end=None,pairing='range_cut'))
    active='/api/jobs/active/timeline/overview'
    assert valid(client.get(active,params={'execution_id':'p1'}),'TimelineOverview')['provisional'] is True
    runtime.database.write(lambda u:event(u,job='active',owner='p1'))
    assert sum(b['events'] for b in valid(client.get(active,params={'execution_id':'p1'}),'TimelineOverview')['bins'])==1
    error(client.get('/api/jobs/missing/timeline/overview',params={'execution_id':'p1'}),404,'RESOURCE_NOT_FOUND')
    runtime.timeline.overviews.budget.query_seconds=0
    error(overview(client,submodule='other'),503,'QUERY_BUDGET_EXCEEDED')


@pytest.mark.parametrize('query',[{'cursor':'x'},{'anchor_event_id':'x'},{'limit':10}])
def test_csv_and_overview_reject_pagination_parameters(timeline,query):
    client=timeline[0]
    error(exported(client,**query),422,'VALIDATION_ERROR')
    error(overview(client,**query),422,'VALIDATION_ERROR')


def test_csv_requires_terminal_and_content_negotiation_is_explicit(timeline):
    client,runtime,day,_=timeline
    seed(runtime,day,job='active',status='queued')
    error(client.get('/api/jobs/active/timeline',params={'execution_id':'p1'},headers={'accept':'text/csv'}),409,'JOB_NOT_TERMINAL')
    error(client.get(URL+'/overview',params={'execution_id':'p1'},headers={'accept':'text/csv'}),406,'NOT_ACCEPTABLE')
    assert client.get(URL,params={'execution_id':'p1'},headers={'accept':'text/csv;q=.5,application/json;q=.8'}).headers['content-type']=='application/json'
    error(client.get(URL+'/overview',params={'execution_id':'p1'},headers={'accept':'application/json;q=0,*/*;q=1'}),406,'NOT_ACCEPTABLE')
    assert not runtime.database._job_leases and not runtime.timeline.exports.plans


def test_csv_quoting_and_formula_escape_do_not_modify_stored_values(timeline):
    client,runtime,_,rows=timeline
    texts=['=SUM(1,2)','+formula','-12','@name',' \t=hidden','"quoted",한글\r\nnext','ordinary']
    targets=rows[:len(texts)]
    runtime.database.write(lambda u:u.executemany('UPDATE parsed_event SET message=? WHERE job_id=? AND event_id=?',
        ((text,'j1',row['event_id']) for text,row in zip(texts,targets))))
    values={r['event_id']:r['message'] for r in read_csv(exported(client))}
    for i,(text,row) in enumerate(zip(texts,targets)):
        assert values[row['event_id']]==("'"+text if i<5 else text)
    with runtime.database.reader() as u:
        assert [u.scalar('SELECT message FROM parsed_event WHERE job_id=? AND event_id=?',('j1',row['event_id'])) for row in targets]==texts


@pytest.mark.parametrize('limit,over',[(50,False),(50,True),pytest.param(100000,False,marks=pytest.mark.slow)])
def test_actual_csv_row_limit_is_checked_before_headers(running,limit,over,monkeypatch):
    client,runtime,day=running;seed(runtime,day)
    assert runtime.timeline.exports.max_rows==100000
    # Same boundary on a smaller limit. The real limit takes about a minute in CI, so it only runs
    # as a slow test that every row still streams within max_seconds.
    if limit<100000:
        runtime.timeline.exports.max_rows=limit;runtime.timeline.exports.batch_size=16
    count=limit+over
    def save(u):
        run(u,start=None,end=None,pairing='range_cut')
        u.executemany('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,event_type,parse_status,message)
            VALUES ('j1',?,'f','p1',?,'2026-10-06T18:00:00.5','info','ok','synthetic')''',
            ((f'Module1/20261006/sequence.log:{i+1}',i*10) for i in range(count)))
    runtime.database.write(save)
    if over:
        monkeypatch.setattr(TimelineRepository,'hydrate',lambda *_:pytest.fail('Rejected export must not hydrate any event message'))
        result=exported(client);error(result,413,'EXPORT_TOO_LARGE')
        assert 'content-disposition' not in result.headers
    else:
        rows=read_csv(exported(client))
        assert len(rows)==limit and rows[0]['line_no']=='1' and rows[-1]['line_no']==str(limit)
    assert not runtime.database._job_leases and not runtime.timeline.exports.plans


def test_writer_delete_guard_is_per_job_and_read_snapshots_close_between_batches(timeline):
    _,runtime,day,_=timeline
    seed(runtime,day,job='other')
    plan=runtime.timeline.exports.prepare('j1','p1',filters())
    assert not runtime.database._readers
    for table in ('analysis_job','log_file','parsed_event','execution'):
        with pytest.raises(StorageError) as raised:
            runtime.database.write(lambda u:u.execute(f'DELETE FROM {table} WHERE job_id=?',('j1',)))
        assert raised.value.code=='DB_JOB_IN_USE'
    with pytest.raises(StorageError) as raised:
        runtime.database.write(lambda u:u.execute("UPDATE parsed_event SET message='changed' WHERE job_id='j1'"))
    assert raised.value.code=='DB_JOB_IN_USE'
    with pytest.raises(StorageError) as raised:
        runtime.database.write(lambda u:event(u,owner='p1'))
    assert raised.value.code=='DB_JOB_IN_USE'
    runtime.database.write(lambda u:u.execute("UPDATE analysis_job SET error_json='{}' WHERE job_id='other'"))
    runtime.database.write(lambda u:u.execute("DELETE FROM log_file WHERE job_id='other'"))
    runtime.database.write(lambda u:u.execute("DELETE FROM analysis_job WHERE job_id='other'"))
    with runtime.database.reader() as u:assert u.scalar("SELECT count(*) FROM parsed_event WHERE job_id='j1'")>0
    plan.next_batch()
    assert not runtime.database._readers
    # An unrelated writer can commit and checkpoint while this export is paused.
    checkpoint=runtime.database.checkpoint()
    assert checkpoint[0]==0 and checkpoint[1]==checkpoint[2]
    plan.close()
    assert not runtime.database._job_leases
    runtime.database.write(lambda u:u.execute("DELETE FROM parsed_event WHERE job_id='j1'"))


@pytest.mark.parametrize('cut',['headers','body','failure'])
def test_disconnect_and_late_failure_release_lease_and_never_change_200_to_413(timeline,cut):
    _,runtime,_,_=timeline
    runtime.timeline.exports.batch_size=2
    plan=runtime.timeline.exports.prepare('j1','p1',filters())
    if cut=='failure':
        plan.next_batch=lambda:(_ for _ in ()).throw(RuntimeError('synthetic stream failure'))
    statuses=[];chunks=[]
    async def send(message):
        if message['type']=='http.response.start':
            statuses.append(message['status'])
            if cut=='headers':raise OSError('synthetic disconnect')
        else:
            assert not runtime.database._readers
            chunks.append(message.get('body',b''))
            if cut=='body' and len(chunks)>=2:raise OSError('synthetic disconnect')
    async def receive():return {'type':'http.disconnect'}
    with pytest.raises((ClientDisconnect,RuntimeError)):
        asyncio.run(CsvResponse(plan)({'type':'http','asgi':{'spec_version':'2.4'}},receive,send))
    assert statuses==[200] and plan.closed
    assert not runtime.database._job_leases and not runtime.timeline.exports.plans and not runtime.database._readers


def test_preflight_failure_busy_and_shutdown_release_all_owned_plans(timeline):
    client,runtime,_,_=timeline
    service=runtime.timeline.exports
    service.budget.query_seconds=0
    error(exported(client),503,'QUERY_BUDGET_EXCEEDED')
    assert not runtime.database._job_leases and not service.plans
    service.budget.query_seconds=2
    service.max_exports=1
    plan=service.prepare('j1','p1',filters())
    error(exported(client),503,'BUSY')
    service.close()
    assert plan.closed and not service.plans and not runtime.database._job_leases


def test_slow_receiver_timeout_releases_lease_even_during_blocked_send(timeline):
    _,runtime,_,_=timeline
    service=runtime.timeline.exports
    plan=service.prepare('j1','p1',filters())
    service.max_seconds=.05
    plan.started=__import__('time').monotonic()
    async def send(message):
        if message['type']=='http.response.body':await asyncio.sleep(10)
    async def receive():return {'type':'http.disconnect'}
    with pytest.raises(TimeoutError):
        asyncio.run(CsvResponse(plan)({'type':'http','asgi':{'spec_version':'2.4'}},receive,send))
    assert plan.closed and not runtime.database._job_leases and not service.plans


def test_asgi23_disconnect_cancels_sender_and_releases_lease(timeline):
    _,runtime,_,_=timeline
    runtime.timeline.exports.batch_size=2
    plan=runtime.timeline.exports.prepare('j1','p1',filters())
    async def call():
        disconnected=asyncio.Event()
        chunks=0
        async def send(message):
            nonlocal chunks
            if message['type']=='http.response.body':
                chunks+=1
                if chunks==2:
                    disconnected.set()
                    await asyncio.sleep(10)
        async def receive():
            await disconnected.wait()
            return {'type':'http.disconnect'}
        await CsvResponse(plan)({'type':'http','asgi':{'spec_version':'2.3'}},receive,send)
        assert chunks==2
    asyncio.run(call())
    assert plan.closed and not runtime.database._job_leases and not runtime.timeline.exports.plans


def test_unconsumed_plan_expires_and_same_job_leases_are_reference_counted(timeline):
    _,runtime,_,_=timeline
    service=runtime.timeline.exports
    first=service.prepare('j1','p1',filters())
    second=service.prepare('j1','p1',filters())
    first.close()
    with pytest.raises(StorageError) as raised:
        runtime.database.write(lambda u:u.execute("DELETE FROM parsed_event WHERE job_id='j1'"))
    assert raised.value.code=='DB_JOB_IN_USE'
    second.close()
    service.max_seconds=.2
    abandoned=service.prepare('j1','p1',filters())
    deadline=__import__('time').monotonic()+2
    while not abandoned.closed and __import__('time').monotonic()<deadline:
        __import__('time').sleep(.01)
    assert abandoned.closed and not service.plans and not runtime.database._job_leases


def test_overview_large_aggregate_and_cached_repeat(running):
    client,runtime,day=running;seed(runtime,day)
    count=int(os.environ.get('SHERLOG_OVERVIEW_SCALE','2000'))
    origin=datetime(2026,10,6)
    def save(u):
        run(u,start=None,end=None,pairing='range_cut')
        u.executemany('''INSERT INTO parsed_event(job_id,event_id,file_id,execution_id,byte_offset,ts,event_type,parse_status,message)
            VALUES ('j1',?,'f','p1',?,?,'info','ok','synthetic')''',
            ((f'Module1/20261006/sequence.log:{i+1}',i*10,(origin+timedelta(microseconds=i*1000)).isoformat()) for i in range(count)))
    runtime.database.write(save)
    started=time.perf_counter();first=valid(overview(client),'TimelineOverview');elapsed=time.perf_counter()-started
    assert sum(b['events'] for b in first['bins'])==count
    started=time.perf_counter();second=valid(overview(client),'TimelineOverview');cached=time.perf_counter()-started
    assert first==second
    print(json.dumps({'events':count,'overview_seconds':elapsed,'cached_seconds':cached}))


def test_writer_queue_timeout_cannot_leave_a_late_lease(timeline):
    _,runtime,_,_=timeline
    started=threading.Event();release=threading.Event()
    def occupied():
        started.set()
        release.wait(3)
    busy=runtime.database._submit(occupied)
    assert started.wait(1)
    try:
        with pytest.raises(StorageError) as raised:
            with runtime.database.job_lease('j1',timeout=.02):
                pytest.fail('A queued lease must not enter after its timeout')
        assert raised.value.code=='DB_BUSY'
    finally:
        release.set()
        busy.result(timeout=2)
    runtime.database.write(lambda u:None)
    assert not runtime.database._job_leases
