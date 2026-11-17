"""Actual snapshot catalog -> DATA processes -> SQLite, before the -180 adapter."""
import asyncio
from collections import Counter
import json
import multiprocessing
import threading
import time

import pytest

from api.errors import ApiError
from api.event_ingest import BatchLimits
from api.job_repository import JobCancelled
from api.settings_models import RootConfig
from parsing import runner
from parsing.profile import ParsingProfile
from test_jobs_api import create, call, context, rows
from test_profiles_api import running, profile


@pytest.fixture
def stage_ready(running, tmp_path):
    client, runtime, _ = running
    site = tmp_path / 'stage-site'
    (site/'20261006'/'PM1').mkdir(parents=True)
    settings, tag = runtime.settings.get()
    settings.modules[0].root.path_template = str(site/'{날짜}'/'PM1')
    runtime.settings.replace(settings, tag)
    value = profile()
    value['status'] = 'approved'
    for kind in value['log_types']:
        name = kind['log_type']
        pattern = r'^sequence_(?P<hour>\d{2})[.]log$' if name == 'sequence' else (
            r'^sub_(?P<hour>\d{2})[.]log$' if name == 'submodule' else r'^\d{8}[.]log$')
        kind.update(file_patterns=[pattern], process_file_patterns=[pattern] if name == 'sequence' else [],
                    header={'regex':r'^\[(?P<ts>[^\]]+)\]\[(?P<module>[^\]]+)\] ',
                            'ts_format':'%Y-%m-%d %H:%M:%S.%f'})
        if name == 'sequence':
            kind['process_type_map'] = {'PROC':'PROC'}
            kind['rules'] += [
                dict(id='run',regex=r'^(?P<submodule>PROC) RUN$',template='PROC RUN',event_type='process_run'),
                dict(id='end',regex=r'^(?P<submodule>PROC) END (?P<status>SUCCESS)$',template='PROC END <*>',event_type='process_end')]
    parsed = ParsingProfile.model_validate(value)
    runtime.database.write(lambda u:runtime.profiles.repository.insert(u, parsed))
    return client, runtime, site, parsed


def write(site, date, name, messages, *, pm='PM6', tail=False):
    target = site/date/'PM1'/name
    target.parent.mkdir(parents=True, exist_ok=True)
    local = date[:4]+'-'+date[4:6]+'-'+date[6:]
    text = ''.join(f'[{local} {clock}][{pm}] {message}\n' for clock,message in messages)
    target.write_text(text.rstrip('\n') if tail else text, encoding='utf-8', newline='')
    return target


def process_inputs(site, *, slow_next=False):
    write(site,'20261006','sequence_23.log',[('23:59:00.120000','PROC RUN'),('23:59:01.3','OK first')])
    return write(site,'20261007','sequence_00.log',[
        ('00:00:00.120000','a'*40+'b' if slow_next else 'PROC END SUCCESS'),('00:00:01.3','OK next')])


def started(stage_ready, **options):
    client,runtime,site,_ = stage_ready
    key=create(client,**options).json()['job_id']
    call(client,runtime.jobs.repository.start,key)
    return client,runtime,site,key,context(runtime,key)


def count_parses(monkeypatch):
    counts=Counter();original=runner.parse_files
    def tracking(jobs,*args,**kwargs):
        jobs=list(jobs)
        counts.update((j.log_file.source_root,j.log_file.source_file) for j in jobs)
        yield from original(jobs,*args,**kwargs)
    monkeypatch.setattr(runner,'parse_files',tracking)
    return counts


START='2026-10-06T23:58:00'
END='2026-10-07T00:05:00'


def test_committed_file_progress_advances_within_each_parsing_phase(stage_ready):
    _,_,site,_=stage_ready;process_inputs(site)
    write(site,'20261006','sub_23.log',[('23:59:02.000','OK detail')])
    client,runtime,_,key,ctx=started(stage_ready,allow_alarm_unavailable=True)
    observed=[];advance=ctx.advance
    async def record(status,stage,progress):
        await advance(status,stage,progress)
        job=runtime.jobs.repository.get(key)
        observed.append((progress,job.files_done,len(rows(runtime,'parsed_event'))))
    ctx.advance=record
    async def execute():
        async with ctx.file_pipeline(report_progress=True) as pipeline:
            await pipeline.process_files()
            assert runtime.jobs.repository.get(key).progress==30
            await pipeline.read_window(START,END)
            assert runtime.jobs.repository.get(key).progress==50
            await ctx.advance('parsing','extended_window',55)
            write(site,'20261007','sub_00.log',[('00:00:02.000','OK extra')])
            await pipeline.read_window(START,END)
            assert runtime.jobs.repository.get(key).progress==55
    call(client,execute)
    assert any(0<p<30 and done==1 and events>0 for p,done,events in observed)
    assert any(p==50 and done==3 for p,done,_ in observed)
    assert [p for p,_,_ in observed]==sorted(p for p,_,_ in observed)
    assert runtime.jobs.repository.get(key).status=='parsing'


def test_full_preserves_process_contents_and_never_reparses_overlapping_windows(stage_ready,monkeypatch):
    _,_,site,_=stage_ready;process_inputs(site)
    write(site,'20261006','sub_23.log',[('23:59:02.120000','OK detail')])
    write(site,'20261007','sub_00.log',[('00:00:02.3','OK detail')],tail=True)
    write(site,'20261006','sub_12.log',[('12:00:00.1','OK outside')])
    (site/'20261006'/'PM1'/'notes.txt').write_text('unknown type',encoding='utf-8')
    counts=count_parses(monkeypatch)
    client,runtime,_,key,ctx=started(stage_ready,allow_alarm_unavailable=True)
    async def execute():
        async with ctx.file_pipeline(limits=BatchLimits(1,4096)) as pipeline:
            first=await pipeline.process_files()
            assert len(rows(runtime,'parsed_event'))==4  # full keeps non-process lines too
            window=await pipeline.read_window(START,END)
            again=await pipeline.read_window(START,END)
            await pipeline.seal_catalog()
            return first,window,again,pipeline
    first,window,again,pipeline=call(client,execute)
    assert len(first.file_ids)==2 and first.metrics['max_batch_rows']==1
    assert all(len(file_id)==16 for file_id in first.file_ids)  # -512: 줄마다 반복되는 ID라 짧게 둔다
    assert window.reused_files==2 and window.failed_files==1 and window.alarm_files_ready is False
    assert again.reused_files==5 and again.metrics['events']==0
    assert all(value==1 for value in counts.values()) and len(counts)==5
    assert not any(name.endswith('sub_12.log') for _,name in counts)
    assert len(rows(runtime,'parsed_event'))==6
    saved=rows(runtime,'log_file');assert len(saved)==5
    assert all(json.loads(r['parse_stats_json'])['state']!='pending' for r in saved)
    assert any(json.loads(r['parse_stats_json']).get('stats',{}).get('unparsed_reasons',{}).get('line_incomplete') for r in saved if r['log_type'])
    assert (runtime.jobs.repository.get(key).status,runtime.jobs.repository.get(key).has_issues)==('parsing',True)
    assert not rows(runtime,'execution') and not rows(runtime,'incident')
    event_id='Module1/20261006/PM1/sequence_23.log:1'
    response=client.get(f'/api/jobs/{key}/event',params={'event_id':event_id})
    assert response.status_code==200,response.text
    event=response.json()['record']['event']
    # The pipeline preserves DATA's emitted timestamp (the parser emits ms here).
    assert (event['pm'],event['ts'],event['line_no'])==('Module1','2026-10-06T23:59:00.120',1)
    assert not pipeline.runner.children and not runtime.jobs.file_stages


def test_process_index_stores_only_process_events_with_complete_file_stats(stage_ready,monkeypatch):
    _,_,site,_=stage_ready;process_inputs(site)
    write(site,'20261006','sub_23.log',[('23:59:02.1','OK skip')])
    counts=count_parses(monkeypatch)
    client,runtime,_,key,ctx=started(stage_ready,mode='process_index')
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            report=await pipeline.process_files()
            with pytest.raises(ApiError):await pipeline.read_window(START,END)
            return report
    report=call(client,execute)
    assert len(report.file_ids)==2 and len(counts)==2
    assert {r['event_type'] for r in rows(runtime,'parsed_event')}=={'process_run','process_end'}
    assert sum(json.loads(r['parse_stats_json'])['stats']['ok'] for r in rows(runtime,'log_file'))==4
    progress=runtime.jobs.repository.get(key)
    assert progress.files_total==progress.files_done==2 and progress.lines_read==4
    assert progress.status=='parsing'  # no BE 2/terminal success is fabricated


def test_existing_saved_inputs_can_be_reopened_but_changed_sources_are_rejected(stage_ready,monkeypatch):
    _,_,site,_=stage_ready;process_inputs(site);counts=count_parses(monkeypatch)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=True)
    async def execute():
        async with ctx.file_pipeline() as pipeline:await pipeline.process_files()
        async with ctx.file_pipeline() as pipeline:
            reused=await pipeline.process_files()
            assert reused.reused_files==2 and reused.metrics['events']==0
            with (site/'20261006'/'PM1'/'sequence_23.log').open('a',encoding='utf-8') as stream:
                stream.write('[2026-10-06 23:59:03.1][PM6] OK appended\n')
            with pytest.raises(ApiError) as error:await pipeline.read_window(START,END)
            assert error.value.code=='SOURCE_CHANGED'
    call(client,execute)
    assert all(value==1 for value in counts.values()) and len(rows(runtime,'parsed_event'))==4


def test_admission_snapshot_survives_settings_rename_and_root_change(stage_ready):
    client,runtime,site,_=stage_ready;process_inputs(site)
    client,runtime,_,key,ctx=started(stage_ready)
    settings,tag=runtime.settings.get();settings.modules[0].pm='Renamed';settings.modules[0].aliases=[]
    settings.modules[0].root.path_template=str(site/'missing'/'{날짜}')
    runtime.settings.replace(settings,tag)
    async def execute():
        async with ctx.file_pipeline() as pipeline:return await pipeline.process_files()
    assert len(call(client,execute).file_ids)==2
    assert {r['pm'] for r in rows(runtime,'parsed_event')}=={'Module1'}
    assert runtime.jobs.repository.get(key).pm=='Module1'


def test_new_job_rereads_files_from_start_instead_of_reusing_prior_state(stage_ready,monkeypatch):
    _,_,site,_=stage_ready;process_inputs(site);counts=count_parses(monkeypatch)
    client,runtime,_,first,ctx=started(stage_ready)
    async def execute(current):
        async with current.file_pipeline() as pipeline:return await pipeline.process_files()
    first_report=call(client,execute,ctx)
    assert client.post('/api/jobs/'+first+'/cancel').status_code==202
    with pytest.raises(JobCancelled):call(client,ctx.checkpoint)
    _,_,_,second,next_ctx=started(stage_ready)
    second_report=call(client,execute,next_ctx)
    assert second!=first and set(first_report.file_ids).isdisjoint(second_report.file_ids)
    assert second_report.reused_files==0 and second_report.metrics['events']==4
    assert set(counts.values())=={2}
    assert Counter(row['job_id'] for row in rows(runtime,'parsed_event'))=={first:4,second:4}


def test_parallel_coordinators_are_rejected_without_losing_the_owner(stage_ready):
    client,_,_,_,ctx=started(stage_ready)
    async def execute():
        async with ctx.file_pipeline():
            with pytest.raises(ApiError) as error:
                async with ctx.file_pipeline():pass
            assert error.value.code=='FILE_STAGE_IN_USE'
        assert not ctx.service.file_stages
        async with ctx.file_pipeline():pass
    call(client,execute)


@pytest.mark.parametrize('allow',[False,True])
def test_absent_alarm_requires_explicit_consent_and_is_never_zero_alarm_success(stage_ready,allow):
    _,_,site,_=stage_ready;process_inputs(site)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=allow)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            if allow:
                report=await pipeline.read_window(START,END)
                assert report.alarm_files_ready is False
            else:
                with pytest.raises(ApiError) as error:await pipeline.read_window(START,END)
                assert error.value.code=='ALARM_UNAVAILABLE'
    call(client,execute)
    assert 'ALARM_UNAVAILABLE' in rows(runtime)[0]['error_json']


def alarm_root(stage_ready, *, next_day=True):
    _,runtime,site,_=stage_ready
    directory=site/'alarms';directory.mkdir()
    dates=['20261006','20261007'] if next_day else ['20261006']
    for date in dates:
        local=date[:4]+'-'+date[4:6]+'-'+date[6:]
        (directory/(date+'.log')).write_text(f'[{local} 23:59:00.1][PM6] OK alarm\n',encoding='utf-8')
    settings,tag=runtime.settings.get()
    settings.alarm_roots['EQ1']=RootConfig(path_template=str(directory/'{날짜}.log'),source_type='SYNTHETIC',masking_scope='synthetic')
    runtime.settings.replace(settings,tag)


def test_alarm_uses_snapshot_aliases_and_original_source_ids(stage_ready):
    _,_,site,_=stage_ready;process_inputs(site);alarm_root(stage_ready)
    client,runtime,_,_,ctx=started(stage_ready)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            report=await pipeline.read_window(START,END)
            await pipeline.seal_catalog(start='2026-10-06T23:59:00.120')  # observed DATA time, unknown end
            return report
    report=call(client,execute)
    assert report.alarm_files_ready is True
    saved=[r for r in rows(runtime,'parsed_event') if r['event_id'].startswith('alarm/')]
    assert len(saved)==2 and {r['pm'] for r in saved}=={'Module1'}
    config=json.loads(rows(runtime)[0]['config_json'])
    assert config['observation_start']=='2026-10-06T23:59:00.120' and config['observation_end'] is None


def test_missing_next_day_alarm_is_not_reported_as_complete_input(stage_ready):
    _,_,site,_=stage_ready;process_inputs(site);alarm_root(stage_ready,next_day=False)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=True)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            return await pipeline.read_window(START,END)
    assert call(client,execute).alarm_files_ready is False
    assert any(r['event_id'].startswith('alarm/') for r in rows(runtime,'parsed_event'))
    assert 'ALARM_UNAVAILABLE' in rows(runtime)[0]['error_json']


@pytest.mark.parametrize('allow',[False,True])
def test_alarm_catalog_access_failure_preserves_explicit_optional_policy(stage_ready,allow):
    _,_,site,_=stage_ready;process_inputs(site);alarm_root(stage_ready)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=allow)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            original=pipeline.runner.run
            async def denied(payload,**options):
                if payload.get('pm')=='alarm':return {'error':'denied'}
                return await original(payload,**options)
            pipeline.runner.run=denied
            if allow:
                assert (await pipeline.read_window(START,END)).alarm_files_ready is False
            else:
                with pytest.raises(ApiError) as error:await pipeline.read_window(START,END)
                assert error.value.code=='ROOT_ACCESS_DENIED'
    call(client,execute)
    assert 'ROOT_ACCESS_DENIED' in rows(runtime)[0]['error_json']


@pytest.mark.parametrize('registered',[False,True])
def test_alarm_shaped_file_in_pm_folder_is_never_read_as_alarm(stage_ready,registered):
    # -578: 알람은 알람 경로에서만. PM 폴더의 20261006.log는 알람 경로가 없으면 미관측, 있으면 그 경로 파일만 읽는다
    _,_,site,_=stage_ready;process_inputs(site)
    write(site,'20261006','20261006.log',[('23:59:00.5','OK stray alarm')])
    if registered:
        alarm_root(stage_ready)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=not registered)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            return await pipeline.read_window(START,END)
    assert call(client,execute).alarm_files_ready is registered
    alarms=[row for row in rows(runtime,'log_file') if row['log_type']=='alarm']
    assert not any(row['source_file'].endswith('20261006.log') and row['source_root']!='alarm' for row in rows(runtime,'log_file'))
    assert (bool(alarms) and all(row['source_root']=='alarm' for row in alarms)) if registered else not alarms


def test_optional_alarm_parse_failure_keeps_file_failure_and_does_not_claim_ready(stage_ready,monkeypatch):
    _,_,site,_=stage_ready;process_inputs(site);alarm_root(stage_ready)
    client,runtime,_,_,ctx=started(stage_ready,allow_alarm_unavailable=True)
    original=runner.parse_files
    def vanished(jobs,*args,**kwargs):
        jobs=list(jobs)
        for job in jobs:
            if job.log_file.source_root=='alarm':job.path.unlink()
        yield from original(jobs,*args,**kwargs)
    monkeypatch.setattr(runner,'parse_files',vanished)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            return await pipeline.read_window(START,END)
    report=call(client,execute)
    assert report.alarm_files_ready is False and report.failed_files==2
    assert len(rows(runtime,'parsed_event'))==4
    assert all(json.loads(row['parse_stats_json'])['state']=='failed'
               for row in rows(runtime,'log_file') if row['source_root']=='alarm')


def test_required_parse_failure_preserves_other_files_and_finalizes_failed_job(stage_ready,monkeypatch):
    client,runtime,site,_=stage_ready;process_inputs(site)
    original=runner.parse_files
    def vanished(jobs,*args,**kwargs):
        jobs=list(jobs);jobs[0].path.unlink()
        yield from original(jobs,*args,**kwargs)
    monkeypatch.setattr(runner,'parse_files',vanished)
    async def executor(ctx):
        async with ctx.file_pipeline() as pipeline:await pipeline.process_files()
    runtime.jobs.executor=executor
    key=create(client).json()['job_id']
    async def finished():await asyncio.gather(*tuple(runtime.jobs.tasks.values()))
    call(client,finished)
    assert runtime.jobs.repository.get(key).status=='failed'
    assert len(rows(runtime,'parsed_event'))==2
    assert sorted(json.loads(r['parse_stats_json'])['state'] for r in rows(runtime,'log_file'))==['failed','parsed']
    assert 'REQUIRED_FILE_FAILED' in rows(runtime)[0]['error_json']
    assert 'FileNotFoundError' not in rows(runtime)[0]['error_json']
    assert not runtime.jobs.file_stages


def test_no_target_process_file_is_not_replaced_by_next_day_input(stage_ready):
    client,runtime,site,_=stage_ready
    write(site,'20261007','sequence_00.log',[('00:00:00.1','PROC RUN')])
    client,runtime,_,_,ctx=started(stage_ready)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            with pytest.raises(ApiError) as error:await pipeline.process_files()
            assert error.value.code=='NO_PROCESS_FILES'
    call(client,execute)
    assert not rows(runtime,'log_file') and not rows(runtime,'parsed_event')


@pytest.mark.parametrize('shutdown',[False,True])
def test_cancel_or_shutdown_while_real_data_is_busy_reaps_children_and_keeps_commits(stage_ready,monkeypatch,shutdown):
    client,runtime,site,parsed=stage_ready;process_inputs(site,slow_next=True)
    body=parsed.model_dump(mode='json')
    body['name']='slow'
    body['log_types'][0]['rules'].insert(0,dict(id='slow',regex='^(a+)+$',template='<*>',event_type='info'))
    value=ParsingProfile.model_validate(body)
    runtime.database.write(lambda u:runtime.profiles.repository.insert(u,value))
    entered=threading.Event();original=runner._Worker.start;owners=[]
    def start(worker,fn,job,kwargs,timeout):
        original(worker,fn,job,kwargs,timeout)
        if job.log_file.date=='20261007':entered.set()
    monkeypatch.setattr(runner._Worker,'start',start)
    baseline={child.pid for child in multiprocessing.active_children()}
    async def executor(ctx):
        async with ctx.file_pipeline() as pipeline:
            owners.append(pipeline)
            await pipeline.process_files()
    runtime.jobs.executor=executor
    key=create(client,profile_version=value.version_id).json()['job_id']
    assert entered.wait(10),'second DATA file did not start'
    # -552: DATA now runs ahead of storage, so a started second file no longer means the first is committed
    deadline=time.monotonic()+10
    while len(rows(runtime,'parsed_event'))<2 and time.monotonic()<deadline:time.sleep(.05)
    async def finish():
        if shutdown:await runtime.jobs.close()
        else:
            await runtime.jobs.cancel(key)
            await asyncio.gather(*tuple(runtime.jobs.tasks.values()))
    started_at=time.monotonic()
    call(client,lambda:asyncio.wait_for(finish(),timeout=8))
    assert time.monotonic()-started_at<8  # DATA default per-file timeout is 30s
    assert runtime.jobs.repository.get(key).status=='cancelled'
    assert len(rows(runtime,'parsed_event'))==2
    assert sorted(json.loads(r['parse_stats_json'])['state'] for r in rows(runtime,'log_file'))==['cancelled','parsed']
    assert not ({child.pid for child in multiprocessing.active_children()}-baseline)
    assert not runtime.jobs.file_stages and all(not owner.runner.children for owner in owners)


@pytest.mark.parametrize('start,end',[(END,START),('2026-10-06','2026-10-07'),('2026-10-05T23:59:00',END),
                                     (START,'2026-10-08T00:00:00'),(START,END+'Z')])
def test_unsupported_window_is_rejected_before_metadata_work(stage_ready,start,end):
    _,_,site,_=stage_ready;process_inputs(site)
    client,_,_,_,ctx=started(stage_ready,allow_alarm_unavailable=True)
    async def execute():
        async with ctx.file_pipeline() as pipeline:
            await pipeline.process_files()
            with pytest.raises(ApiError) as error:await pipeline.read_window(start,end)
            assert error.value.code=='INVALID_OBSERVATION_RANGE'
    call(client,execute)


def test_parse_workers_use_up_to_four_alone_and_split_cpus_between_concurrent_jobs():
    from api.file_pipeline import parse_workers
    assert parse_workers(1, cpus=16)==min(runner.DEFAULT_WORKERS,16)
    assert parse_workers(3, cpus=8)==min(runner.DEFAULT_WORKERS,2)
    assert parse_workers(3, cpus=2)==1  # never 0 workers
