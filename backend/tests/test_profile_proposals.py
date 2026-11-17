"""BE contract tests only: StubProvider is not a production AI implementation."""
import asyncio
import copy
import json
from pathlib import Path
import secrets
import sys
import threading
import time
from uuid import uuid4
from contextlib import nullcontext

from fastapi.testclient import TestClient
import pytest

from api import create_app,LocalConfig
from api.catalog_routes import connected
from api.errors import ApiError
from api.proposal_models import ProfileProposalRequest
from api.proposal_provider import ProposalOutput,ProviderUsage,ProposalAttempt
from api.settings_models import Settings
from parsing.profile import ParsingProfile
from test_profiles_api import running,profile,error,MODULE


class StubProvider:
    def __init__(self):
        self.requests=[]
        self.count=1000
        self.failure=None
        self.mutate=None
        self.usage=ProviderUsage(input_tokens=1000,output_tokens=120)

    async def count_input_tokens(self,request):
        return self.count

    async def generate(self,request,*,max_output_tokens):
        assert max_output_tokens==8000
        self.requests.append(request)
        if self.failure is not None:raise self.failure
        value=profile(request.name,request.version)
        value['source']='llm'
        value['log_types']=[kind for kind in value['log_types'] if kind['log_type']==request.sample.log_type]
        if self.mutate:self.mutate(value)
        return ProposalOutput(profile_json=json.dumps(value),model='stub-for-tests',prompt_version='test-only-v1',
                              reasons=['Synthetic contract response'],usage=self.usage)


@pytest.fixture
def prepared(running):
    client,runtime,day=running
    settings,tag=runtime.settings.get();runtime.settings.replace(settings,tag)
    provider=StubProvider();runtime.proposals.provider=provider
    return client,runtime,day,provider


def body(name='candidate',version=1):
    return {'name':name,'version':version,'samples':{'module_id':MODULE,'target_date':'20261006',
        'files':[{'source_root':'Module1','source_file':'20261006/'+kind+'.log','log_type':kind}
                 for kind in ('sequence','submodule','alarm')]}}


def post(client,value=None):
    return client.post('/api/profiles/proposals',json=body() if value is None else value)


def test_proposal_reports_completed_stages_without_estimated_llm_time(prepared):
    client, runtime, day, provider = prepared
    token = str(uuid4())
    request = body('progress-check')
    request['progress_id'] = token
    original = provider.generate

    async def delayed(*args, **kwargs):
        await asyncio.sleep(.12)
        return await original(*args, **kwargs)

    provider.generate = delayed
    result = []
    thread = threading.Thread(target=lambda: result.append(post(client, request)))
    thread.start()
    seen = []
    try:
        while thread.is_alive():
            row = client.get('/api/profiles/proposals/progress', params={'progress_id': token})
            if row.status_code == 200:
                seen.append(row.json())
            time.sleep(.02)
    finally:
        thread.join(timeout=5)
    assert result and result[0].status_code == 201, result[0].text if result else 'no result'
    assert seen and any(item['stage'] == 'generating' and item['percent'] < 100 for item in seen)
    assert all(a['percent'] <= b['percent'] for a, b in zip(seen, seen[1:]))
    done = client.get('/api/profiles/proposals/progress', params={'progress_id': token})
    assert done.status_code == 200 and done.json()['percent'] == 100
    assert done.json()['status'] == 'completed'
    assert client.get('/api/profiles/proposals/progress', params={'progress_id': str(uuid4())}).status_code == 404


def count(runtime):
    with runtime.database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM analysis_job')==0
        return reader.scalar('SELECT count(*) FROM parsing_profile')


def test_provider_receives_cross_kind_filename_context_from_selected_samples(prepared):
    client,runtime,day,provider=prepared
    result=post(client)
    assert result.status_code==201,result.text
    expected={f'20261006/{kind}.log':kind for kind in ('sequence','submodule','alarm')}
    assert len(provider.requests)==3
    assert all(request.selected_file_kinds==expected for request in provider.requests)
    assert all(request.observed_submodules==[] for request in provider.requests)


def test_a_module_without_alarm_files_still_gets_a_candidate(prepared):
    # -572: the mentor PC could register a module with no alarm folder and validate the built-in profile
    # without alarms, but AI generation demanded an Alarm sample, so it could not start at all.
    client,runtime,day,provider=prepared
    (day/'alarm.log').unlink()
    request=body('no-alarm')
    request['samples']['files']=[f for f in request['samples']['files'] if f['log_type']!='alarm']
    request['progress_id']=str(uuid4())
    result=post(client,request)
    assert result.status_code==201,result.text
    assert [r.sample.log_type for r in provider.requests]==['sequence','submodule']
    assert [kind['log_type'] for kind in result.json()['profile']['log_types']]==['sequence','submodule']
    with runtime.database.reader() as reader:
        generation=json.loads(reader.scalar('SELECT generation_json FROM parsing_profile WHERE profile_version=?',
                                            (result.json()['profile_version'],)))
    assert set(generation['policy']['counted_input_tokens'])==set(generation['aggregate_usage'])=={'sequence','submodule'}
    done=client.get('/api/profiles/proposals/progress',params={'progress_id':request['progress_id']}).json()
    assert (done['status'],done['completed_kinds'],done['total_kinds'])==('completed',2,2)


@pytest.mark.parametrize('daily_file,denied', [
    (False, False), (True, False),
    pytest.param(True, True, marks=pytest.mark.skipif(sys.platform != 'win32', reason='requires Windows ACLs')),
])
def test_catalog_alarm_references_are_accepted_unchanged_by_proposal(prepared, tmp_path, daily_file, denied):
    from api.settings_models import RootConfig
    client, runtime, day, provider = prepared
    alarm_root = tmp_path / 'separate-equipment-alarm'
    alarm_day = alarm_root / '20261006'
    alarm_day.mkdir(parents=True)
    (day / 'alarm.log').rename(alarm_root / '20261006.log' if daily_file else alarm_day / 'alarm.log')
    settings, tag = runtime.settings.get()
    settings.alarm_roots['EQ1'] = RootConfig(
        path_template=str(alarm_root / ('{날짜}.log' if daily_file else '{날짜}')),
        source_type='SYNTHETIC', masking_scope='synthetic')
    runtime.settings.replace(settings, tag)
    if daily_file:
        def date_pattern(candidate):
            for kind in candidate['log_types']:
                if kind['log_type'] == 'alarm':
                    kind['file_patterns'] = [r'^\d{8}\.log$']
        provider.mutate = date_pattern
    response = client.get('/api/modules/files', params={
        'module_id': MODULE, 'target_date': '20261006', 'source': 'alarm'})
    assert response.status_code == 200, response.text
    selected = response.json()['items']
    assert len(selected) == 1 and selected[0]['source_root'] == 'alarm'
    value = body()
    value['samples']['files'][-1] = {
        'source_root': selected[0]['source_root'], 'source_file': selected[0]['source_file'], 'log_type': 'alarm'}
    from test_job_failure_integration import deny_read_data
    with deny_read_data(alarm_root / '20261006.log') if denied else nullcontext():
        if denied:
            assert client.get('/api/modules/files', params={
                'module_id': MODULE, 'target_date': '20261006', 'source': 'alarm'}).status_code == 200
        result = post(client, value)
    if denied:
        error(result, 403, 'ROOT_ACCESS_DENIED')
        assert not provider.requests and count(runtime) == 0
        return
    assert result.status_code == 201, result.text
    record = result.json()
    assert record['profile']['status'] == 'validated' and record['validation']['full_trial']['can_approve']  # -611
    approved = client.post('/api/profiles/approve', params={'profile_version': record['profile_version']},
                           headers={'If-Match': result.headers['etag']})
    assert approved.status_code == 200, approved.text  # -611: no second check before approval
    assert [request.sample.log_type for request in provider.requests] == ['sequence', 'submodule', 'alarm']
    assert record['generation']['samples']['alarm']['validation']['total'] == 1
    refs = record['generation']['sample_refs']
    assert any(ref['source_root'] == selected[0]['source_root'] and ref['source_file'] == selected[0]['source_file']
               and ref['line_no'] == 1 for ref in refs)
    assert count(runtime) == 1


def test_selected_samples_generate_one_new_unapproved_draft_with_real_usage_metadata(prepared):
    client,runtime,day,provider=prepared
    result=post(client)
    assert result.status_code==201,result.text
    record=result.json();assert record['profile_version']=='candidate-v1'
    # -611: stored with the full-period check the proposal already ran. This day has no readable alarm and a notes.txt,
    # so it stays a draft with those warnings, exactly as validateProfile(full=true) leaves it (checked below).
    assert record['profile']['status']=='draft' and record['profile']['source']=='llm' and count(runtime)==1
    stored=record['validation'];assert stored['selection']=={'module_id':MODULE,'target_date':'20261006'}
    assert stored['full_trial']['can_approve'] and stored['allow_alarm_unavailable'] is False
    assert stored['warnings']==['ALARM_UNAVAILABLE_NOT_ACCEPTED','UNKNOWN_FILES']
    assert client.get(result.headers['location']).headers['etag']==result.headers['etag']
    assert result.headers['cache-control']=='no-store'
    assert [r.sample.log_type for r in provider.requests]==['sequence','submodule','alarm']
    generation=record['generation'];assert generation['usage']['sequence']=={'input_tokens':1000,'output_tokens':120}
    assert generation['policy']['context_tokens']==30000 and generation['policy']['validation_max_lines']==200
    assert generation['sample_refs'][0]['source_root']=='Module1'
    assert all(ref['line_no']==1 for ref in generation['sample_refs'])
    again=client.post('/api/profiles/validate',params={'profile_version':'candidate-v1'},headers={'If-Match':result.headers['etag']},
                      json={'selection':stored['selection'],'allow_alarm_unavailable':False,'full':True}).json()
    def same(v):  # -614: parse timings (`*_ms`) differ run to run; everything else must match
        clean=lambda x:({k:clean(y) for k,y in x.items() if not k.endswith('_ms')} if isinstance(x,dict) else
                        [clean(y) for y in x] if isinstance(x,list) else x)
        return clean({k:v[k] for k in ('report','selection','warnings','roots','files','allow_alarm_unavailable','full_trial')})
    assert same(again)==same(stored)  # what validateProfile(full=true) computes now
    assert generation['samples']['sequence']['validation']['total']==1
    assert 'OK V1' not in json.dumps(generation)
    assert str(day) not in json.dumps([r.model_dump(mode='json') for r in provider.requests])
    saved=json.loads(runtime.profiles.repository.get('candidate-v1')['validation_json'])
    assert saved['_approval']['format']==2  # -611: a full-period stamp, as validateProfile(full=true) writes


def test_full_period_failure_line_is_sent_to_ai_and_repaired_before_saving(prepared):
    client,runtime,day,provider=prepared
    (day/'sequence_2.log').write_text('[2026-10-06 18:00:00] OTHER FOO\n',encoding='utf-8')

    def file_pattern(value):
        for kind in value['log_types']:
            if kind['log_type']=='sequence':
                kind['file_patterns']=[r'^sequence(?:_\d+)?\.log$']
    provider.mutate=file_pattern
    repaired=[]
    async def repairing(request, previous, *, max_output_tokens):
        repaired.append((request,previous.model_copy(deep=True)))
        assert request.sample.log_type=='sequence'
        value=previous.model_dump(mode='json')
        value['log_types'][0]['rules'].append({'id':'other','regex':r'^OTHER FOO$',
            'template':'OTHER FOO','event_type':'info'})
        return ProposalOutput(profile_json=json.dumps(value),model='stub-for-tests',prompt_version='test-only-repair',
            reasons=['Scoped synthetic repair'],usage=provider.usage,
            attempts=[ProposalAttempt(attempt=1,phase='rules',counted_input_tokens=1000,
                usage=provider.usage,outcome='valid')])
    provider.repair=repairing
    result=post(client)
    assert result.status_code==201,result.text
    generation=json.loads(runtime.profiles.repository.get('candidate-v1')['generation_json'])
    assert generation['full_trial_repairs']==1
    assert generation['full_trial']['can_approve'] is True
    assert len(provider.requests)==3 and len(repaired)==1
    retries=[repaired[0][0]]
    assert any(line.source_file=='20261006/sequence_2.log' and line.line_no==1
               and 'OTHER FOO' in line.text for line in retries[0].sample.lines)
    assert 'Full-period trial failed' in retries[0].instructions
    assert all(rule.id!='other' for rule in repaired[0][1].log_types[0].rules)
    assert [rule.id for rule in repaired[0][1].log_types[0].rules]==[
        rule['id'] for rule in profile('candidate',1)['log_types'][0]['rules']]
    assert generation['full_trial_attempts'][0]['unparsed_lines']==1
    assert generation['full_trial_attempts'][0]['failure_event_ids']['unparsed']==['Module1/20261006/sequence_2.log:1']


def test_repeated_full_trial_failure_records_each_round_without_regenerating_passed_kinds(prepared):
    client,runtime,day,provider=prepared
    (day/'sequence_2.log').write_text('[2026-10-06 18:00:00] OTHER FOO\n',encoding='utf-8')
    def file_pattern(value):
        for kind in value['log_types']:
            if kind['log_type']=='sequence':
                kind['file_patterns']=[r'^sequence(?:_\d+)?\.log$']
    provider.mutate=file_pattern
    repairs=[]
    async def unchanged(request,previous,*,max_output_tokens):
        repairs.append(request)
        return ProposalOutput(profile_json=previous.model_dump_json(),model='stub-for-tests',
            prompt_version='test-only-repair',reasons=['Still failing'],usage=provider.usage,
            attempts=[ProposalAttempt(attempt=1,phase='rules',counted_input_tokens=1000,
                usage=provider.usage,outcome='valid')])
    provider.repair=unchanged
    response=post(client)
    assert response.status_code==422 and response.json()['error']['code']=='UNSUPPORTED_PROFILE'
    diagnostic=runtime.profiles.database.settings.result_directory/'profile-failures'/(
        response.json()['error']['request_id']+'.json')
    saved=json.loads(diagnostic.read_text(encoding='utf-8'))
    attempts=saved['full_trial_attempts']
    assert len(attempts)==6 and len(repairs)==5 and len(provider.requests)==3
    assert [item['unparsed_lines'] for item in attempts]==[1]*6
    assert [item['failure_event_ids']['unparsed'] for item in attempts]==[
        ['Module1/20261006/sequence_2.log:1']]*6
    assert len({item['failure_fingerprints']['unparsed'] for item in attempts})==1
    assert 'OTHER FOO' not in diagnostic.read_text(encoding='utf-8')


def test_unclassified_full_period_file_stops_before_repeating_unsafe_kind_guess(prepared):
    client,runtime,day,provider=prepared
    (day/'novel_2.log').write_text('[2026-10-06 18:00:00] UNKNOWN FORM\n',encoding='utf-8')
    result=post(client)
    assert result.status_code==422
    assert result.json()['error']['details']==[
        dict(field='generation.stage',reason='full_trial_file'),
        dict(field='generation.log_type',reason='unknown_log_type')]
    diagnostic=runtime.profiles.database.settings.result_directory/'profile-failures'/(
        result.json()['error']['request_id']+'.json')
    attempts=json.loads(diagnostic.read_text(encoding='utf-8'))['full_trial_attempts']
    assert len(attempts)==1
    assert attempts[0]['failed_files']=={'20261006/novel_2.log':'unknown_log_type'}
    assert len(provider.requests)==3


def test_missing_provider_rejects_but_configured_provider_needs_no_ai_switch(prepared):
    client,runtime,_,provider=prepared;runtime.proposals.provider=None
    error(post(client),503,'AI_UNAVAILABLE');assert count(runtime)==0
    runtime.proposals.provider=provider
    stored=json.loads(runtime.settings.store.path.read_text(encoding='utf-8'))
    stored['defaults']['ai_enabled']=False
    runtime.settings.store.path.write_text(json.dumps(stored),encoding='utf-8')
    response=post(client);assert response.status_code==201,response.text
    assert provider.requests and count(runtime)==1


def test_provider_is_injected_at_app_construction(tmp_path):
    config=LocalConfig(session_token=secrets.token_urlsafe(32),result_directory=tmp_path)
    provider=StubProvider()
    with TestClient(create_app(config,proposal_provider=provider)) as client:
        assert client.app.state.runtime.proposals.provider is provider


@pytest.mark.parametrize('change',['missing-kind','duplicate','other-root','absolute','parent','backslash','other-date',
    'date','unknown','version-string','version-bool','extra','too-many','instructions'])
def test_invalid_or_foreign_selections_never_reach_provider(prepared,change):
    client,runtime,_,provider=prepared;value=body()
    files=value['samples']['files']
    if change=='missing-kind':del files[1]  # Submodule (-572: only Alarm is optional)
    elif change=='duplicate':files.append(copy.deepcopy(files[0]))
    elif change=='other-root':files[0]['source_root']='OTHER_PM'
    elif change=='absolute':files[0]['source_file']='C:/PRIVATE_MARKER/secret.log'
    elif change=='parent':files[0]['source_file']='20261006/../PRIVATE_MARKER'
    elif change=='backslash':files[0]['source_file']='20261006\\PRIVATE_MARKER'
    elif change=='other-date':files[0]['source_file']='20261007/sequence.log'
    elif change=='date':value['samples']['target_date']='20260229'
    elif change=='unknown':value['samples']['module_id']='missing'
    elif change=='version-string':value['version']='1'
    elif change=='version-bool':value['version']=True
    elif change=='extra':value['api_key']='PRIVATE_MARKER'
    elif change=='too-many':files.extend([{**files[0], 'source_file':f'20261006/extra{i}.log'} for i in range(498)])
    elif change=='instructions':value['instructions']='x'*2001
    response=post(client,value)
    assert response.status_code==(404 if change in ('other-date','unknown') else 422),response.text
    assert 'PRIVATE_MARKER' not in response.text and count(runtime)==0 and not provider.requests


@pytest.mark.parametrize('failure',[RuntimeError('PRIVATE_MARKER'),ApiError(503,'PRIVATE_MARKER','PRIVATE_MARKER'),TimeoutError('PRIVATE_MARKER')])
def test_provider_failure_is_safe_and_creates_no_job_or_profile(prepared,failure):
    client,runtime,_,provider=prepared;provider.failure=failure
    error(post(client),504 if isinstance(failure,TimeoutError) else 503,'AI_TIMEOUT' if isinstance(failure,TimeoutError) else 'AI_UNAVAILABLE')
    assert count(runtime)==0


@pytest.mark.parametrize('counted',[22001,None,True,-1])
def test_exact_complete_input_plus_reserved_output_is_enforced(prepared,counted):
    client,runtime,_,provider=prepared;provider.count=counted
    error(post(client),422 if counted==22001 else 503,'TOKEN_BUDGET_EXCEEDED' if counted==22001 else 'AI_UNAVAILABLE')
    assert not provider.requests and count(runtime)==0


def test_groups_over_the_input_budget_report_the_budget_not_a_missing_tokenizer(prepared):
    """-563: fit_model_examples raises ProposalBudgetExceeded while counting; that is a sample-size limit."""
    from api.proposal_provider import ProposalBudgetExceeded
    client,runtime,_,provider=prepared
    async def over(request):raise ProposalBudgetExceeded('one row per group is over budget')
    provider.count_input_tokens=over
    response=post(client);error(response,422,'TOKEN_BUDGET_EXCEEDED')
    failure = response.json()['error']
    assert '18,000' in failure['message']
    assert {'field': 'generation.stage', 'reason': 'preparing_input'} in failure['details']
    assert {'field': 'ai.reason', 'reason': 'TOKEN_BUDGET_EXCEEDED'} in failure['details']
    assert not provider.requests and count(runtime)==0


@pytest.mark.parametrize('change',['status','source','name','version','kind','regex','filename','parse','extra','json','usage'])
def test_bad_candidate_is_not_stored(prepared,change,monkeypatch):
    client,runtime,_,provider=prepared
    def mutate(value):
        if change=='status':value['status']='approved'
        elif change=='source':value['source']='manual'
        elif change=='name':value['name']='other'
        elif change=='version':value['version']=2
        elif change=='kind':value['log_types'][0]['log_type']='other'
        elif change=='regex':value['log_types'][0]['rules'][0]['regex']='('
        elif change=='filename':value['log_types'][0]['file_patterns']=['^never-match$']
        elif change=='parse':value['log_types'][0]['rules'][0]['regex']='^never-match$'
        elif change=='extra':value['raw_prompt']='PRIVATE_MARKER'
    provider.mutate=mutate
    if change=='json':
        async def invalid(*_,**__):return {'profile_json':'PRIVATE_MARKER','model':'stub','prompt_version':'v1','reasons':[]}
        monkeypatch.setattr(provider,'generate',invalid)
    if change=='usage':provider.usage=ProviderUsage(input_tokens=22000,output_tokens=8001)
    error(post(client),422,'UNSUPPORTED_PROFILE');assert count(runtime)==0


def test_missing_usage_is_null_and_not_replaced_with_sample_estimates(prepared):
    client,runtime,_,provider=prepared;provider.usage=None
    result=post(client);assert result.status_code==201,result.text
    assert result.json()['generation']['usage']==dict.fromkeys(('sequence','submodule','alarm'))


def test_existing_version_is_not_overwritten_or_sent_to_provider(prepared):
    client,runtime,_,provider=prepared
    client.post('/api/profiles',json={'profile':profile('candidate')})
    before=runtime.profiles.repository.get('candidate-v1')
    error(post(client),409,'RESOURCE_IN_USE')
    assert runtime.profiles.repository.get('candidate-v1')==before and not provider.requests


@pytest.mark.parametrize('change',['append','settings','competing-create'])
def test_inputs_changed_during_generation_cannot_publish_stale_or_overwrite_a_winner(prepared,monkeypatch,change):
    client,runtime,day,provider=prepared;original=provider.generate
    async def race(request,**kwargs):
        result=await original(request,**kwargs)
        if len(provider.requests)==1:
            if change=='append':
                with (day/'sequence.log').open('a',encoding='utf-8') as stream:stream.write('changed\n')
            elif change=='settings':
                settings,tag=runtime.settings.get();settings.retention_count+=1;runtime.settings.replace(settings,tag)
            else:await runtime.profiles.repository.create(ParsingProfile.model_validate(profile('candidate')))
        return result
    monkeypatch.setattr(provider,'generate',race)
    error(post(client),409,'RESOURCE_IN_USE' if change=='competing-create' else 'SOURCE_CHANGED')
    assert count(runtime)==(1 if change=='competing-create' else 0)
    if change=='competing-create':assert runtime.profiles.repository.get('candidate-v1')['generation_json']=='{}'


def test_sampler_masks_known_lot_and_wafer_values_before_provider(prepared):
    client,_,day,provider=prepared
    private='LOT_PRIVATE_123';wafer='WAFER_SECRET_456'
    (day/'sequence.log').write_text(f'[2026-10-06 18:00:00] Run PROCESS [(@RMS@)]{private}_PJ7@PROC\n[2026-10-06 18:00:01] wafer id : {wafer}\n',encoding='utf-8')
    # The stub cannot parse this SEMES-shaped sample: the request must fail, but
    # its already sampled provider inputs still demonstrate the DATA boundary.
    assert post(client).status_code==422
    serialized=json.dumps([r.model_dump(mode='json') for r in provider.requests])
    assert private not in serialized and wafer not in serialized
    assert provider.requests[0].sample.block or provider.requests[0].sample.lines


@pytest.mark.parametrize('size',['file','line'])
def test_sampling_budget_rejects_oversize_files_and_lines_without_provider(prepared,size):
    client,runtime,day,provider=prepared
    (day/'sequence.log').write_bytes(b'x'*(4*1024*1024+1 if size=='file' else 128*1024+1))
    error(post(client),503,'QUERY_BUDGET_EXCEEDED');assert not provider.requests and count(runtime)==0


def test_query_body_and_session_boundaries(prepared):
    client,runtime,_,provider=prepared
    error(client.post('/api/profiles/proposals?profile_version=PRIVATE_MARKER',json=body()),422,'VALIDATION_ERROR')
    error(client.post('/api/profiles/proposals',json=body(),headers={'X-Sherlog-Session':'bad'}),401,'SESSION_REQUIRED')
    assert not provider.requests and count(runtime)==0


def test_dedicated_alarm_root_is_used_and_original_profile_id_is_kept(prepared):
    client,runtime,day,_=prepared
    alarm=day.parent.parent/'alarm'/'20261006';alarm.mkdir(parents=True)
    (alarm/'alarm.log').write_bytes((day/'alarm.log').read_bytes())
    settings,tag=runtime.settings.get()
    settings.alarm_roots['EQ1']=settings.modules[0].root.model_copy(update={'path_template':str(alarm.parent/'{날짜}')})
    runtime.settings.replace(settings,tag)
    value=body('한글/AI:후보',3);value['samples']['files'][-1]['source_root']='alarm'
    result=post(client,value)
    assert result.status_code==201,result.text
    assert result.json()['profile_version']=='한글/AI:후보-v3'
    assert client.get(result.headers['location']).status_code==200
    assert any(ref['source_root']=='alarm' for ref in result.json()['generation']['sample_refs'])


def test_empty_required_sample_never_reaches_provider(prepared):
    client,runtime,day,provider=prepared;(day/'submodule.log').write_bytes(b'')
    error(post(client),422,'UNSUPPORTED_PROFILE');assert count(runtime)==0 and not provider.requests


def test_changed_file_between_selection_and_sampling_is_discarded(prepared,monkeypatch):
    client,runtime,day,provider=prepared;original=runtime.proposals.sampler.run
    async def change(payload,**kwargs):
        with (day/'sequence.log').open('a',encoding='utf-8') as stream:stream.write('changed\n')
        return await original(payload,**kwargs)
    monkeypatch.setattr(runtime.proposals.sampler,'run',change)
    error(post(client),409,'SOURCE_CHANGED');assert count(runtime)==0 and not provider.requests


def test_sampling_timeout_reaps_process_and_keeps_database_unchanged(prepared):
    client,runtime,_,provider=prepared;runtime.proposals.sampler.timeout=.001
    error(post(client),503,'QUERY_BUDGET_EXCEEDED')
    assert not runtime.proposals.sampler.children and not provider.requests and count(runtime)==0


def test_cancelled_provider_task_is_a_safe_upstream_failure(prepared,monkeypatch):
    client,runtime,_,provider=prepared
    async def cancel(*_,**__):raise asyncio.CancelledError()
    monkeypatch.setattr(provider,'generate',cancel)
    error(post(client),503,'AI_UNAVAILABLE');assert count(runtime)==0


def test_failure_after_insert_rolls_back_profile_and_generation_together(prepared,monkeypatch):
    client,runtime,_,_=prepared;original=runtime.profiles.repository.insert
    def fail(*args):
        original(*args)
        raise ApiError(503,'BUSY','저장 실패 주입')
    monkeypatch.setattr(runtime.profiles.repository,'insert',fail)
    error(post(client),503,'BUSY');assert count(runtime)==0


def test_timeout_fences_a_provider_which_returns_late_and_keeps_slot_busy_until_cleanup(prepared,monkeypatch):
    _,runtime,_,provider=prepared
    async def scenario():
        entered=asyncio.Event();release=asyncio.Event();original=provider.generate
        async def late(request,**kwargs):
            entered.set()
            try:await asyncio.Event().wait()
            except asyncio.CancelledError:await release.wait()
            return await original(request,**kwargs)
        monkeypatch.setattr(provider,'generate',late)
        original_invoke=runtime.proposals._invoke
        async def provider_deadline(operation,deadline):
            # Exercise the late-provider fence without timing catalog/subprocess
            # preparation against an arbitrary three-second CI startup budget.
            if getattr(operation,'cr_code',None) is late.__code__:
                deadline=asyncio.get_running_loop().time()+.1
            return await original_invoke(operation,deadline)
        monkeypatch.setattr(runtime.proposals,'_invoke',provider_deadline)
        operation=asyncio.create_task(runtime.proposals.propose(ProfileProposalRequest.model_validate(body())))
        try:
            await asyncio.wait_for(entered.wait(),30)
            with pytest.raises(ApiError) as failed:await asyncio.wait_for(operation,5)
            assert failed.value.code=='AI_TIMEOUT' and count(runtime)==0
            with pytest.raises(ApiError) as busy:await runtime.proposals.propose(ProfileProposalRequest.model_validate(body('new')))
            assert busy.value.code=='BUSY'
            pending=tuple(runtime.proposals.provider_tasks);release.set()
            await asyncio.wait_for(asyncio.gather(*pending),5)
            await asyncio.sleep(0)
            assert count(runtime)==0 and not runtime.proposals.provider_tasks
        finally:
            release.set()
            if not operation.done():operation.cancel()
            await asyncio.wait_for(asyncio.gather(operation,*tuple(runtime.proposals.provider_tasks),return_exceptions=True),5)
    asyncio.run(scenario())


def test_disconnect_and_shutdown_cancel_proposal_without_creating_rows(prepared,monkeypatch):
    _,runtime,_,provider=prepared
    async def scenario():
        entered=asyncio.Event();stopped=asyncio.Event()
        async def pending(*_,**__):
            entered.set()
            try:await asyncio.Event().wait()
            finally:stopped.set()
        monkeypatch.setattr(provider,'generate',pending)
        class Disconnected:
            async def is_disconnected(self):return entered.is_set()
        with pytest.raises(ApiError) as failed:
            await connected(Disconnected(),runtime.proposals.propose(ProfileProposalRequest.model_validate(body())))
        assert failed.value.code=='REQUEST_CANCELLED'
        await asyncio.wait_for(stopped.wait(),2)
        await runtime.proposals.close()
        assert not runtime.proposals.provider_tasks and not runtime.proposals.sampler.children and count(runtime)==0
    asyncio.run(scenario())


def test_shutdown_waits_for_async_provider_cleanup_without_double_cancellation(prepared,monkeypatch):
    _,runtime,_,provider=prepared
    async def scenario():
        entered=asyncio.Event();stopped=asyncio.Event()
        async def pending(*_,**__):
            entered.set()
            try:await asyncio.Event().wait()
            finally:
                await asyncio.sleep(.02)
                stopped.set()
        monkeypatch.setattr(provider,'generate',pending)
        task=asyncio.create_task(runtime.proposals.propose(ProfileProposalRequest.model_validate(body())))
        await asyncio.wait_for(entered.wait(),10)
        await runtime.proposals.close()
        assert task.cancelled() and stopped.is_set() and count(runtime)==0
        assert not runtime.proposals.provider_tasks and not runtime.proposals.sampler.children
    asyncio.run(scenario())


def test_empty_required_sample_is_reported_before_any_ai_call(prepared):
    """-609: an empty selected file is a sample problem, not an AI candidate or log-path problem."""
    client,runtime,day,provider=prepared
    (day/'sequence.log').write_bytes(b'')
    response=post(client);error(response,422,'UNSUPPORTED_PROFILE')
    failure=response.json()['error']
    assert {'field':'generation.stage','reason':'reading_samples'} in failure['details'] and '빈 파일' in failure['message']
    assert not provider.requests and count(runtime)==0


def test_long_sample_line_names_the_sample_limit_not_the_file_list(prepared):
    """-609: a line over 128 KiB is a sample read limit; '찾은 파일 목록이 한도보다 큽니다' was wrong."""
    client,runtime,day,provider=prepared
    (day/'sequence.log').write_bytes(b'x'*(128*1024+1))
    response=post(client);error(response,503,'QUERY_BUDGET_EXCEEDED')
    failure=response.json()['error']
    assert {'field':'budget','reason':'sample_read_budget'} in failure['details'] and '파일 목록' not in failure['message']


def test_rule_check_runner_failure_is_named_in_our_words(prepared):
    """-609: the provider's rule-check runner timed out; its own error object (and text) is never passed on."""
    client,runtime,_,provider=prepared;provider.failure=ApiError(503,'QUERY_BUDGET_EXCEEDED','PRIVATE_MARKER')
    response=post(client);error(response,503,'QUERY_BUDGET_EXCEEDED')
    assert 'AI 후보 규칙' in response.json()['error']['message'] and count(runtime)==0
