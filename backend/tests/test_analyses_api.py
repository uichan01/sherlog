"""Real HTTP/SQLite over synthetic candidates; provider here is a test adapter."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

import pytest

from api.analysis_models import AnalysisCreate
from api.evidence_packet import prepare_evidence
from api.evidence_validation import targets
from storage import encode_json
from test_profiles_api import running, error
from test_executions_api import seed, run, valid
from test_incidents_api import candidate, analysis

BASE = '/api/jobs/j1/incidents/i1/analyses'


class Provider:
    def __init__(self):
        self.calls = []
        self.plan = dict(model='synthetic-test-only', prompt_version='test-v1', input_tokens=17)
        self.prepare_gate = self.generate_gate = self.validate_gate = None
        self.generated = threading.Event()
        self.validating = threading.Event()
        self.preparing = threading.Event()
        self.failure = None
        self.change = None
        self.report = dict(schema='passed', citations='passed', numbers='passed', claims='passed', review_version='synthetic-review-v1')
        self.ignore_cancel = False

    async def prepare(self, context, **kwargs):
        self.calls.append(('prepare', context, kwargs))
        self.preparing.set()
        if self.prepare_gate is not None:
            await self.prepare_gate.wait()
        if self.failure == 'prepare':
            raise RuntimeError('PRIVATE_KEY must never escape')
        async def count_tokens(prompt):
            return self.plan['input_tokens']  # Explicit test tokenizer, never real usage.
        return await prepare_evidence(context, model=self.plan['model'], prompt_version=self.plan['prompt_version'],
            tokenizer_version='synthetic-tokenizer', system_prompt='Synthetic test configuration.',
            review_version='synthetic-review-v1',
            max_output_tokens=kwargs['max_output_tokens'], count_tokens=count_tokens)

    async def generate(self, context, plan, **kwargs):
        self.calls.append(('generate', context, plan, kwargs))
        self.generated.set()
        if self.generate_gate is not None:
            try:
                await self.generate_gate.wait()
            except asyncio.CancelledError:
                if not self.ignore_cancel:
                    raise
                await self.generate_gate.wait()
        if self.failure == 'generate':
            raise RuntimeError('PRIVATE_KEY must never escape')
        record = context.evidence[0].record
        event = record.event
        ref = dict(job_id=context.job_id, event_id=event.event_id)
        value = dict(classification=None if context.purpose == 'explanation' else 'core_error',
            selection_reason=None if context.purpose == 'explanation' else 'synthetic cited selection',
            observed_facts=[dict(text='synthetic observation', evidence_refs=[ref])], suspected_points=[],
            evidence=[dict(**ref, source_root=event.source_root, source_file=event.source_file, line_no=event.line_no, ts=event.ts)],
            limitations=['Test output; no equipment accuracy claim.'], next_checks=[],
            usage=dict(input_tokens=None, output_tokens=None), selection_evidence_refs=[] if context.purpose == 'explanation' else [ref])
        if self.change:
            self.change(value)
        return value

    async def validate(self, context, plan, response):
        self.calls.append(('validate', context, plan, response))
        self.validating.set()
        if self.validate_gate is not None:
            await self.validate_gate.wait()
        return dict(self.report, reviews=[dict(section=v['section'], index=v['index'], verdict='supported', physical_cause_assertion=False) for v in targets(response)])


@pytest.fixture
def prepared(running):
    client, runtime, day = running
    settings, tag = runtime.settings.get()
    runtime.settings.replace(settings, tag)
    seed(runtime, day)
    runtime.database.write(lambda u: run(u))
    runtime.database.write(candidate)
    provider = Provider()
    runtime.analyses.provider = provider
    try:
        yield client, runtime, day
    finally:
        for gate in (provider.prepare_gate, provider.generate_gate, provider.validate_gate):
            if gate is not None:
                client.portal.call(gate.set)


def create(client, purpose='selection'):
    return client.post(BASE, json=dict(purpose=purpose))


def test_legacy_false_does_not_disable_a_configured_provider(prepared):
    client, runtime, _ = prepared
    stored = json.loads(runtime.settings.store.path.read_text(encoding='utf-8'))
    stored['defaults']['ai_enabled'] = False
    runtime.settings.store.path.write_text(json.dumps(stored), encoding='utf-8')
    accepted = create(client)
    assert accepted.status_code == 202, accepted.text
    assert finish(client, accepted.headers['location'])['status'] == 'completed'
    assert 'ai_enabled' not in client.get('/api/settings').json()['defaults']


def finish(client, location, status='completed'):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        response = client.get(location)
        assert response.status_code == 200, response.text
        value = response.json()
        if value['status'] in ('completed', 'failed', 'cancelled'):
            assert value['status'] == status, value
            valid(response, 'Analysis')
            return value
        time.sleep(.01)
    pytest.fail('Request did not finish: ' + str(value))


def signal(client, gate):
    client.portal.call(gate.set)


def count(runtime):
    with runtime.database.reader() as u:
        return u.scalar('SELECT count(*) FROM ai_analysis')


def test_active_analysis_exposes_real_stage_progress_without_persisting_a_fake_result(prepared):
    client,runtime,_=prepared
    provider=runtime.analyses.provider
    provider.generate_gate=client.portal.call(asyncio.Event)
    accepted=create(client,'explanation')
    assert accepted.status_code==202,accepted.text
    analysis_id=accepted.json()['analysis_id']
    work=next(item for item in runtime.analyses.owned.values() if item.analysis_id==analysis_id)
    runtime.analyses._set_progress(work,'searching',35,2,5)
    current=client.get(accepted.headers['location'])
    assert current.status_code==200,current.text
    assert current.json()['progress']=={'stage':'searching','percent':35,'round':2,'total_rounds':5}
    assert current.json()['response'] is None
    signal(client,provider.generate_gate)
    finished=finish(client,accepted.headers['location'])
    assert finished['progress'] is None


def test_default_unavailable_and_empty_history_are_honest(prepared):
    client, runtime, _ = prepared
    assert not runtime.analyses.provider.calls and not count(runtime)
    runtime.analyses.provider = None
    error(create(client), 503, 'AI_UNAVAILABLE')
    assert count(runtime) == 0
    assert valid(client.get(BASE), 'AnalysisSummaryPage')['items'] == []


@pytest.mark.parametrize('purpose', ['selection', 'explanation', 'selection_and_explanation'])
def test_accept_poll_cited_success_usage_and_immutable_code_results(prepared, purpose):
    client, runtime, _ = prepared
    accepted = create(client, purpose)
    queued = valid(accepted, 'Analysis') if accepted.status_code == 200 else accepted.json()
    assert accepted.status_code == 202 and queued['status'] == 'queued'
    assert accepted.headers['cache-control'] == 'no-store'
    assert accepted.headers['location'] == '/api/jobs/j1/analyses/' + queued['analysis_id']
    value = finish(client, accepted.headers['location'])
    assert value['response']['usage'] == dict(input_tokens=None, output_tokens=None)
    assert value['model'] == 'synthetic-test-only' and value['validation']['citations'] == 'passed'
    assert not {'input', 'context', 'prompt', 'input_json'} & value.keys()
    detail = client.get('/api/jobs/j1/incidents/i1').json()
    assert detail['incident']['metrics'] == {'rule_version': 'synthetic-v1', 'count': 2}
    assert detail['incident']['classification'] == (None if purpose == 'explanation' else 'core_error')
    assert detail['evidence'][0]['record']['event']['line_no'] == value['response']['evidence'][0]['line_no']
    history = valid(client.get(BASE), 'AnalysisSummaryPage')['items'][0]
    assert history['usage'] == dict(input_tokens=None, output_tokens=None)
    assert not {'response', 'validation', 'model', 'input_json'} & history.keys()
    with runtime.database.reader() as u:
        saved = json.loads(u.scalar('SELECT input_json FROM ai_analysis'))
        assert saved['input_tokens'] == 17 and saved['max_output_tokens'] == 1200
        assert saved['context']['evidence'][0]['record']['event']['source_file'] == '20261006/sequence.log'
        assert u.scalar("SELECT status FROM analysis_job WHERE job_id='j1'") == 'completed'


@pytest.mark.parametrize('mode,status,code', [('process_index','completed','JOB_NOT_READY'), ('full','analyzing','JOB_NOT_READY')])
def test_job_admission_requires_terminal_full(prepared, mode, status, code):
    client, runtime, _ = prepared
    def change(u):
        config=json.loads(u.scalar("SELECT config_json FROM analysis_job WHERE job_id='j1'"));config['mode']=mode
        u.execute("UPDATE analysis_job SET config_json=?,status=?,finished_at=? WHERE job_id='j1'", (encode_json(config),status,None if status=='analyzing' else '2026-10-29T00:00:00Z'))
    runtime.database.write(change)
    error(create(client), 409, code)
    assert not count(runtime) and not runtime.analyses.provider.calls


def test_missing_evidence_and_cross_job_are_rejected(prepared):
    client, runtime, day = prepared
    runtime.database.write(lambda u:u.execute("DELETE FROM incident_evidence WHERE job_id='j1'"))
    error(create(client), 409, 'INCIDENT_EVIDENCE_REQUIRED')
    seed(runtime, day, job='other')
    for path in ('/api/jobs/other/incidents/i1/analyses','/api/jobs/missing/incidents/i1/analyses'):
        error(client.post(path,json={'purpose':'selection'}),404,'RESOURCE_NOT_FOUND')
        error(client.get(path),404,'RESOURCE_NOT_FOUND')
    assert not count(runtime)


@pytest.mark.parametrize('failure', ['prepare','generate'])
def test_provider_errors_are_sanitized_and_do_not_replace_past_success(prepared, failure):
    client,runtime,_=prepared
    old=finish(client,create(client).headers['location'])
    runtime.analyses.provider.failure=failure
    response=create(client)
    if failure=='prepare':
        error(response,503,'AI_UNAVAILABLE')
        assert count(runtime)==1
    else:
        failed=finish(client,response.headers['location'],'failed')
        assert failed['response'] is None and 'AI_UNAVAILABLE' in failed['error_message']
        assert 'PRIVATE_KEY' not in json.dumps(failed)
    assert 'PRIVATE_KEY' not in client.get(BASE).text
    assert client.get('/api/jobs/j1/incidents/i1').json()['incident']['classification_analysis_id']==old['analysis_id']


@pytest.mark.parametrize('prepare', [True,False])
def test_prepare_and_execution_timeouts(prepared,prepare):
    client,runtime,_=prepared;p=runtime.analyses.provider
    runtime.analyses.timeout_s=.08
    if prepare:p.prepare_gate=asyncio.Event()
    else:p.generate_gate=asyncio.Event()
    response=create(client)
    if prepare:
        error(response,504,'AI_TIMEOUT');assert not count(runtime)
    else:
        assert response.status_code==202
        value=finish(client,response.headers['location'],'failed')
        assert 'AI_TIMEOUT' in value['error_message'] and value['response'] is None


@pytest.mark.parametrize('tokens,expected', [(28800,202),(28801,413),(True,503),(-1,503)])
def test_exact_complete_prompt_budget_and_no_guessed_usage(prepared,tokens,expected):
    client,runtime,_=prepared;runtime.analyses.provider.plan['input_tokens']=tokens
    response=create(client)
    assert response.status_code==expected,response.text
    if expected==202:finish(client,response.headers['location'])
    else:assert not count(runtime)


@pytest.mark.parametrize('change', [
    lambda v:v.update(private_prompt='PRIVATE_KEY'),
    lambda v:v.update(classification=None),
    lambda v:v.update(selection_reason=' '),
    lambda v:v['evidence'][0].update(job_id='other'),
    lambda v:v['evidence'][0].update(line_no=900),
    lambda v:v['evidence'][0].update(ts='2026-10-06T00:00:00'),
    lambda v:v['observed_facts'][0]['evidence_refs'][0].update(event_id='unknown:1'),
    lambda v:v['evidence'].append(dict(v['evidence'][0])),
    lambda v:v.update(selection_evidence_refs=[]),
    lambda v:v['usage'].update(output_tokens=8001),
])
def test_invalid_schema_citations_and_selection_never_complete(prepared,change):
    client,runtime,_=prepared;runtime.analyses.provider.change=change
    response=create(client);assert response.status_code==202,response.text
    value=finish(client,response.headers['location'],'failed')
    assert value['response'] is None and 'AI_RESPONSE_INVALID' in value['error_message']
    assert client.get('/api/jobs/j1/incidents/i1').json()['incident']['classification'] is None


@pytest.mark.parametrize('field', ['schema','citations'])
def test_validator_failure_is_not_completed(prepared,field):
    client,runtime,_=prepared;runtime.analyses.provider.report[field]='failed'
    result=finish(client,create(client).headers['location'],'failed')
    assert result['validation'][field]=='failed'
    assert result['validation']['schema' if field=='citations' else 'citations']=='passed'


def test_duplicate_same_purpose_different_purpose_and_reanalysis_ids(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.generate_gate=asyncio.Event()
    first=create(client);assert first.status_code==202 and p.generated.wait(2)
    error(create(client),409,'ANALYSIS_IN_PROGRESS')
    second=create(client,'explanation');assert second.status_code==202
    signal(client,p.generate_gate)
    finish(client,first.headers['location']);finish(client,second.headers['location'])
    third=create(client);assert third.status_code==202
    assert third.json()['analysis_id']!=first.json()['analysis_id']
    finish(client,third.headers['location'])
    assert count(runtime)==3


def test_cancel_wins_before_publication_and_terminal_cancel_is_idempotent(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.validate_gate=asyncio.Event()
    first=create(client);assert p.validating.wait(2)
    stopped=client.post(first.headers['location']+'/cancel');assert stopped.status_code==202
    finish(client,first.headers['location'],'cancelled')
    signal(client,p.validate_gate)
    assert client.post(first.headers['location']+'/cancel').status_code==200
    second=create(client);value=finish(client,second.headers['location'])
    stopped=client.post(second.headers['location']+'/cancel')
    assert stopped.status_code==200 and stopped.json()==value


def test_cancelled_provider_still_owns_slot_until_it_really_stops(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.generate_gate=asyncio.Event();p.ignore_cancel=True
    first=create(client);assert p.generated.wait(2)
    assert client.post(first.headers['location']+'/cancel').status_code==202
    finish(client,first.headers['location'],'cancelled')
    error(create(client),409,'ANALYSIS_IN_PROGRESS')
    signal(client,p.generate_gate)
    client.portal.call(asyncio.sleep,.05)
    assert client.get(first.headers['location']).json()['status']=='cancelled'
    second=create(client);finish(client,second.headers['location'])


@pytest.mark.parametrize('change', ['settings','evidence'])
def test_prepare_rechecks_settings_and_evidence_before_insertion(prepared,change):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.prepare_gate=asyncio.Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(create,client);assert p.preparing.wait(2)
        if change=='settings':
            settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=99;runtime.settings.replace(settings,tag)
        else:runtime.database.write(lambda u:u.execute("UPDATE incident SET metrics_json='{}' WHERE job_id='j1'"))
        signal(client,p.prepare_gate)
        error(pending.result(timeout=3),409,'SOURCE_CHANGED')
    assert count(runtime)==0


def test_changed_code_evidence_before_completion_cannot_publish_old_result(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.validate_gate=asyncio.Event()
    accepted=create(client);assert p.validating.wait(2)
    runtime.database.write(lambda u:u.execute("UPDATE incident SET metrics_json='{}' WHERE job_id='j1'"))
    signal(client,p.validate_gate)
    failed=finish(client,accepted.headers['location'],'failed')
    assert failed['response'] is None and 'SOURCE_CHANGED' in failed['error_message']


def test_foreign_request_ids_and_history_payload_are_isolated(prepared):
    client,runtime,day=prepared
    accepted=create(client);finish(client,accepted.headers['location'])
    seed(runtime,day,job='other')
    key=accepted.json()['analysis_id']
    for suffix in ('','/cancel'):
        path='/api/jobs/other/analyses/'+key+suffix
        error(client.post(path) if suffix else client.get(path),404,'RESOURCE_NOT_FOUND')
    runtime.database.write(lambda u:u.execute("UPDATE ai_analysis SET input_json=?,validation_json=?",(encode_json({'private':'PRIVATE_KEY'*10000}),encode_json({'private':'PRIVATE_KEY'}))))
    page=valid(client.get(BASE),'AnalysisSummaryPage')
    assert 'PRIVATE_KEY' not in json.dumps(page) and len(json.dumps(page))<3000


def test_history_order_previous_stale_and_cursor_session(prepared):
    client,runtime,_=prepared
    def save(u):
        for i in range(7):analysis(u,f'a{i}',requested='2026-10-29T00:00:00.1Z' if i%2 else '2026-10-29T00:00:00.100000Z')
    runtime.database.write(save)
    first=valid(client.get(BASE,params={'limit':2}),'AnalysisSummaryPage')
    second=client.get(BASE,params={'limit':2,'cursor':first['page']['next_cursor']}).json()
    assert [r['analysis_id'] for r in first['items']]==['a6','a5']
    previous=client.get(BASE,params={'limit':2,'cursor':second['page']['previous_cursor']}).json()
    assert previous['items']==first['items']
    error(client.get(BASE,params={'limit':3,'cursor':first['page']['next_cursor']}),400,'INVALID_CURSOR')
    runtime.database.write(lambda u:analysis(u,'new',status='running'))
    error(client.get(BASE,params={'limit':2,'cursor':first['page']['next_cursor']}),409,'CURSOR_STALE')
    runtime.analyses.max_history=2
    error(client.get(BASE),503,'QUERY_BUDGET_EXCEEDED')


@pytest.mark.parametrize('query', ['?limit=0','?limit=501','?limit=1.0','?limit=1&limit=2','?unknown=1'])
def test_strict_list_input(prepared,query):
    error(prepared[0].get(BASE+query),422,'VALIDATION_ERROR')


def test_strict_create_cancel_and_authentication(prepared):
    client,_,_=prepared
    for body in ({},{'purpose':'all'},{'purpose':'selection','model':'forged'}):
        error(client.post(BASE,json=body),422,'VALIDATION_ERROR')
    error(client.post(BASE+'?model=x',json={'purpose':'selection'}),422,'VALIDATION_ERROR')
    error(client.get(BASE,headers={'X-Sherlog-Session':'wrong'}),401,'SESSION_REQUIRED')
    value=create(client);finish(client,value.headers['location'])
    error(client.post(value.headers['location']+'/cancel',json={}),422,'VALIDATION_ERROR')


def test_server_input_count_over_the_budget_does_not_fail_a_complete_reply(prepared):
    """-607: the server counts input with its own tokenizer; a reply within the reserved output is kept."""
    client,runtime,_=prepared
    runtime.analyses.provider.change=lambda v:v['usage'].update(input_tokens=29500,output_tokens=29)
    value=finish(client,create(client).headers['location'])
    assert value['response']['usage']==dict(input_tokens=29500,output_tokens=29)


def test_failed_validation_keeps_actual_usage_without_exposing_diagnostic_response(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider
    p.change=lambda v:v['usage'].update(input_tokens=17,output_tokens=29)
    p.report['citations']='failed'
    failed=finish(client,create(client).headers['location'],'failed')
    assert failed['response'] is None
    summary=client.get(BASE).json()['items'][0]
    assert summary['usage']==dict(input_tokens=17,output_tokens=29)
    with runtime.database.reader() as u:
        diagnostic=json.loads(u.scalar('SELECT response_json FROM ai_analysis'))
        assert diagnostic['classification']=='core_error'


def test_shutdown_cancels_owned_request_and_rejects_new_admissions(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.generate_gate=asyncio.Event()
    response=create(client);assert p.generated.wait(2)
    client.portal.call(runtime.analyses.close)
    value=finish(client,response.headers['location'],'cancelled')
    assert 'APP_SHUTDOWN' in value['error_message']
    assert not runtime.analyses.owned and not runtime.analyses.tasks
    error(create(client),503,'NOT_READY')


def test_restart_fails_orphan_requests_and_keeps_completed_result(prepared):
    client,runtime,_=prepared
    old=finish(client,create(client).headers['location'])
    runtime.database.write(lambda u:analysis(u,'orphan',status='running'))
    # The same recovery called by open_runtime before accepting HTTP.
    runtime.jobs.initialize()
    recovered=client.get('/api/jobs/j1/analyses/orphan')
    assert recovered.status_code==200 and recovered.json()['status']=='failed'
    assert 'PROCESS_INTERRUPTED' in recovered.json()['error_message']
    assert client.get('/api/jobs/j1/analyses/'+old['analysis_id']).json()['status']=='completed'


def test_http_cancellation_drains_accepted_commit_and_dispatches_once(prepared,monkeypatch):
    client,runtime,_=prepared
    entered,release=threading.Event(),threading.Event()
    original=runtime.analyses.repository.insert
    def block(*args):
        value=original(*args);entered.set();assert release.wait(3)
        return value
    monkeypatch.setattr(runtime.analyses.repository,'insert',block)
    future=client.portal.start_task_soon(runtime.analyses.create,'j1','i1',AnalysisCreate(purpose='selection'))
    try:
        assert entered.wait(2)
        future.cancel()
    finally:
        release.set()
    deadline=time.monotonic()+3
    while not count(runtime) and time.monotonic()<deadline:time.sleep(.01)
    with runtime.database.reader() as u:key=u.scalar('SELECT analysis_id FROM ai_analysis')
    finish(client,'/api/jobs/j1/analyses/'+key)
    assert count(runtime)==1


def test_pending_preparation_capacity_and_input_size_bound(prepared):
    client,runtime,_=prepared;p=runtime.analyses.provider;p.prepare_gate=asyncio.Event()
    runtime.analyses.max_active=1
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(create,client);assert p.preparing.wait(2)
        error(create(client,'explanation'),503,'BUSY')
        signal(client,p.prepare_gate)
        accepted=pending.result(timeout=3)
    finish(client,accepted.headers['location'])
    runtime.database.write(lambda u:u.execute('UPDATE incident SET metrics_json=?',(encode_json({'large':'x'*(1024*1024)}),)))
    error(create(client),413,'EVIDENCE_TOO_LARGE')


def test_list_size_time_and_cursor_expiry(prepared):
    client,runtime,_=prepared
    runtime.database.write(lambda u:[analysis(u,'a'+str(i)) for i in range(3)])
    token=client.get(BASE,params={'limit':1}).json()['page']['next_cursor']
    runtime.analyses.budget.ttl=0
    error(client.get(BASE,params={'limit':1,'cursor':token}),409,'CURSOR_STALE')
    runtime.analyses.budget.max_response_bytes=100
    error(client.get(BASE),503,'QUERY_BUDGET_EXCEEDED')
    runtime.analyses.budget.query_seconds=0
    error(client.get(BASE),503,'QUERY_BUDGET_EXCEEDED')


def test_evidence_line_policy_counts_unique_raw_lines_preserving_roles(prepared):
    client,runtime,_=prepared
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    runtime.database.write(lambda u:u.execute("INSERT INTO incident_evidence SELECT job_id,incident_id,event_id,'related' FROM incident_evidence WHERE job_id='j1'"))
    accepted=create(client);assert accepted.status_code==202,accepted.text
    finish(client,accepted.headers['location'])
    assert len(runtime.analyses.provider.calls[0][1].evidence)==2


@pytest.mark.parametrize('persistent', [False, True])
def test_final_write_failure_does_not_leave_infinite_running(prepared, monkeypatch, persistent):
    from storage.errors import StorageError
    client, runtime, _ = prepared
    original = runtime.analyses.repository.finish
    attempts = []
    async def unreliable(*args, **kwargs):
        attempts.append(1)
        if persistent or len(attempts) < 3:
            raise StorageError('DB_BUSY')
        return await original(*args, **kwargs)
    monkeypatch.setattr(runtime.analyses.repository, 'finish', unreliable)
    accepted = create(client)
    value = finish(client, accepted.headers['location'], 'failed' if persistent else 'completed')
    assert len(attempts) == 3
    if persistent:
        assert value['response'] is None
        assert value['error_message'].startswith('AI_STORAGE_FAILED:')
    assert not runtime.analyses.storage_failures


def test_failed_storage_state_is_visible_even_while_database_is_read_only(prepared, monkeypatch):
    from storage.errors import StorageError
    client, runtime, _ = prepared
    original_write = runtime.database.write
    async def cannot_finish(*args, **kwargs): raise StorageError('DB_DISK_FULL')
    monkeypatch.setattr(runtime.analyses.repository, 'finish', cannot_finish)
    accepted = create(client)
    until = time.monotonic() + 3
    while not runtime.analyses.storage_failures and time.monotonic() < until:
        time.sleep(.01)
    assert runtime.analyses.storage_failures
    def cannot_write(*args): raise StorageError('DB_DISK_FULL')
    monkeypatch.setattr(runtime.database, 'write', cannot_write)
    value = finish(client, accepted.headers['location'], 'failed')
    assert value['response'] is None and value['error_message'].startswith('AI_STORAGE_FAILED:')
    monkeypatch.setattr(runtime.database, 'write', original_write)
    assert finish(client, accepted.headers['location'], 'failed')['status'] == 'failed'
    assert not runtime.analyses.storage_failures
