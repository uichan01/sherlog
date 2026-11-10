"""Real HTTP/SQLite/source-worker checks, with synthetic evidence only."""
import asyncio
from io import BytesIO
import os
import shutil
import sqlite3

from jsonschema import Draft202012Validator
import pytest

from api.source_reader import CONTEXT_LIMIT, LINE_LIMIT, excerpt, read_source, SourceChanged
from parsing.engine import _LineParser
from parsing.models import ParsedEvent
from parsing.profile import ParsingProfile
from storage import encode_json
from test_profiles_api import running, profile, error, CONTRACT


def seed(runtime, day, raw, *, job='j1', name='sequence.log', events=None, encodings=None):
    value = profile()
    value['status'] = 'approved'
    if encodings:
        value['log_types'][0]['encodings'] = encodings
    parsed_profile = ParsingProfile.model_validate(value)
    path = day / name
    path.write_bytes(raw)
    stat = path.stat()
    relative = '20261006/' + name
    if events is None:
        parser = _LineParser(name, 'Module1', relative, parsed_profile.log_types[0],
                             parsed_profile.version_id, 'Module1', {})
        events = parser.parse_chunk(raw, offset=0, line_no=1, mark_incomplete_tail=True)
    def save(unit):
        if not unit.scalar('SELECT count(*) FROM parsing_profile'):
            runtime.profiles.repository.insert(unit, parsed_profile)
        config = {'roots': {'Module1': {'path_template': str(day.parent / '{날짜}')}}}
        unit.execute('''INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at,finished_at)
                        VALUES (?,?,?,?,'failed',?,? ,?)''',
                     (job, parsed_profile.version_id, 'Module1', '20261006', encode_json(config),
                      '2026-10-27T00:00:00Z', '2026-10-27T00:01:00Z'))
        unit.execute('''INSERT INTO log_file(job_id,file_id,source_root,source_file,log_type,size_bytes,mtime)
                        VALUES (?,'f1','Module1',?,'sequence',?,?)''', (job, relative, len(raw), stat.st_mtime))
        for event in events:
            fields = event.model_dump(mode='json')
            columns = ['job_id', 'file_id']
            values = [job, 'f1']
            for key in ('event_id','byte_offset','pm','ts','submodule','function','status','event_type',
                        'process_type','level','level_source','message','parse_status','unparsed_reason'):
                columns.append(key); values.append(fields[key])
            for key in ('args', 'params', 'attrs'):
                columns.append(key + '_json'); values.append(encode_json(fields[key]))
            unit.execute('INSERT INTO parsed_event (' + ','.join(columns) + ') VALUES (' + ','.join('?' for _ in values) + ')', values)
    runtime.database.write(save)
    return path, events


def request(client, event, *, job='j1', route='source', **params):
    return client.get('/api/jobs/' + job + '/' + route, params={'event_id': event.event_id, **params})


def valid(response, schema):
    assert response.status_code == 200, response.text
    result = response.json()
    Draft202012Validator({'$ref': '#/components/schemas/' + schema, 'components': CONTRACT['components']}).validate(result)
    assert response.headers['cache-control'] == 'no-store'
    return result


@pytest.mark.parametrize('encoding,bom,newline', [('utf-8',False,b'\n'), ('utf-8',True,b'\r\n'), ('cp949',False,b'\r\n')])
def test_data_encoding_offsets_messages_and_snapshot_tail(running, encoding, bom, newline):
    client, runtime, day = running
    text = ['[2026-10-06 18:00:00] OK A', '[2026-10-06 18:00:01] 한글 경고', '미완성']
    raw = (b'\xef\xbb\xbf' if bom else b'') + newline.join(line.encode(encoding) for line in text)
    _, events = seed(runtime, day, raw)
    for i, event in enumerate(events):
        detail = valid(request(client, event, route='event'), 'EventDetail')
        assert ParsedEvent.model_validate(detail['record']['event']) == event
        source = valid(request(client, event), 'SourceExcerpt')
        assert source['state'] == 'unchanged'
        assert [line['text'] for line in source['lines']] == text
        assert [line['line_no'] for line in source['lines']] == [1,2,3]
        assert [line['is_target'] for line in source['lines']] == [n == i for n in range(3)]
        assert not source['truncated_before'] and not source['truncated_after']


def test_inbound_outbound_links_job_isolation_and_stored_detail_without_source(running):
    client, runtime, day = running
    path, events = seed(runtime, day, b'first\nsecond\nthird\n')
    _, other = seed(runtime, day, b'other\n', job='j2', name='other.log')
    def links(unit):
        for start, end, kind, certainty in [(events[0],events[1],'call','confirmed'), (events[1],events[2],'context','inferred')]:
            unit.execute('INSERT INTO event_link VALUES (?,?,?,?,?,?)', ('j1',start.event_id,end.event_id,kind,certainty,'synthetic evidence'))
    runtime.database.write(links)
    path.unlink()
    result = valid(request(client, events[1], route='event'), 'EventDetail')
    assert len(result['links']) == 2 and {link['certainty'] for link in result['links']} == {'confirmed','inferred'}
    assert result['record']['event']['message'] == 'second'
    error(request(client, events[1]),410,'SOURCE_MISSING')
    for route in ('event','source'):
        error(request(client, other[0], route=route),404,'RESOURCE_NOT_FOUND')
        error(request(client, events[0], route=route, job='missing'),404,'RESOURCE_NOT_FOUND')


def test_event_id_final_colon_and_slashes_are_preserved_without_opening_file(running):
    client, runtime, day = running
    _, events = seed(runtime, day, b'raw\n')
    event_id = 'Module1/20261006/name:part.log:1'
    def update(unit):
        unit.execute('UPDATE log_file SET source_file=? WHERE job_id=?', ('20261006/name:part.log','j1'))
        unit.execute('UPDATE parsed_event SET event_id=? WHERE job_id=?', (event_id,'j1'))
    runtime.database.write(update)
    r = client.get('/api/jobs/j1/event',params={'event_id':event_id})
    value = valid(r,'EventDetail')['record']['event']
    assert value['event_id'] == event_id and value['source_file'] == '20261006/name:part.log' and value['line_no'] == 1


def test_appends_never_extend_the_historical_incomplete_tail_and_current_settings_do_not_redirect(running):
    client, runtime, day = running
    path, events = seed(runtime, day, b'first\noriginal tail')
    assert 'line_incomplete' in events[-1].unparsed_reason
    with path.open('ab') as output: output.write(b' EXTENDED\nnew line\n')
    settings, tag = runtime.settings.get()
    settings.modules[0].root.path_template = str(day.parent / 'gone' / '{날짜}')
    runtime.settings.replace(settings, tag)
    result = valid(request(client, events[-1]),'SourceExcerpt')
    assert result['state'] == 'appended' and [line['text'] for line in result['lines']] == ['first','original tail']
    assert not result['truncated_after']
    assert valid(request(client,events[-1],route='event'),'EventDetail')['record']['event']['message'] == 'original tail'


@pytest.mark.parametrize('change',['shrink','mtime','missing'])
def test_changed_or_missing_source_is_an_error_but_detail_survives(running,change):
    client, runtime, day = running
    path, events = seed(runtime, day, b'first\nsecond\n')
    info = path.stat()
    if change == 'shrink': path.write_bytes(b'one\n')
    elif change == 'mtime': os.utime(path, (info.st_atime, info.st_mtime + 10))
    else: path.unlink()
    error(request(client,events[0]),410 if change=='missing' else 409,'SOURCE_MISSING' if change=='missing' else 'SOURCE_CHANGED')
    valid(request(client,events[0],route='event'),'EventDetail')


@pytest.mark.parametrize('relative',['../outside.log','/outside.log','C:/outside.log','C:outside.log','//server/share/file','20261006/sequence.log:ads','20261006/./sequence.log'])
def test_persisted_paths_cannot_escape_or_open_ads(running,relative):
    client,runtime,day = running
    _,events = seed(runtime,day,b'raw\n')
    runtime.database.write(lambda unit: unit.execute('UPDATE log_file SET source_file=? WHERE job_id=?',(relative,'j1')))
    error(request(client,events[0]),403,'SOURCE_ACCESS_DENIED')


@pytest.mark.parametrize('query',['','?event_id=','?event_id=a&event_id=b','?event_id=a&path=PRIVATE_MARKER',
                                  '?event_id=a&before=-1','?event_id=a&after=16','?event_id=a&before=1.0',
                                  '?event_id=a&after=+1','?event_id=a&before=1&before=2'])
def test_invalid_source_queries(query,running):
    client,_,_ = running
    error(client.get('/api/jobs/j1/source'+query),422,'VALIDATION_ERROR')


def test_body_and_context_on_detail_are_rejected_and_session_checked_first(running):
    client,runtime,day = running
    _,events = seed(runtime,day,b'a\nb\nc\n')
    event = events[1]
    for route in ('event','source'):
        error(client.request('GET','/api/jobs/j1/'+route, params={'event_id':event.event_id},content=b'PRIVATE_MARKER'),422,'VALIDATION_ERROR')
    error(request(client,event,route='event',before=0),422,'VALIDATION_ERROR')
    error(client.get('/api/jobs/j1/source',headers={'X-Sherlog-Session':'wrong'}),401,'SESSION_REQUIRED')
    result = valid(request(client,event,before=0,after=0),'SourceExcerpt')
    assert len(result['lines']) == 1 and result['lines'][0]['text'] == 'b'


@pytest.mark.parametrize('size,status', [(LINE_LIMIT,200), (LINE_LIMIT+1,413)])
def test_target_line_limit_includes_terminator(running,size,status):
    client,runtime,day = running
    _,events = seed(runtime,day,b'x'*(size-1)+b'\n')
    r = request(client,events[0])
    if status==413: error(r,413,'SOURCE_LINE_TOO_LARGE')
    else: assert len(valid(r,'SourceExcerpt')['lines'][0]['text']) == size-1


def test_large_surrounding_lines_are_omitted_as_whole_lines(running):
    client,runtime,day = running
    raw = b'x'*CONTEXT_LIMIT+b'\nTARGET\n'+b'y'*CONTEXT_LIMIT+b'\n'
    # The API uses the saved offset; no parser or whole-file read is needed by the request.
    target = ParsedEvent(event_id='Module1/20261006/sequence.log:2',source_root='Module1',source_file='20261006/sequence.log',
                         line_no=2,byte_offset=CONTEXT_LIMIT+1,log_type='sequence',message='TARGET',parse_status='unparsed',
                         unparsed_reason='header_mismatch',profile_version='synthetic-v1')
    seed(runtime,day,raw,events=[target])
    result=valid(request(client,target),'SourceExcerpt')
    assert result['lines']==[{'line_no':2,'text':'TARGET','is_target':True}]
    assert result['truncated_before'] and result['truncated_after']


def test_context_total_budget_and_bof_eof_are_distinct():
    raw=(b'a'*40000+b'\n')*40
    result=excerpt(BytesIO(raw),offset=20*40001,line_no=21,size=len(raw),encodings=['utf-8'],before=15,after=15)
    assert sum(len(line['text'])+1 for line in result['lines']) <= CONTEXT_LIMIT
    assert not result['truncated_before'] and result['truncated_after']
    boundary=excerpt(BytesIO(b'a\nb\n'),offset=0,line_no=1,size=4,encodings=['utf-8'],before=15,after=15)
    assert not boundary['truncated_before'] and not boundary['truncated_after']


def test_late_offset_reads_are_bounded_and_never_scan_prefix(tmp_path):
    path=tmp_path/'large.log'
    offset=128*1024*1024
    with path.open('wb') as stream:
        stream.seek(offset-6);stream.write(b'\nprev\nTARGET\nnext\n')
    class Meter:
        def __init__(self,stream): self.stream=stream; self.reads=[]
        def seek(self,offset): self.stream.seek(offset)
        def read(self,size):
            assert 0 < size <= 8192
            self.reads.append((self.stream.tell(),size))
            return self.stream.read(size)
    with path.open('rb') as stream:
        meter=Meter(stream)
        result=excerpt(meter,offset=offset,line_no=100,size=path.stat().st_size,encodings=['utf-8'],before=1,after=1)
    assert [line['text'] for line in result['lines']]==['prev','TARGET','next']
    assert min(start for start,_ in meter.reads)>=offset-8192
    assert sum(size for _,size in meter.reads)<20000


def test_mixed_encoding_fallback_lone_cr_and_continuation(running):
    client,runtime,day=running
    value=profile();value['log_types'][0]['continuation']=True
    parsed=ParsingProfile.model_validate(value)
    raw=b'[2026-10-06 18:00:00] OK A\ncontinuation\rinside\n\xff\n'
    parser=_LineParser('sequence.log','Module1','20261006/sequence.log',parsed.log_types[0],parsed.version_id,'Module1',{})
    events=parser.parse_chunk(raw,offset=0,line_no=1,mark_incomplete_tail=True)
    seed(runtime,day,raw,events=events)
    detail=valid(request(client,events[0],route='event'),'EventDetail')
    assert '\ncontinuation\rinside' in detail['record']['event']['message']
    source=valid(request(client,events[0]),'SourceExcerpt')
    assert source['lines'][1]['text']=='continuation\rinside' and source['lines'][2]['text']=='\ufffd'


def test_permission_errors_and_during_read_mutation_are_safe(running,monkeypatch):
    client,runtime,day=running
    path,events=seed(runtime,day,b'first\nsecond\n')
    payload=runtime.events.repository.source('j1',events[0].event_id)
    import api.source_reader as reader
    original=reader.excerpt
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        info=path.stat();os.utime(path,(info.st_atime,info.st_mtime+10))
        return result
    monkeypatch.setattr(reader,'excerpt',changed)
    with pytest.raises(SourceChanged):read_source({**payload,'before':15,'after':15})
    async def denied(*args,**kwargs):return {'error':'denied'}
    monkeypatch.setattr(runtime.events.runner,'run',denied)
    error(request(client,events[0]),403,'SOURCE_ACCESS_DENIED')


def test_detail_never_opens_source_or_reads_ai_tables(running,monkeypatch):
    client,runtime,day=running
    _,events=seed(runtime,day,b'raw\n')
    import storage.database as database_module
    original=database_module._repository_authorizer
    def authorize(action,first,second,database,trigger):
        if action==sqlite3.SQLITE_READ and first=='ai_analysis':return sqlite3.SQLITE_DENY
        return original(action,first,second,database,trigger)
    monkeypatch.setattr(database_module,'_repository_authorizer',authorize)
    async def forbidden(*args,**kwargs):raise AssertionError('source read')
    monkeypatch.setattr(runtime.events.runner,'run',forbidden)
    valid(request(client,events[0],route='event'),'EventDetail')


def test_source_worker_timeout_and_close_reap_owned_children(running):
    client,runtime,day=running
    _,events=seed(runtime,day,b'raw\n')
    runtime.events.runner.timeout=0.000001
    error(request(client,events[0]),503,'QUERY_BUDGET_EXCEEDED')
    assert not runtime.events.runner.children and runtime.events.runner.active==0


def test_rich_data_fields_and_execution_reference_survive_round_trip(running):
    client,runtime,day=running
    event=ParsedEvent(event_id='Module1/20261006/sequence.log:1',source_root='Module1',source_file='20261006/sequence.log',
                      line_no=1,byte_offset=0,pm='Module1',log_type='sequence',ts='2026-10-06T18:00:00.500000',
                      event_type='function_run',submodule='Valve',function='OPEN',args=['A','B'],status='Run',
                      level='INFO',level_source='rule',message='OPEN A B',attrs={'lot':'L1','nested':{'original':'원형'}},
                      params=[{'name':'pressure','value':1.5,'unit':'Torr'}],parse_status='ok',profile_version='synthetic-v1')
    seed(runtime,day,b'raw\n',events=[event])
    def assign(unit):
        unit.execute("INSERT INTO execution(job_id,execution_id,execution_type,ordinal,pairing_status) VALUES ('j1','x1','function',1,'missing_end')")
        unit.execute("UPDATE parsed_event SET execution_id='x1' WHERE job_id='j1'")
    runtime.database.write(assign)
    record=valid(request(client,event,route='event'),'EventDetail')['record']
    assert record['execution_id']=='x1' and record['file_id']=='f1'
    assert ParsedEvent.model_validate(record['event'])==event
    assert record['event']['ts'].endswith('.500000')


def test_blank_lines_and_unterminated_target_limit():
    raw=b'\n\nend'
    result=excerpt(BytesIO(raw),offset=1,line_no=2,size=len(raw),encodings=['utf-8'],before=15,after=15)
    assert [line['text'] for line in result['lines']]==['','','end']
    assert not result['truncated_before'] and not result['truncated_after']
    raw=b'a'*LINE_LIMIT
    assert len(excerpt(BytesIO(raw),offset=0,line_no=1,size=len(raw),encodings=['utf-8'],before=0,after=0)['lines'][0]['text'])==LINE_LIMIT



@pytest.mark.skipif(os.name!='nt',reason='Windows 경로 길이 한도(MAX_PATH 260자)에만 있는 문제다')
def test_source_under_a_long_windows_path_is_read(tmp_path):
    # -475: 기준 폴더는 확장 경로이고 OS가 돌려준 열린 파일 경로는 접두사가 없다. 같은 꼴로 비교해야 긴 경로 원문이 열린다
    from parsing.catalog import os_path
    root=tmp_path/('a'*100)/('b'*100)
    day=os_path(str(root/'20261006'));day.mkdir(parents=True)
    raw=b'first\nsecond\n';(day/'sequence.log').write_bytes(raw)
    try:
        assert len(str(root/'20261006'/'sequence.log'))>260
        result=read_source({'template':str(root/'{날짜}'),'source_file':'20261006/sequence.log','offset':6,'line_no':2,
                            'size':len(raw),'mtime':(day/'sequence.log').stat().st_mtime,'encodings':['utf-8'],'before':1,'after':0})
    finally:
        shutil.rmtree(os_path(str(tmp_path/('a'*100))))
    assert [line['text'] for line in result['lines']]==['first','second'] and result['state']=='unchanged'


def test_open_handle_outside_root_is_rejected_before_reading(running,monkeypatch):
    _,runtime,day=running
    _,events=seed(runtime,day,b'synthetic\n')
    data=runtime.events.repository.source('j1',events[0].event_id)
    import api.source_reader as reader
    monkeypatch.setattr(reader,'opened_path',lambda *_:day.parent.parent/'outside.log')
    monkeypatch.setattr(reader,'excerpt',lambda *_,**__:pytest.fail('must not read escaped handle'))
    with pytest.raises(PermissionError):read_source({**data,'before':15,'after':15})


def test_real_directory_link_cannot_escape_registered_root(running):
    client,runtime,day=running
    _,events=seed(runtime,day,b'synthetic\n')
    outside=day.parent.parent/'outside';outside.mkdir();(outside/'evidence.log').write_bytes(b'PRIVATE_MARKER\n')
    link=day/'escaped'
    if os.name=='nt':
        import _winapi
        _winapi.CreateJunction(str(outside),str(link))
    else:
        link.symlink_to(outside,target_is_directory=True)
    try:
        runtime.database.write(lambda unit:unit.execute("UPDATE log_file SET source_file='20261006/escaped/evidence.log' WHERE job_id='j1'"))
        error(request(client,events[0]),403,'SOURCE_ACCESS_DENIED')
    finally:
        if os.name=='nt':link.rmdir()
        else:link.unlink()


def test_worker_close_and_task_cancellation_reap_children(running):
    client,runtime,day=running
    slow=day/'slow.py';slow.write_text('import time\ntime.sleep(30)\n',encoding='utf-8')
    async def exercise():
        runner=runtime.events.runner
        task=asyncio.create_task(runner.run({},worker=slow))
        for _ in range(100):
            if runner.children:break
            await asyncio.sleep(.01)
        assert runner.children
        children=tuple(runner.children)
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        assert all(child.returncode is not None for child in children)
        assert not runner.children and not runner.tasks and runner.active==0
        task=asyncio.create_task(runner.run({},worker=slow))
        for _ in range(100):
            if runner.children:break
            await asyncio.sleep(.01)
        assert runner.children
        children=tuple(runner.children)
        await runtime.events.close()
        assert task.done() and all(child.returncode is not None for child in children)
        assert not runner.children and not runner.tasks and runner.active==0
    client.portal.call(exercise)
