"""Profile HTTP/SQLite/DATA sample validation using synthetic local files."""
import asyncio
import copy
import json
import os
from pathlib import Path
import secrets
from concurrent.futures import ThreadPoolExecutor
import threading
import time

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from api import LocalConfig, create_app
from api.errors import ApiError
from api.profile_models import ProfileValidationRequest
from api.profile_repository import record_tag
from api.settings_models import Settings
from parsing.profile import ParsingProfile
from parsing.validator import ProfileReport

ROOT=Path(__file__).resolve().parents[2]
MODULE='mod-1'
CONTRACT=json.loads((ROOT/'docs/api/API_CONTRACT.json').read_text(encoding='utf-8'))


def profile(name='synthetic',version=1):
    return {'name':name,'version':version,'status':'draft','source':'manual','log_types':[
        {'log_type':kind,'file_patterns':['^'+kind+r'\.log$'],
         'header':{'regex':r'^\[(?P<ts>[^\]]+)\]\s*','ts_format':'%Y-%m-%d %H:%M:%S'},
         'rules':[{'id':'ok','regex':r'^OK (?P<value>\w+)$','template':'OK <*>','event_type':'info'}]}
        for kind in ('sequence','submodule','alarm')]}


@pytest.fixture
def running(tmp_path):
    logs=tmp_path/'logs';day=logs/'20261006';day.mkdir(parents=True)
    for kind in ('sequence','submodule','alarm'):
        (day/(kind+'.log')).write_text('[2026-10-06 18:00:00] OK V1\n',encoding='utf-8')
    (day/'notes.txt').write_text('must not parse unknown files',encoding='utf-8')
    config=LocalConfig(session_token=secrets.token_urlsafe(32),result_directory=tmp_path/'results')
    app=create_app(config)
    with TestClient(app,base_url='http://127.0.0.1',headers={'X-Sherlog-Session':config.session_token}) as client:
        runtime=app.state.runtime
        settings,tag=runtime.settings.get();data=settings.model_dump(mode='json')
        data.update(modules=[{'module_id':MODULE,'equipment_id':'EQ1','pm':'Module1','aliases':['PM6'],
            'root':{'path_template':str(logs/'{날짜}'),'source_type':'SYNTHETIC','masking_scope':'synthetic'},
            'default_profile_version':None,'default_baselines':[]}],default_module_id=MODULE)
        # Seed a known module_id; PUT itself issues random IDs (covered in test_settings).
        runtime.settings.store.save(Settings.model_validate(data))
        yield client,runtime,day


def create(client,value=None):
    return client.post('/api/profiles',json={'profile':value or profile()})


def test_manual_input_diagnostics_are_located_and_redacted(running):
    client, _, _ = running
    invalid = profile()
    del invalid['log_types'][0]['file_patterns']
    response = create(client, invalid)
    assert response.status_code == 422
    assert {'field': 'body.profile.log_types[0].file_patterns', 'reason': '필수 항목을 입력해 주세요.'} in response.json()['error']['details']
    invalid = profile()
    invalid['log_types'][0]['rules'][0]['regex'] = '(private-log-secret'
    response = create(client, invalid)
    assert response.status_code == 422
    assert {'field': 'body.profile.log_types[0].rules[0].regex', 'reason': '정규식 문법을 확인해 주세요.'} in response.json()['error']['details']
    assert 'private-log-secret' not in response.text
    saved = create(client)
    assert saved.status_code == 201
    response = client.put('/api/profiles/draft', params={'profile_version': 'synthetic-v1'}, headers={'If-Match': saved.headers['etag']}, json={'profile': invalid})
    assert response.status_code == 422
    assert response.json()['error']['details'][0]['field'] == 'body.profile.log_types[0].rules[0].regex'
    assert 'private-log-secret' not in response.text


def test_manual_diagnostics_do_not_echo_unknown_keys_or_context():
    from api.errors import profile_input_details
    details = profile_input_details([{'loc': ('body','profile','log_types',0,'level_map','secret-key'), 'type':'enum','input':'secret-value','msg':'secret-message','ctx':{'secret':'secret-context'}}])
    public = json.dumps([d.model_dump() for d in details])
    assert 'secret' not in public
    assert details[0].field == 'body.profile.log_types[0].level_map'


def get(client,version='synthetic-v1'):
    return client.get('/api/profiles/detail',params={'profile_version':version})


def validate(client,tag,*,version='synthetic-v1',allow=False,module_id=MODULE,date='20261006'):
    return client.post('/api/profiles/validate',params={'profile_version':version},headers={'If-Match':tag},
                       json={'selection':{'module_id':module_id,'target_date':date},'allow_alarm_unavailable':allow})


def approve(client,tag,version='synthetic-v1'):
    return client.post('/api/profiles/approve',params={'profile_version':version},headers={'If-Match':tag})


def error(response,status,code):
    assert response.status_code==status,response.text
    Draft202012Validator({'$ref':'#/components/schemas/ErrorResponse','components':CONTRACT['components']}).validate(response.json())
    assert response.json()['error']['code']==code
    assert response.json()['error']['request_id']==response.headers['x-request-id']
    assert 'PRIVATE_MARKER' not in response.text


def test_built_in_profile_is_always_there_and_a_raised_version_is_added(tmp_path, monkeypatch):
    """-310/-348: the app (default_profile=True) always has the approved built-in '기본', even beside the user's
    profiles. A raised dummy_etch.json version adds '기본-vN' as the latest; older built-ins stay as 'previous'.
    No existing row is rewritten, and a user's own '기본-vN' blocks nothing. Reopening never adds twice."""
    def listing(results, default_profile, before=None):
        config=LocalConfig(session_token=secrets.token_urlsafe(32),result_directory=results,default_profile=default_profile)
        with TestClient(create_app(config),base_url='http://127.0.0.1',headers={'X-Sherlog-Session':config.session_token}) as client:
            if before:
                assert client.post('/api/profiles',json={'profile':before}).status_code==201
            items=client.get('/api/profiles').json()['items']
            tags={x['profile_version']:client.get('/api/profiles/detail',params={'profile_version':x['profile_version']}).headers['etag'] for x in items}
            return [(x['profile_version'],x['status'],x['builtin']) for x in items],tags
    assert listing(tmp_path/'a',False)[0]==[]                                # tests and other hosts: no seed
    assert listing(tmp_path/'a',True)[0]==listing(tmp_path/'a',True)[0]==[('기본-v11','approved','latest')]
    assert listing(tmp_path/'b',False,profile())[0]==[('synthetic-v1','draft',None)]
    older=json.loads((ROOT/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
    older['version']=10
    (tmp_path/'older.json').write_text(json.dumps(older),encoding='utf-8')
    with monkeypatch.context() as patch:
        patch.setattr('api.profile_service.DEFAULT_PROFILE',tmp_path/'older.json')
        rows,before=listing(tmp_path/'b',True)                               # beside the user's profile (-348)
    assert rows==[('synthetic-v1','draft',None),('기본-v10','approved','latest')]
    rows,after=listing(tmp_path/'b',True)
    assert rows==[('synthetic-v1','draft',None),('기본-v10','approved','previous'),('기본-v11','approved','latest')]
    assert {k:after[k] for k in before}==before                               # existing rows untouched
    mine=profile('기본',11)                                                  # a user's own '기본-v11' already there
    assert listing(tmp_path/'c',False,mine)[0]==[('기본-v11','draft',None)]
    assert listing(tmp_path/'c',True)[0]==[('기본-v11','draft',None)]         # kept as it is, startup does not fail


def test_profile_delete_refuses_each_reference_and_removes_only_that_row(running, tmp_path, monkeypatch):
    """-349: a profile goes only when nothing points at it. Each reference (analysis, normal baseline, module default,
    the app's latest built-in) alone refuses with 409 PROFILE_IN_USE and a count; the row and every other row stay."""
    client,runtime,_=running
    def delete(version,tag=None,**extra):
        return client.request('DELETE','/api/profiles/detail',params={'profile_version':version},
                              headers={} if tag is None else {'If-Match':tag},**extra)
    def refused(version,field,reason):
        response=delete(version,get(client,version).headers['etag']);error(response,409,'PROFILE_IN_USE')
        assert [(d['field'],d['reason']) for d in response.json()['error']['details']]==[(field,reason)]
        assert get(client,version).status_code==200
    for name in ('job','base','default','free'):
        assert create(client,profile(name)).status_code==201
    older=json.loads((ROOT/'backend/parsing/profiles/dummy_etch.json').read_text(encoding='utf-8'))
    older['version']=10
    (tmp_path/'older.json').write_text(json.dumps(older),encoding='utf-8')
    with monkeypatch.context() as patch:
        patch.setattr('api.profile_service.DEFAULT_PROFILE',tmp_path/'older.json')
        runtime.profiles.initialize()
    runtime.profiles.initialize()
    approved={v:{**get(client,v).json()['profile'],'status':'approved'} for v in ('job-v1','base-v1','default-v1')}
    def references(unit):                                                     # analyses and baselines need approved rules
        unit.executemany('UPDATE parsing_profile SET profile_json=? WHERE profile_version=?',[(json.dumps(v),k) for k,v in approved.items()])
        unit.executemany('INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,config_json,created_at,started_at,finished_at) VALUES (?,?,?,?,?,?,?,?,?)',
                         [(key,'job-v1',MODULE,'20261006','completed','{}',*(['2026-10-27T00:00:00Z']*3)) for key in ('j1','j2')])
        unit.execute('INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json) VALUES (?,?,?,?,?,?,?)',
                     ('b1','base-v1',MODULE,'R','PROC',1,'{}'))
    runtime.database.write(references)
    settings,tag=runtime.settings.get();settings.modules[0].default_profile_version='default-v1';runtime.settings.replace(settings,tag)
    assert validate(client,get(client,'free-v1').headers['etag'],version='free-v1').status_code==200  # its own data goes too
    error(delete('free-v1'),428,'IF_MATCH_REQUIRED')                         # same ETag precondition as other writes
    error(delete('free-v1','"stale"'),412,'EDIT_CONFLICT')
    error(delete('missing-v1','"x"'),404,'RESOURCE_NOT_FOUND')
    error(delete('free-v1',get(client,'free-v1').headers['etag'],content=b'{}'),422,'VALIDATION_ERROR')
    refused('job-v1','analysis_job','이 프로파일로 접수한 분석이 2건 있습니다.')
    refused('base-v1','normal_baseline','이 프로파일로 만든 정상 기준이 1개 있습니다.')
    refused('default-v1','modules','모듈 1개의 기본 프로파일입니다: EQ1/Module1')
    refused('기본-v11','builtin','앱 기본 프로파일의 최신 버전입니다.')
    before={x['profile_version']:get(client,x['profile_version']).headers['etag'] for x in client.get('/api/profiles').json()['items']}
    for version in ('free-v1','기본-v10'):                                     # unused draft, unused older built-in
        response=delete(version,before[version])
        assert response.status_code==204 and response.content==b'' and response.headers['cache-control']=='no-store'
        error(get(client,version),404,'RESOURCE_NOT_FOUND')
    left={x['profile_version']:get(client,x['profile_version']).headers['etag'] for x in client.get('/api/profiles').json()['items']}
    assert left=={k:v for k,v in before.items() if k not in ('free-v1','기본-v10')}  # nothing else changed
    assert [x['builtin'] for x in client.get('/api/profiles').json()['items'] if x['name']=='기본']==['latest']
    settings,tag=runtime.settings.get();settings.modules[0].default_profile_version=None;runtime.settings.replace(settings,tag)
    assert delete('default-v1',left['default-v1']).status_code==204          # refusal was only the module default


def test_create_detail_summary_and_data_version_id_are_not_reissued(running):
    client,runtime,_=running
    value=profile('한글/실험:수동',4);version='한글/실험:수동-v4'
    result=create(client,value)
    assert result.status_code==201 and result.json()['profile_version']==version
    assert result.json()['validation'] is None and result.json()['generation']=={}
    assert result.headers['location'].startswith('/api/profiles/detail?profile_version=')
    fetched=client.get(result.headers['location'])
    assert fetched.status_code==200 and fetched.headers['etag']==result.headers['etag']
    assert fetched.json()['profile']==ParsingProfile.model_validate(value).model_dump(mode='json')
    listing=client.get('/api/profiles').json()['items']
    assert listing[0]['name']==value['name'] and listing[0]['can_proceed'] is None
    assert set(listing[0])=={'profile_version','name','version','status','source','log_types','can_proceed','builtin'} and listing[0]['builtin'] is None
    with runtime.database.reader() as reader:
        assert {row['name'] for row in reader.fetchall('PRAGMA table_info(parsing_profile)')}=={'profile_version','profile_json','validation_json','generation_json'}
    error(create(client,value),409,'RESOURCE_IN_USE')


@pytest.mark.parametrize('change', ['approved','validated','llm','extra','version_string','version_bool','bad_regex','nested_extra'])
def test_create_rejects_invalid_or_forged_data_profile(running,change):
    client,_,_=running;value=profile()
    if change in ('approved','validated'):value['status']=change
    elif change=='llm':value['source']='llm'
    elif change=='extra':value['api_key']='PRIVATE_MARKER'
    elif change=='version_string':value['version']='1'
    elif change=='version_bool':value['version']=True
    elif change=='bad_regex':value['log_types'][0]['rules'][0]['regex']='PRIVATE_MARKER['
    elif change=='nested_extra':value['log_types'][0]['header']['api_key']='PRIVATE_MARKER'
    error(create(client,value),422,'VALIDATION_ERROR')
    assert client.get('/api/profiles').json()['items']==[]


def test_real_draft_validate_approve_freezes_rules_and_keeps_unknown_files(running):
    client,runtime,day=running;dedicated_alarm_root(runtime,day)  # -578: alarm logs live under the alarm path
    created=create(client);checked=validate(client,created.headers['etag'])
    assert checked.status_code==200,checked.text
    validation=checked.json()
    assert validation['report']['max_lines']==200 and validation['report']['can_proceed']
    assert validation['report']['unknown_files']==['20261006/notes.txt']
    assert validation['selection']=={'module_id':MODULE,'target_date':'20261006'}
    assert validation['roots']['Module1']['source_type']=='SYNTHETIC'
    assert all('line_count' not in file for file in validation['files'])
    assert get(client).json()['profile']['status']=='validated'
    accepted=approve(client,checked.headers['etag'])
    assert accepted.status_code==200 and accepted.json()['profile']['status']=='approved'
    assert accepted.json()['validation']==validation and '_approval' not in accepted.text
    assert approve(client,accepted.headers['etag']).json()==accepted.json()
    error(client.put('/api/profiles/draft',params={'profile_version':'synthetic-v1'},headers={'If-Match':accepted.headers['etag']},json={'profile':profile()}),409,'RESOURCE_IN_USE')
    with runtime.database.reader() as reader:
        assert reader.fetchall('PRAGMA foreign_key_check')==[]


def test_approved_revalidation_returns_new_report_without_changing_any_saved_evidence(running):
    client,runtime,day=running;dedicated_alarm_root(runtime,day)
    created=create(client);checked=validate(client,created.headers['etag']);accepted=approve(client,checked.headers['etag'])
    before=runtime.profiles.repository.get('synthetic-v1')
    (day/'sequence.log').write_text('broken new synthetic sample\n',encoding='utf-8')
    rerun=validate(client,accepted.headers['etag'])
    assert rerun.status_code==200 and not rerun.json()['report']['can_proceed']
    assert rerun.headers['etag']==accepted.headers['etag']
    assert runtime.profiles.repository.get('synthetic-v1')==before
    assert get(client).json()['validation']==accepted.json()['validation']


def test_only_first_200_physical_lines_are_reported_not_invented_as_full_line_count(running):
    client,_,day=running
    good='[2026-10-06 18:00:00] OK V1\n'
    (day/'sequence.log').write_text(good*200+'INVALID_AFTER_SAMPLE\n'*25,encoding='utf-8')
    checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200
    sequence=next(item for item in checked.json()['report']['log_types'] if item['log_type']=='sequence')
    assert sequence['total']==sequence['passed']==200
    assert checked.json()['report']['max_lines']==200
    assert all('total_lines' not in file for file in checked.json()['files'])


def test_partially_recognized_new_messages_are_explicitly_reported_before_approval(running):
    client,_,day=running
    (day/'sequence.log').write_text('[2026-10-06 18:00:00] OK V1\n'
                                   '[2026-10-06 18:00:01] FATAL : Previously unseen message\n',encoding='utf-8')
    checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200
    assert 'PARTIAL_PARSE_COVERAGE' in checked.json()['warnings']
    sequence=next(item for item in checked.json()['report']['log_types'] if item['log_type']=='sequence')
    assert sequence['verdict']=='partial' and sequence['passed']==1 and sequence['total']==2
    assert sequence['unmatched']['no_rule_matched']==1


@pytest.mark.parametrize('kind',['sequence','submodule'])
def test_required_kind_with_zero_or_failed_lines_cannot_be_approved(running,kind):
    client,_,day=running;(day/(kind+'.log')).write_text('does not match header\n',encoding='utf-8')
    checked=validate(client,create(client).headers['etag'],allow=True)
    assert checked.status_code==200 and not checked.json()['report']['can_proceed']
    assert get(client).json()['profile']['status']=='draft'
    error(approve(client,checked.headers['etag']),409,'REVALIDATION_REQUIRED')


def test_missing_required_profile_kind_is_not_approved_by_vacuous_data_can_proceed(running):
    client,_,_=running;value=profile();value['log_types']=[value['log_types'][-1]]
    checked=validate(client,create(client,value).headers['etag'],allow=True)
    assert checked.status_code==200 and checked.json()['report']['can_proceed']
    assert 'REQUIRED_LOG_TYPE_MISSING' in checked.json()['warnings']
    error(approve(client,checked.headers['etag']),409,'REVALIDATION_REQUIRED')


def dedicated_alarm_root(runtime,day):
    """The site layout: alarm logs in their own folder (-234), not in the PM day folder."""
    alarm=day.parents[1]/'alarm'/day.name;alarm.mkdir(parents=True);(day/'alarm.log').rename(alarm/'alarm.log')
    settings,tag=runtime.settings.get()
    settings.alarm_roots['EQ1']=settings.modules[0].root.model_copy(update={'path_template':str(alarm.parent/'{날짜}')})
    runtime.settings.replace(settings,tag)
    return alarm/'alarm.log'


def test_alarm_shaped_file_in_pm_folder_is_not_an_alarm_sample_without_alarm_root(running):
    # -578: 분석은 알람 경로의 파일만 알람으로 센다. 검증도 같게 해서, 통과 뒤 분석이 ALARM_UNAVAILABLE로 멈추지 않게 동의를 먼저 묻는다
    client,_,day=running;assert (day/'alarm.log').exists()
    first=validate(client,create(client).headers['etag'])
    assert first.status_code==200 and 'ALARM_UNAVAILABLE_NOT_ACCEPTED' in first.json()['warnings']
    alarm=next(item for item in first.json()['report']['log_types'] if item['log_type']=='alarm')
    assert alarm['files']==0 and alarm['verdict']=='none'
    assert all(file['log_type']!='alarm' for file in first.json()['files'])
    error(approve(client,first.headers['etag']),409,'REVALIDATION_REQUIRED')
    accepted=validate(client,first.headers['etag'],allow=True)
    assert accepted.status_code==200 and approve(client,accepted.headers['etag']).status_code==200


def test_alarm_root_files_are_the_alarm_samples(running):
    client,runtime,day=running;dedicated_alarm_root(runtime,day)
    checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200 and not any(code.startswith('ALARM_') for code in checked.json()['warnings'])
    assert [file['source_root'] for file in checked.json()['files'] if file['log_type']=='alarm']==['alarm']
    assert approve(client,checked.headers['etag']).status_code==200


def test_alarm_only_unavailable_requires_explicit_acceptance_before_approval(running):
    client,_,day=running;(day/'alarm.log').unlink()
    first=validate(client,create(client).headers['etag'])
    assert first.status_code==200 and first.json()['report']['can_proceed']
    assert 'ALARM_UNAVAILABLE_NOT_ACCEPTED' in first.json()['warnings']
    error(approve(client,first.headers['etag']),409,'REVALIDATION_REQUIRED')
    accepted=validate(client,first.headers['etag'],allow=True)
    assert accepted.status_code==200 and 'ALARM_UNAVAILABLE_ACCEPTED' in accepted.json()['warnings']
    assert approve(client,accepted.headers['etag']).status_code==200


@pytest.mark.parametrize('change',['append','replace','permission','settings','new_first_sample','remove'])
def test_approval_rechecks_sample_identity_permissions_settings_and_sample_range(running,change):
    client,runtime,day=running;checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200
    before=runtime.profiles.repository.get('synthetic-v1');path=day/'sequence.log';mode=path.stat().st_mode
    try:
        if change=='append':
            with path.open('ab') as stream:stream.write(b'new line\n')
        elif change=='replace':path.unlink();path.write_text('replaced sample\n',encoding='utf-8')
        elif change=='permission':path.chmod(0o444)
        elif change=='settings':
            settings,tag=runtime.settings.get();settings.retention_count+=1;runtime.settings.replace(settings,tag)
        elif change=='new_first_sample':(day/'unclassified-new.txt').write_text('new range member',encoding='utf-8')
        elif change=='remove':path.unlink()
        error(approve(client,checked.headers['etag']),409,'REVALIDATION_REQUIRED')
        assert runtime.profiles.repository.get('synthetic-v1')==before
    finally:
        if path.exists():path.chmod(mode)


def test_edit_clears_validation_and_name_version_source_are_immutable(running):
    client,_,_=running;checked=validate(client,create(client).headers['etag'])
    changed=profile();changed['description']='edited'
    edited=client.put('/api/profiles/draft',params={'profile_version':'synthetic-v1'},headers={'If-Match':checked.headers['etag']},json={'profile':changed})
    assert edited.status_code==200 and edited.json()['validation'] is None
    assert edited.json()['profile']['status']=='draft' and edited.headers['etag']!=checked.headers['etag']
    error(approve(client,edited.headers['etag']),409,'REVALIDATION_REQUIRED')
    changed['name']='different'
    error(client.put('/api/profiles/draft',params={'profile_version':'synthetic-v1'},headers={'If-Match':edited.headers['etag']},json={'profile':changed}),409,'RESOURCE_IN_USE')


@pytest.mark.parametrize('action',['draft','validate','approve'])
@pytest.mark.parametrize('token',[None,'old-tag','*','W/"weak"'])
def test_edit_preconditions_are_strong_and_preserve_saved_row(running,action,token):
    client,runtime,_=running;create(client);before=runtime.profiles.repository.get('synthetic-v1')
    body={'profile':profile()} if action=='draft' else {'selection':{'module_id':MODULE,'target_date':'20261006'},'allow_alarm_unavailable':False} if action=='validate' else None
    response=client.request('PUT' if action=='draft' else 'POST','/api/profiles/'+action,params={'profile_version':'synthetic-v1'},
        headers={} if token is None else {'If-Match':token},**({'json':body} if body is not None else {}))
    error(response,428 if token is None else 412,'IF_MATCH_REQUIRED' if token is None else 'EDIT_CONFLICT')
    assert runtime.profiles.repository.get('synthetic-v1')==before


def test_concurrent_editors_and_duplicate_creates_do_not_overwrite(running):
    client,_,_=running;created=create(client);tag=created.headers['etag'];barrier=threading.Barrier(2)
    def edit(number):
        value=profile();value['description']=str(number);barrier.wait(timeout=5)
        return client.put('/api/profiles/draft',params={'profile_version':'synthetic-v1'},headers={'If-Match':tag},json={'profile':value})
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(edit,(1,2)))
    assert sorted(item.status_code for item in results)==[200,412]
    winner=next(item for item in results if item.status_code==200)
    assert get(client).json()==winner.json()


def test_summary_pages_are_thin_filtered_bound_and_invalidated(running):
    client,_,_=running
    for number in range(3):assert create(client,profile('synthetic',number+1)).status_code==201
    first=client.get('/api/profiles',params={'limit':1,'status':'draft'}).json()
    token=first['page']['next_cursor']
    second=client.get('/api/profiles',params={'limit':1,'status':'draft','cursor':token}).json()
    assert second['items'][0]['version']==2 and 'profile' not in first['items'][0]
    error(client.get('/api/profiles',params={'limit':2,'status':'draft','cursor':token}),400,'INVALID_CURSOR')
    assert create(client,profile('new-profile')).status_code==201
    error(client.get('/api/profiles',params={'limit':1,'status':'draft','cursor':token}),409,'CURSOR_STALE')


def test_original_data_report_fields_are_returned_without_dropping_nested_details(running,monkeypatch):
    client,runtime,_=running
    value=json.loads((ROOT/'backend/parsing/examples/profile_report.sample.json').read_text(encoding='utf-8'))
    value['profile_version']='synthetic-v1';report=ProfileReport.model_validate(value)
    async def check(*_):return report
    monkeypatch.setattr(runtime.profiles.runner,'run',check)
    checked=validate(client,create(client).headers['etag'],allow=True)
    assert checked.status_code==200 and checked.json()['report']==report.model_dump(mode='json')
    assert get(client).json()['validation']['report']==checked.json()['report']


def test_generation_metadata_is_preserved_in_db_but_private_fields_are_not_returned(running):
    client,runtime,_=running;create(client)
    generation={'model':'synthetic-model','api_key':'PRIVATE_MARKER','raw_prompt':'PRIVATE_MARKER',
        'usage':{'input_tokens':10,'token':'PRIVATE_MARKER'},'reasons':['synthetic reason']}
    runtime.database.write(lambda unit:unit.execute('UPDATE parsing_profile SET generation_json=? WHERE profile_version=?',(json.dumps(generation),'synthetic-v1')))
    response=get(client)
    assert response.status_code==200 and 'PRIVATE_MARKER' not in response.text
    assert response.json()['generation']=={'model':'synthetic-model','usage':{'input_tokens':10},'reasons':['synthetic reason']}
    assert json.loads(runtime.profiles.repository.get('synthetic-v1')['generation_json'])==generation


def test_request_boundaries_invalid_selection_and_unknown_resource(running):
    client,_,_=running;created=create(client);tag=created.headers['etag']
    error(get(client,'missing'),404,'RESOURCE_NOT_FOUND')
    error(validate(client,tag,date='20260229'),422,'VALIDATION_ERROR')
    error(validate(client,tag,module_id='missing'),404,'RESOURCE_NOT_FOUND')
    error(client.post('/api/profiles/validate',params={'profile_version':'synthetic-v1'},headers={'If-Match':tag},json={'selection':{'module_id':MODULE,'target_date':'20261006'}}),422,'VALIDATION_ERROR')
    error(client.post('/api/profiles/approve',params={'profile_version':'synthetic-v1'},headers={'If-Match':tag},json={}),422,'VALIDATION_ERROR')
    error(client.get('/api/profiles',params={'limit':501}),422,'VALIDATION_ERROR')
    error(client.get('/api/profiles',params={'unexpected':'PRIVATE_MARKER'}),422,'VALIDATION_ERROR')
    error(client.get('/api/profiles',headers={'X-Sherlog-Session':'wrong'}),401,'SESSION_REQUIRED')


def test_data_file_timeouts_remain_in_report_and_prevent_approval(running):
    client,runtime,day=running;dedicated_alarm_root(runtime,day)
    runtime.profiles.runner.timeout_s=.001
    checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200 and not checked.json()['report']['can_proceed']
    assert all(item['failed_files'] for item in checked.json()['report']['log_types'])
    assert 'timeout' in json.dumps(checked.json()['report'])
    error(approve(client,checked.headers['etag']),409,'REVALIDATION_REQUIRED')


@pytest.mark.parametrize('change',['profile','settings','sample'])
def test_validation_discards_a_report_when_its_inputs_change(running,monkeypatch,change):
    client,runtime,day=running;created=create(client);original=runtime.profiles.runner.run
    async def race(*args):
        report=await original(*args)
        if change=='profile':
            changed=ParsingProfile.model_validate(profile()).model_copy(update={'description':'concurrent editor'})
            await runtime.profiles.repository.replace('synthetic-v1',changed,created.headers['etag'])
        elif change=='settings':
            settings,tag=runtime.settings.get();settings.retention_count+=1;runtime.settings.replace(settings,tag)
        else:
            with (day/'sequence.log').open('a',encoding='utf-8') as stream:stream.write('changed\n')
        return report
    monkeypatch.setattr(runtime.profiles.runner,'run',race)
    error(validate(client,created.headers['etag']),412 if change=='profile' else 409,
          'EDIT_CONFLICT' if change=='profile' else 'REVALIDATION_REQUIRED')
    assert get(client).json()['validation'] is None
    assert get(client).json()['profile']['status']=='draft'


def test_unavailable_dedicated_alarm_root_is_explicit_and_can_be_accepted(running):
    client,runtime,day=running
    settings,tag=runtime.settings.get()
    settings.alarm_roots['EQ1']=settings.modules[0].root.model_copy(update={'path_template':str(day.parent/'missing'/'{날짜}')})
    runtime.settings.replace(settings,tag)
    checked=validate(client,create(client).headers['etag'],allow=True)
    assert checked.status_code==200 and 'ALARM_ROOT_UNAVAILABLE' in checked.json()['warnings']
    assert 'ALARM_UNAVAILABLE_ACCEPTED' in checked.json()['warnings']
    assert approve(client,checked.headers['etag']).status_code==200


def _slow_file(**_):
    time.sleep(30)


def test_cancelling_data_coordination_reaps_its_actual_child_processes(tmp_path):
    import multiprocessing
    from parsing.models import LogFile
    from parsing.runner import FileJob,run_jobs
    baseline={child.pid for child in multiprocessing.active_children()}
    event=threading.Event()
    file=LogFile(source_root='Module1',source_file='20261006/sequence.log',log_type='sequence',date='20261006',size=0,mtime=0)
    job=FileJob(tmp_path/'sequence.log',file)
    def coordinate():return list(run_jobs([(job,{})],_slow_file,workers=1,timeout_s=30,cancel_event=event,
                                        mp_context=multiprocessing.get_context('spawn')))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(coordinate)
        deadline=time.monotonic()+5
        while not ({child.pid for child in multiprocessing.active_children()}-baseline):
            assert time.monotonic()<deadline
            time.sleep(.02)
        event.set()
        with pytest.raises(InterruptedError):future.result(timeout=7)
    assert not ({child.pid for child in multiprocessing.active_children()}-baseline)


def test_profile_runner_timeout_waits_for_cooperative_cleanup(monkeypatch):
    from api import profile_runner
    stopped=threading.Event()
    def pending(*_,cancel_event,**__):
        assert __['mp_context'].get_start_method()=='spawn'
        assert cancel_event.wait(2)
        stopped.set()
        raise InterruptedError('cancelled')
    monkeypatch.setattr(profile_runner,'check_profile',pending)
    runner=profile_runner.ProfileRunner(total_timeout=.03)
    with pytest.raises(ApiError) as failure:asyncio.run(runner.run([],ParsingProfile.model_validate(profile()),{}))
    assert failure.value.code=='QUERY_BUDGET_EXCEEDED' and stopped.is_set() and not runner.active


def test_ai_profile_requires_whole_period_trial_before_approval(running):
    client,runtime,day=running
    (day/'notes.txt').unlink();dedicated_alarm_root(runtime,day)
    proposed=profile('ai-trial')
    proposed['source']='llm'
    version='ai-trial-v1'
    runtime.database.write(lambda unit: runtime.profiles.repository.insert(
        unit,ParsingProfile.model_validate(proposed)))
    initial=get(client,version)
    quick=validate(client,initial.headers['etag'],version=version)
    assert quick.status_code==200 and quick.json()['full_trial'] is None
    error(approve(client,quick.headers['etag'],version),409,'REVALIDATION_REQUIRED')
    good='[2026-10-06 18:00:00] OK V1\n'
    # The whole period remains below 90%, although the first 200 rows all pass.
    (day/'sequence.log').write_text(good*201+'not parsed after sample\n'*30,encoding='utf-8')
    failed=client.post('/api/profiles/validate',params={'profile_version':version},
        headers={'If-Match':quick.headers['etag']},json={'selection':{'module_id':MODULE,'target_date':'20261006'},
        'allow_alarm_unavailable':False,'full':True})
    assert failed.status_code==200,failed.text
    trial=failed.json()['full_trial']
    Draft202012Validator({'$ref':'#/components/schemas/FullTrial',
        'components':CONTRACT['components']}).validate(trial)
    assert trial['checked_files']==trial['files']==3 and trial['unparsed_lines']==30
    assert not trial['can_approve'] and 'FULL_PARSE_FAILURE' in failed.json()['warnings']
    error(approve(client,failed.headers['etag'],version),409,'REVALIDATION_REQUIRED')
    (day/'sequence.log').write_text(good*202,encoding='utf-8')
    checked=client.post('/api/profiles/validate',params={'profile_version':version},
        headers={'If-Match':failed.headers['etag']},json={'selection':{'module_id':MODULE,'target_date':'20261006'},
        'allow_alarm_unavailable':False,'full':True})
    assert checked.status_code==200,checked.text
    assert checked.json()['full_trial']['can_approve']
    (day/'sequence.log').write_text(good*203,encoding='utf-8')
    error(approve(client,checked.headers['etag'],version),409,'REVALIDATION_REQUIRED')
    checked=client.post('/api/profiles/validate',params={'profile_version':version},
        headers={'If-Match':checked.headers['etag']},json={'selection':{'module_id':MODULE,'target_date':'20261006'},
        'allow_alarm_unavailable':False,'full':True})
    assert checked.status_code==200 and checked.json()['full_trial']['can_approve']
    assert approve(client,checked.headers['etag'],version).status_code==200


@pytest.mark.parametrize('status,code',[(403,'ROOT_ACCESS_DENIED'),(503,'QUERY_BUDGET_EXCEEDED')])
def test_approval_keeps_a_path_or_time_error_instead_of_asking_to_revalidate(running,monkeypatch,status,code):
    """-609: nothing changed; the folder cannot be read or the check timed out. Revalidating would not help."""
    from api.errors import ApiError
    client,runtime,day=running;dedicated_alarm_root(runtime,day)
    checked=validate(client,create(client).headers['etag'])
    assert checked.status_code==200
    async def unreadable(*args,**kwargs):raise ApiError(status,code,'접근 실패')
    monkeypatch.setattr(runtime.profiles,'_scan',unreadable)
    error(approve(client,checked.headers['etag']),status,code)
