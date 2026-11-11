"""Job lifecycle tests with synthetic files and explicitly injected test executors."""
import asyncio
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from api import create_app,LocalConfig
from api.errors import ApiError
from api.job_repository import JobCancelled
from api.job_service import JobContext
from parsing.profile import ParsingProfile
from test_profiles_api import running,profile,error,MODULE


@pytest.fixture
def prepared(running):
    client,runtime,day=running
    value=ParsingProfile.model_validate(profile()).model_copy(update={'status':'approved'})
    runtime.database.write(lambda unit:runtime.profiles.repository.insert(unit,value))
    return client,runtime,day


def body(**values):
    return {'module_id':MODULE,'target_date':'20261006','profile_version':'synthetic-v1','mode':'full',**values}


def create(client,**values):return client.post('/api/jobs',json=body(**values))
def get(client,key):return client.get('/api/jobs/'+key)
def cancel(client,key):return client.post('/api/jobs/'+key+'/cancel')
def call(client,fn,*args,**kwargs):return client.portal.call(partial(fn,*args,**kwargs))
def context(runtime,key):return JobContext(runtime.jobs,key,asyncio.Event())


def file(number=1,**values):
    return {'file_id':f'f{number}','source_root':'Module1','source_file':f'20261006/sequence{number}.log',
            'log_type':'sequence','size_bytes':100,'mtime':0.0,'read_offset':0,'line_count':0,
            'state':'pending','stats':None,'error':None,**values}


def rows(runtime,table='analysis_job'):
    with runtime.database.reader() as unit:return unit.fetchall('SELECT * FROM '+table)


def test_default_admission_has_unknown_observation_and_waits_for_actual_executor(prepared):
    client,runtime,_=prepared;r=create(client)
    assert r.status_code==202,r.text
    value=r.json();key=value['job_id']
    assert len(key)==16 and int(key,16)>=0  # -512: 줄마다 반복되는 ID라 짧게 둔다
    assert value['status']=='queued' and value['stage']=='awaiting_executor' and value['started_at'] is None
    assert value['finished_at'] is None and value['files_total'] is None and value['files_done'] is None and value['lines_read'] is None
    assert client.get(r.headers['location']).json()==value and r.headers['cache-control']=='no-store'
    config=json.loads(rows(runtime)[0]['config_json'])
    assert config['observation_start'] is None and config['observation_end'] is None
    assert config['pm_aliases']=={'PM6':'Module1'} and (value['module_id'],value['equipment_id'],value['pm'])==(MODULE,'EQ1','Module1')
    assert config['equipment_id']=='EQ1' and config['pm']=='Module1' and set(config['roots'])=={'Module1'}
    assert not {'module_id','target_date','profile_version','status','progress'} & config.keys()
    assert not rows(runtime,'parsed_event') and not runtime.jobs.tasks
    stopped=cancel(client,key);assert stopped.status_code==202 and stopped.json()['status']=='cancelled'
    assert cancel(client,key).status_code==200
    newer=create(client);assert newer.status_code==202 and newer.json()['job_id']!=key


def test_atomic_duplicate_scope_and_other_modules_queue(prepared):
    client,runtime,_=prepared;barrier=threading.Barrier(2)
    def submit(_):barrier.wait(timeout=5);return create(client)
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(submit,(1,2)))
    assert sorted(r.status_code for r in results)==[202,409]
    winner=next(r for r in results if r.status_code==202).json()['job_id']
    loser=next(r for r in results if r.status_code==409)
    assert loser.json()['error']['code']=='JOB_IN_PROGRESS' and loser.json()['error']['details'][0]['reason']==winner
    settings,tag=runtime.settings.get();settings.modules.append(settings.modules[0].model_copy(update={'module_id':None,'pm':'Module2','aliases':[]}))
    saved,_=runtime.settings.replace(settings,tag)
    other=create(client,module_id=saved.modules[1].module_id)
    assert other.status_code==202 and other.json()['status']=='queued' and len(rows(runtime))==2


def until(predicate):
    for _ in range(500):
        if predicate():return
        time.sleep(.01)
    raise AssertionError('timed out')


def test_queue_capacity_and_duplicate_scope(prepared):
    client,runtime,_=prepared
    keys=[create(client,target_date=f'202610{day:02d}').json()['job_id'] for day in range(1,11)]
    assert len(set(keys))==10 and all(r['status']=='queued' for r in rows(runtime))
    error(create(client,target_date='20261011'),503,'BUSY')
    duplicate=create(client,target_date='20261001');error(duplicate,409,'JOB_IN_PROGRESS')
    assert duplicate.json()['error']['details'][0]['reason']==keys[0] and len(rows(runtime))==10
    cancel(client,keys[0])
    assert create(client,target_date='20261002',mode='process_index').status_code==202  # same date, other mode
    error(create(client,target_date='20261011'),503,'BUSY')


def test_queue_fills_three_slots_and_refills_in_admission_order(prepared):
    client,runtime,_=prepared;started=[];gates=defaultdict(threading.Event)
    async def executor(ctx):
        started.append(ctx.job_id)
        while not gates[ctx.job_id].is_set():await asyncio.sleep(.01)
        await ctx.put_file(file(state='parsed',read_offset=100,line_count=1))
        await ctx.catalog_complete();await ctx.advance('analyzing','pairing',100);await ctx.complete(required_ok=True)
    runtime.jobs.executor=executor
    keys=[create(client,target_date=f'202610{day:02d}').json()['job_id'] for day in range(1,7)]
    until(lambda:started==keys[:3])
    waiting=[get(client,key).json() for key in keys[3:]]
    assert all((job['status'],job['stage'])==('queued','waiting_turn') for job in waiting)
    assert all(get(client,key).json()['status']=='parsing' for key in keys[:3])
    assert cancel(client,keys[3]).status_code==202 and get(client,keys[3]).json()['status']=='cancelled'
    gates[keys[1]].set();until(lambda:started==keys[:3]+[keys[4]])
    assert get(client,keys[1]).json()['status']=='completed' and len(runtime.jobs.tasks)==3
    assert get(client,keys[5]).json()['status']=='queued'
    gates[keys[0]].set();until(lambda:started==keys[:3]+keys[4:])
    for key in keys:gates[key].set()
    until(lambda:all(get(client,key).json()['status']=='completed' for key in keys if key!=keys[3]))
    until(lambda:not runtime.jobs.tasks)
    assert started==keys[:3]+keys[4:] and get(client,keys[3]).json()['status']=='cancelled'
    assert not runtime.jobs.signals


def test_dispatch_reserves_queued_rows_before_start_commits(prepared):
    client,runtime,_=prepared;started=[]
    keys=[create(client,target_date=f'202610{day:02d}').json()['job_id'] for day in range(1,6)]
    async def executor(ctx):
        started.append(ctx.job_id)
        await ctx.cancellation.wait();await ctx.checkpoint()
    async def dispatch():
        runtime.jobs.executor=executor
        for _ in range(3):runtime.jobs._pump()
        assert list(runtime.jobs.tasks)==keys[:3]
        # No await has allowed the tasks to change their queued database rows.
        assert all(row['status']=='queued' for row in rows(runtime))
    call(client,dispatch)
    until(lambda:started==keys[:3])
    assert len(set(started))==3


@pytest.mark.parametrize('outcome',['cancel','exception','incomplete'])
def test_parallel_terminal_job_does_not_interrupt_peers_and_releases_its_slot(prepared,outcome):
    client,runtime,_=prepared;started=[];release=threading.Event();finish=threading.Event()
    async def executor(ctx):
        started.append(ctx.job_id)
        await ctx.put_file(file(state='parsed',read_offset=100,line_count=3))
        if ctx.job_id==started[0]:
            if outcome=='cancel':
                await ctx.cancellation.wait();await ctx.checkpoint()
            else:
                while not release.is_set():await asyncio.sleep(.01)
                if outcome=='exception':raise RuntimeError('PRIVATE_MARKER')
            return
        await ctx.advance('parsing','independent',25)
        while not finish.is_set():await asyncio.sleep(.01)
        await ctx.catalog_complete();await ctx.advance('analyzing','pairing',100);await ctx.complete(required_ok=True)
    runtime.jobs.executor=executor
    keys=[create(client,target_date=f'202610{day:02d}').json()['job_id'] for day in range(1,5)]
    until(lambda:started==keys[:3])
    until(lambda:all(get(client,key).json()['progress']==25 for key in keys[1:3]))
    if outcome=='cancel':assert cancel(client,keys[0]).status_code==202
    else:release.set()
    until(lambda:started==keys)
    assert get(client,keys[0]).json()['status']==('cancelled' if outcome=='cancel' else 'failed')
    assert all(get(client,key).json()['status']=='parsing' for key in keys[1:])
    assert len(runtime.jobs.tasks)==3
    finish.set()
    until(lambda:all(get(client,key).json()['status']=='completed' for key in keys[1:]))
    until(lambda:not runtime.jobs.tasks)
    assert len(rows(runtime,'log_file'))==4 and not runtime.jobs.signals


def test_shutdown_drains_all_parallel_executors_and_cancels_waiting_jobs(prepared):
    client,runtime,_=prepared;started=[];cleaned=[]
    async def executor(ctx):
        await ctx.put_file(file(state='parsed',read_offset=100,line_count=3))
        started.append(ctx.job_id)
        try:await asyncio.Event().wait()
        finally:
            await asyncio.sleep(.01);cleaned.append(ctx.job_id)
    runtime.jobs.executor=executor
    keys=[create(client,target_date=f'202610{day:02d}').json()['job_id'] for day in range(1,6)]
    until(lambda:len(started)==3)
    call(client,runtime.jobs.close)
    assert set(started)==set(cleaned)==set(keys[:3])
    assert all(get(client,key).json()['status']=='cancelled' for key in keys)
    assert len(rows(runtime,'log_file'))==3
    assert all(row['line_count']==3 for row in rows(runtime,'log_file'))
    assert not runtime.jobs.tasks and not runtime.jobs.signals


@pytest.mark.parametrize('change',['date','mode','index-baseline','index-alarm','duplicate-baseline','unknown-module','unknown-profile','draft','baseline','extra'])
def test_bad_or_incompatible_admission_never_creates_a_job(prepared,change):
    client,runtime,_=prepared;value=body()
    choice={'recipe':'R','process_type':'PROC','baseline_id':'missing'}
    if change=='date':value['target_date']='20260229'
    elif change=='mode':value['mode']='PRIVATE_MARKER'
    elif change=='index-baseline':value.update(mode='process_index',baselines=[choice])
    elif change=='index-alarm':value.update(mode='process_index',allow_alarm_unavailable=True)
    elif change=='duplicate-baseline':value['baselines']=[choice,choice]
    elif change=='unknown-module':value['module_id']='missing'
    elif change=='unknown-profile':value['profile_version']='missing'
    elif change=='draft':
        client.post('/api/profiles',json={'profile':profile('draft')});value['profile_version']='draft-v1'
    elif change=='baseline':value['baselines']=[choice]
    elif change=='extra':value['api_key']='PRIVATE_MARKER'
    r=client.post('/api/jobs',json=value)
    assert r.status_code==(404 if change.startswith('unknown-') else 409 if change in ('draft','baseline') else 422),r.text
    assert not rows(runtime) and 'PRIVATE_MARKER' not in r.text


def test_settings_snapshot_is_frozen_and_access_failure_is_not_a_zero_file_success(prepared):
    client,runtime,day=prepared;r=create(client);key=r.json()['job_id'];before=rows(runtime)[0]['config_json']
    settings,tag=runtime.settings.get();settings.defaults.missing_end_minutes=99;runtime.settings.replace(settings,tag)
    assert rows(runtime)[0]['config_json']==before
    cancel(client,key)
    settings,tag=runtime.settings.get();settings.modules[0].root.path_template=str(day.parent/'missing'/'{날짜}');runtime.settings.replace(settings,tag)
    error(create(client),404,'ROOT_NOT_FOUND');assert len(rows(runtime))==1


def test_baseline_scope_and_explicit_none_are_checked_in_admission_transaction(prepared):
    client,runtime,_=prepared
    runtime.database.write(lambda unit:unit.execute('INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json) VALUES (?,?,?,?,?,?,?)',
        ('b1','synthetic-v1',MODULE,'R','PROC',1,'{}')))
    choice={'recipe':'R','process_type':'POST','baseline_id':'b1'}
    error(create(client,baselines=[choice]),409,'BASELINE_SCOPE_MISMATCH')
    choice['process_type']='PROC';r=create(client,baselines=[choice]);assert r.status_code==202
    cancel(client,r.json()['job_id'])
    choice['baseline_id']=None;assert create(client,baselines=[choice]).status_code==202


def test_progress_100_is_not_completion_and_terminal_rows_cannot_be_rewritten(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key)
    call(client,ctx.put_file,file())
    call(client,ctx.advance,'parsing','read',100)
    assert get(client,key).json()['status']=='parsing' and get(client,key).json()['files_total'] is None
    with pytest.raises(ApiError):call(client,ctx.complete,required_ok=True)
    call(client,ctx.put_file,file(state='parsed',read_offset=100,line_count=8))
    call(client,ctx.catalog_complete,start='2026-10-06T18:00:00.5',end='2026-10-06T18:00:01')
    call(client,ctx.advance,'analyzing','pairing',100)
    with pytest.raises(ApiError):call(client,ctx.complete,required_ok=False)
    call(client,ctx.complete,required_ok=True)
    value=get(client,key).json();assert value['status']=='completed' and value['files_total']==1 and value['lines_read']==8
    saved=rows(runtime)[0]
    assert cancel(client,key).status_code==200 and rows(runtime)[0]==saved
    with pytest.raises(ApiError):call(client,ctx.advance,'analyzing','changed',100)
    assert rows(runtime)[0]==saved


def test_cancel_checkpoints_preserve_committed_evidence_and_reject_later_batches(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key)
    call(client,ctx.put_file,file(state='parsed',read_offset=100,line_count=2))
    call(client,ctx.put_file,file(2))
    def evidence(unit,job):
        unit.execute('INSERT INTO parsed_event(job_id,event_id,file_id,byte_offset,message,parse_status,unparsed_reason) VALUES (?,?,?,?,?,?,?)',
            (job,'Module1/20261006/sequence1.log:1','f1',0,'synthetic','unparsed','no_rule'))
    call(client,ctx.write_batch,evidence)
    assert cancel(client,key).status_code==202 and get(client,key).json()['status']=='parsing'
    called=[]
    with pytest.raises(JobCancelled):call(client,ctx.write_batch,lambda unit,job:called.append(job))
    assert not called and len(rows(runtime,'parsed_event'))==1
    value=get(client,key).json();assert value['status']=='cancelled' and value['lines_read']==2
    files=client.get('/api/jobs/'+key+'/files').json()['items']
    assert [f['state'] for f in files]==['parsed','cancelled']


def test_batch_failure_rolls_back_all_writes(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key);call(client,ctx.put_file,file())
    def failing(unit,job):
        unit.execute('UPDATE log_file SET line_count=7 WHERE job_id=?',(job,))
        raise RuntimeError('synthetic failure')
    with pytest.raises(RuntimeError):call(client,ctx.write_batch,failing)
    assert rows(runtime,'log_file')[0]['line_count']==0


def test_file_pages_bind_scope_and_expire_when_metadata_changes(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key)
    for n in range(1,4):call(client,ctx.put_file,file(n))
    first=client.get('/api/jobs/'+key+'/files',params={'limit':1}).json();cursor=first['page']['next_cursor']
    assert client.get('/api/jobs/'+key+'/files',params={'limit':1,'cursor':cursor}).json()['items'][0]['file_id']=='f2'
    error(client.get('/api/jobs/'+key+'/files',params={'limit':2,'cursor':cursor}),400,'INVALID_CURSOR')
    call(client,ctx.put_file,file(2,state='parsed',read_offset=100,line_count=4))
    error(client.get('/api/jobs/'+key+'/files',params={'limit':1,'cursor':cursor}),409,'CURSOR_STALE')


def test_polling_and_file_listing_never_read_event_tables_files_or_ai(prepared,monkeypatch):
    client,runtime,_=prepared;key=create(client).json()['job_id'];original=runtime.database._connect
    def guarded(*args,**kwargs):
        connection=original(*args,**kwargs)
        connection.set_authorizer(lambda action,table,*_:sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and table in ('parsed_event','execution','incident','ai_analysis') else sqlite3.SQLITE_OK)
        return connection
    monkeypatch.setattr(runtime.database,'_connect',guarded)
    async def forbidden(*_,**__):raise AssertionError('Filesystem called while polling')
    monkeypatch.setattr(runtime.catalog.runner,'run',forbidden)
    for _ in range(3):assert get(client,key).status_code==200
    assert client.get('/api/jobs/'+key+'/files').status_code==200


@pytest.mark.parametrize('kind',['success','exception','incomplete','cancel'])
def test_injected_executor_must_explicitly_complete_and_honors_cancellation(prepared,kind):
    client,runtime,_=prepared;entered=threading.Event();release=threading.Event()
    async def executor(ctx):
        entered.set()
        if kind=='exception':raise RuntimeError('PRIVATE_MARKER')
        if kind=='incomplete':return
        if kind=='cancel':
            await ctx.cancellation.wait();await ctx.checkpoint();return
        await ctx.put_file(file(state='parsed',read_offset=100,line_count=1))
        await ctx.catalog_complete();await ctx.advance('analyzing','pairing',100);await ctx.complete(required_ok=True)
    runtime.jobs.executor=executor;r=create(client);key=r.json()['job_id'];assert entered.wait(5)
    if kind=='cancel':assert cancel(client,key).status_code in (200,202)
    async def finished():await asyncio.gather(*tuple(runtime.jobs.tasks.values()))
    call(client,finished)
    expected={'success':'completed','exception':'failed','incomplete':'failed','cancel':'cancelled'}[kind]
    assert get(client,key).json()['status']==expected
    assert 'PRIVATE_MARKER' not in rows(runtime)[0]['error_json'] if rows(runtime)[0]['error_json'] else True


def test_shutdown_cancels_owned_executor_then_preserves_committed_partial_state(prepared):
    client,runtime,_=prepared;ready=threading.Event();cleaned=threading.Event()
    async def executor(ctx):
        await ctx.put_file(file(state='parsed',read_offset=100,line_count=3));ready.set()
        try:await asyncio.Event().wait()
        finally:
            await asyncio.sleep(.01);cleaned.set()
    runtime.jobs.executor=executor;key=create(client).json()['job_id'];assert ready.wait(5)
    call(client,runtime.jobs.close)
    assert cleaned.is_set() and get(client,key).json()['status']=='cancelled'
    assert rows(runtime,'log_file')[0]['line_count']==3


def test_cancel_and_completion_race_has_one_terminal_winner(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key);call(client,ctx.put_file,file(state='parsed'))
    call(client,ctx.catalog_complete);call(client,ctx.advance,'analyzing','detection',100)
    async def race():
        await asyncio.gather(runtime.jobs.cancel(key),ctx.complete(required_ok=True),return_exceptions=True)
    call(client,race)
    before=rows(runtime)[0];assert before['status'] in ('completed','cancelled')
    assert cancel(client,key).status_code==200 and rows(runtime)[0]==before


def test_actual_process_crash_recovers_jobs_ai_and_preserves_committed_evidence(tmp_path):
    folder=tmp_path/'results'
    script="""
import sys,os
sys.path.insert(0,'tests')
from test_storage_runtime import seed,NOW
from storage import Database,DatabaseSettings,encode_json
from pathlib import Path
with Database(DatabaseSettings(Path(sys.argv[1]))) as db:
 db.write(seed)
 def prepare(unit):
  unit.execute("UPDATE analysis_job SET status='parsing',started_at=?,config_json=? WHERE job_id='j1'",(NOW,encode_json({'mode':'full','equipment_id':'EQ1','pm':'Module1','roots':{},'_lifecycle':{'catalog_complete':False}})))
  unit.execute("UPDATE log_file SET line_count=2,read_offset=100,parse_stats_json=? WHERE job_id='j1'",(encode_json({'state':'parsed','stats':None,'error':None}),))
  unit.execute("INSERT INTO log_file(job_id,file_id,source_root,source_file,size_bytes,mtime) VALUES ('j1','pending','Module1','pending.log',100,0)")
  unit.execute("INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,requested_at) VALUES ('j1','a1','i1','selection','running','{}',?)",(NOW,))
 db.write(prepare)
 def crash(unit):
  unit.execute("UPDATE log_file SET line_count=999 WHERE job_id='j1' AND file_id='f1'")
  os._exit(23)
 db.write(crash)
"""
    process=subprocess.run([sys.executable,'-X','utf8','-c',script,str(folder)],cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=20)
    assert process.returncode==23,process.stderr
    config=LocalConfig(session_token='x'*32,result_directory=folder)
    with TestClient(create_app(config),base_url='http://127.0.0.1',headers={'X-Sherlog-Session':'x'*32}) as client:
        runtime=client.app.state.runtime
        assert get(client,'j1').json()['status']=='failed'
        assert 'PROCESS_INTERRUPTED' in rows(runtime)[0]['error_json']
        assert len(rows(runtime,'parsed_event'))==2
        files={f['file_id']:f for f in rows(runtime,'log_file')}
        assert files['f1']['line_count']==2 and files['f1']['read_offset']==100
        assert json.loads(files['pending']['parse_stats_json'])['state']=='failed'
        ai=rows(runtime,'ai_analysis')[0];assert ai['status']=='failed' and ai['finished_at'] and ai['error_message']=='PROCESS_INTERRUPTED'
        before=rows(runtime)
    with TestClient(create_app(config),base_url='http://127.0.0.1',headers={'X-Sherlog-Session':'x'*32}) as client:
        assert rows(client.app.state.runtime)==before


def test_request_boundaries(prepared):
    client,_,_=prepared;key=create(client).json()['job_id']
    error(client.post('/api/jobs?unexpected=PRIVATE_MARKER',json=body()),422,'VALIDATION_ERROR')
    error(client.post('/api/jobs/'+key+'/cancel',json={}),422,'VALIDATION_ERROR')
    error(client.get('/api/jobs/'+key+'/files?limit=501'),422,'VALIDATION_ERROR')
    error(get(client,'missing'),404,'RESOURCE_NOT_FOUND')
    error(client.get('/api/jobs/'+key,headers={'X-Sherlog-Session':'bad'}),401,'SESSION_REQUIRED')


def test_partial_files_and_issues_survive_failure(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key)
    call(client,ctx.put_file,file(state='parsed',read_offset=100,line_count=3))
    call(client,ctx.put_file,file(2))
    call(client,ctx.issue,'ALARM_UNAVAILABLE','알람 미관측',source_root='alarm')
    call(client,runtime.jobs.repository.fail,key)
    value=get(client,key).json();assert value['status']=='failed' and value['has_issues'] and value['lines_read']==3
    files=client.get('/api/jobs/'+key+'/files').json()['items']
    assert [f['state'] for f in files]==['parsed','failed']
    assert 'ALARM_UNAVAILABLE' in rows(runtime)[0]['error_json']


def test_incomplete_or_regressive_reports_are_rejected(prepared):
    client,runtime,_=prepared;key=create(client).json()['job_id'];ctx=context(runtime,key)
    call(client,runtime.jobs.repository.start,key);call(client,ctx.advance,'parsing','read',50)
    for status,progress in [('parsing',49),('queued',50),('analyzing',101)]:
        with pytest.raises(ApiError):call(client,ctx.advance,status,'read',progress)
    call(client,ctx.catalog_complete);call(client,ctx.advance,'analyzing','pairing',100)
    with pytest.raises(ApiError):call(client,ctx.complete,required_ok=True)
    assert get(client,key).json()['status']=='analyzing'
