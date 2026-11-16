"""Synthetic provenance/budget counterexamples, not an AI accuracy evaluation."""
import asyncio
import json

import pytest

from api.analysis_models import AnalysisResponse
from api.evidence_packet import fingerprint, prepare_evidence, verify_plan
from api.evidence_provider import EvidenceAnalysisProvider, EvidenceProviderConfig
from api.evidence_validation import EvidenceInvalid, targets, verify_response
from storage import encode_json
from test_analyses_api import prepared, create, finish, signal
from test_executions_api import seed, run, event
from test_incidents_api import analysis
from test_profiles_api import running, error, profile
from api.errors import ApiError

BASE = '/api/jobs/j1/incidents/i1/analyses'


def context(runtime):
    settings, _ = runtime.settings.get()
    with runtime.analyses.budget.snapshot() as u:
        return runtime.analyses.repository.context(u, 'j1', 'i1', 'selection', settings.defaults.max_evidence_lines)


def plan_for(ctx, *, counter=None, output=1200, prompt_version='test-v1', tokenizer_version='synthetic-v1', review_version='synthetic-review-v1', system_prompt='Test system.'):
    async def constant(prompt):
        return 17
    return asyncio.run(prepare_evidence(ctx, model='synthetic-test-only', prompt_version=prompt_version,
        review_version=review_version,
        tokenizer_version=tokenizer_version, system_prompt=system_prompt, max_output_tokens=output, count_tokens=counter or constant))


def reply(ctx):
    record = ctx.evidence[0].record
    value = record.event
    ref = dict(job_id=record.job_id, event_id=value.event_id)
    return AnalysisResponse.model_validate(dict(classification='core_error', selection_reason='사건 근거에 따른 분류',
        observed_facts=[dict(text='기록된 사건', evidence_refs=[ref])], suspected_points=[],
        evidence=[dict(**ref, source_root=value.source_root, source_file=value.source_file, line_no=value.line_no, ts=value.ts)],
        limitations=['합성 검증용'], next_checks=[], usage=dict(input_tokens=None, output_tokens=None), selection_evidence_refs=[ref]))


def attach_baseline(runtime, day, *, excluded=False, variant=None):
    seed(runtime, day, job='normal')
    if variant=='two_samples':seed(runtime,day,job='normal2')
    def save(u):
        first, last = run(u, 'normal-process', job='normal', start='2026-10-06T18:00:00', end='2026-10-06T18:00:00.010')
        sample = dict(job_id='normal', event_id=first, source_root='Module1', source_file='20261006/sequence.log', line_no=1, ts='2026-10-06T18:00:00')
        item = dict(key='process:duration', occurrence=1, kind='duration', unit='ms', sample_count=1,
            mean=10.0, stddev=0.0, min=10.0, max=10.0, lower=9.0, upper=11.0, sample_refs=[sample], range={'mode':'manual','lower':9.0,'upper':11.0})
        if variant=='two_samples':
            run(u,'normal-process',job='normal2',start='2026-10-06T18:00:00',end='2026-10-06T18:00:00.010')
            item.update(sample_count=2,sample_refs=[sample,dict(sample,job_id='normal2')])
        if variant=='excluded_event':
            extra,_=run(u,'excluded',job='normal')
            sample.update(event_id=extra,line_no=3,ts='2026-10-06T18:00:00.5')
        u.execute('''INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json)
            VALUES ('b1','synthetic-v1','mod-1',?,'PROC',1,?)''',
            ('other-recipe' if variant=='recipe' else 'R1',encode_json(dict(items=[item], rules_version='changed' if variant=='rules' else 'rules-demo-v1'))))
        u.execute('INSERT INTO baseline_execution VALUES (?,?,?,?,?)', ('b1','normal','normal-process',0 if excluded else 1,None))
        if variant=='excluded_event':u.execute("INSERT INTO baseline_execution VALUES ('b1','normal','excluded',0,NULL)")
        if variant=='two_samples':u.execute("INSERT INTO baseline_execution VALUES ('b1','normal2','normal-process',1,NULL)")
        u.execute("UPDATE execution SET baseline_id='b1' WHERE job_id='j1' AND execution_id='p1'")
        config=json.loads(u.scalar("SELECT config_json FROM analysis_job WHERE job_id='j1'"))
        config['baselines']=[dict(baseline_id='b1',recipe='R1',process_type='PROC')]
        u.execute("UPDATE analysis_job SET config_json=? WHERE job_id='j1'",(encode_json(config),))
    runtime.database.write(save)


def test_exact_prompt_tokenizer_and_raw_summary_excluded_partition(prepared):
    _,runtime,_=prepared
    runtime.database.write(lambda u:[u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',('j1','i1',event(u,owner='p1'),'related')) for _ in range(2)])
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    ctx=context(runtime)
    calls=[]
    async def counter(prompt):
        calls.append([v.model_dump() for v in prompt])
        body=json.loads(prompt[1].content)
        return 17 if len(body['included_summary']['event_ids'])<2 else 30000
    plan=plan_for(ctx,counter=counter)
    verify_plan(ctx,plan,1200)
    assert len(plan.packet.visible_event_ids)==1
    assert len(plan.packet.included_summary)==len(plan.packet.excluded)==1
    assert calls[-1]==[v.model_dump() for v in plan.prompt]
    assert 'SHERLOG evidence-v1' in calls[-1][0]['content']
    assert 'synthetic' not in json.dumps(json.loads(calls[-1][1]['content'])['included_summary'])


def test_mandatory_originals_fail_closed_on_line_and_full_prompt_budget(prepared):
    _,runtime,_=prepared
    runtime.database.write(lambda u:u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',('j1','i1',event(u,owner='p1'),'boundary')))
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    with pytest.raises(ApiError) as raised:plan_for(context(runtime))
    assert raised.value.code=='EVIDENCE_BUDGET_EXCEEDED'
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=100;runtime.settings.replace(settings,tag)
    async def too_many(prompt):return 28801
    with pytest.raises(ApiError) as raised:plan_for(context(runtime),counter=too_many)
    assert raised.value.status_code==413


@pytest.mark.parametrize('change', [
    lambda p:p.packet.visible_event_ids.clear(),
    lambda p:p.packet.included_raw.clear(),
    lambda p:p.packet.retrieved.append(p.packet.retrieved[0]),
    lambda p:p.packet.included_raw[0].record.event.attrs.update(forged='value'),
    lambda p:setattr(p.prompt[0],'content','No safety contract'),
    lambda p:setattr(p.prompt[1],'content','arbitrary extra source'),
])
def test_forged_packet_is_rejected_even_with_a_recomputed_fingerprint(prepared,change):
    ctx=context(prepared[1]);plan=plan_for(ctx)
    change(plan);plan.fingerprint=fingerprint(plan)
    with pytest.raises(ValueError):verify_plan(ctx,plan,1200)


def test_fingerprint_is_key_order_stable_and_versions_budget_and_event_order_matter(prepared):
    _,runtime,_=prepared
    runtime.database.write(lambda u:u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',('j1','i1',event(u,owner='p1'),'boundary')))
    ctx=context(runtime);ctx.metrics={'a':1,'b':2}
    original=plan_for(ctx)
    reordered=ctx.model_copy(deep=True);reordered.metrics={'b':2,'a':1}
    assert plan_for(reordered).fingerprint==original.fingerprint
    swapped=ctx.model_copy(deep=True);swapped.evidence.reverse()
    assert plan_for(swapped).fingerprint!=original.fingerprint
    assert plan_for(ctx,output=1201).fingerprint!=original.fingerprint
    assert plan_for(ctx,prompt_version='changed').fingerprint!=original.fingerprint
    assert plan_for(ctx,tokenizer_version='changed').fingerprint!=original.fingerprint
    assert plan_for(ctx,review_version='changed').fingerprint!=original.fingerprint
    changed=ctx.model_copy(deep=True);changed.profile_version='other-version'
    assert plan_for(changed).fingerprint!=original.fingerprint


def test_existing_but_summary_only_and_other_incident_citations_are_rejected(prepared):
    _,runtime,_=prepared
    runtime.database.write(lambda u:u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',('j1','i1',event(u,owner='p1'),'related')))
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    ctx=context(runtime);plan=plan_for(ctx);value=reply(ctx)
    summary=plan.packet.included_summary[0]
    value.evidence[0].event_id=summary.event_id
    with pytest.raises(EvidenceInvalid):verify_response(ctx,plan,value)
    value=reply(ctx);value.evidence[0].job_id='unrelated'
    with pytest.raises(EvidenceInvalid):verify_response(ctx,plan,value)


def test_equivalent_time_and_known_source_correction_preserve_authoritative_metadata(prepared):
    ctx=context(prepared[1]);plan=plan_for(ctx);value=reply(ctx)
    value.evidence[0].ts='2026-10-06T18:00:00.500000'
    value.evidence[0].source_root='wrong-model-module'
    conflicts=verify_response(ctx,plan,value)
    assert conflicts[0]['field']=='source_root'
    assert value.evidence[0].source_root=='Module1' and value.evidence[0].ts=='2026-10-06T18:00:00.5'
    value.evidence[0].ts='2026-10-06T18:00:00.500001'
    with pytest.raises(EvidenceInvalid):verify_response(ctx,plan,value)


def numeric_reply(runtime, *, kind='event_parameter'):
    runtime.database.write(lambda u:u.execute("UPDATE parsed_event SET params_json=? WHERE job_id='j1' AND event_id LIKE '%:3'",(encode_json([dict(name='pressure',value=12.5,unit='Torr')]),)))
    ctx=context(runtime);value=reply(ctx);ref=value.evidence[0]
    claim=value.observed_facts[0].model_dump()
    claim.update(text='압력12.5 Torr',measurements=[dict(kind=kind,job_id='j1',event_id=ref.event_id,parameter_index=0,value=12.5,unit='Torr')])
    value.observed_facts[0]=type(value.observed_facts[0]).model_validate(claim)
    return ctx,plan_for(ctx),value


def test_parameter_value_and_unit_are_verified_as_decimals(prepared):
    ctx,plan,value=numeric_reply(prepared[1])
    verify_response(ctx,plan,value)
    value.observed_facts[0].measurements[0].value=12.500000
    verify_response(ctx,plan,value)


@pytest.mark.parametrize('change', [
    lambda v:setattr(v.observed_facts[0].measurements[0],'value',13.0),
    lambda v:setattr(v.observed_facts[0].measurements[0],'unit','Pa'),
    lambda v:setattr(v.observed_facts[0].measurements[0],'parameter_index',99),
    lambda v:setattr(v.observed_facts[0],'text','압력13Torr'),
    lambda v:v.observed_facts[0].measurements.clear(),
])
def test_changed_or_undeclared_numeric_claims_fail(prepared,change):
    ctx,plan,value=numeric_reply(prepared[1]);change(value)
    with pytest.raises(EvidenceInvalid) as raised:verify_response(ctx,plan,value)
    assert raised.value.stage=='numbers'


def test_code_counts_duration_and_metadata_are_separate_numeric_sources(prepared):
    ctx=context(prepared[1]);plan=plan_for(ctx);value=reply(ctx)
    claim=value.observed_facts[0].model_dump()
    claim.update(text='발생 2회, 수행 0.001 ms',measurements=[
        dict(kind='incident_metric',path=['count'],value=2.0,unit=None),
        dict(kind='execution_metric',execution_id='p1',path=['duration','value_ms'],value=.001,unit='ms')])
    value.observed_facts[0]=type(value.observed_facts[0]).model_validate(claim)
    verify_response(ctx,plan,value)
    value.observed_facts[0].text='2026-10-06T18:00:00.500000 원문의 3행, Module1'
    value.observed_facts[0].measurements=[]
    verify_response(ctx,plan,value)


@pytest.mark.parametrize('field,actual,wrong', [('end_status','SUCCESS','ABORTED'),('pairing_status','paired','missing_end'),('duration_method','run_end','unavailable')])
def test_execution_state_cannot_replace_the_observed_status(prepared,field,actual,wrong):
    ctx=context(prepared[1]);plan=plan_for(ctx);value=reply(ctx)
    claim=value.observed_facts[0].model_dump()
    claim['states']=[dict(execution_id='p1',field=field,value=actual)]
    value.observed_facts[0]=type(value.observed_facts[0]).model_validate(claim)
    verify_response(ctx,plan,value)
    value.observed_facts[0].states[0].value=wrong
    with pytest.raises(EvidenceInvalid):verify_response(ctx,plan,value)


def test_only_applied_included_baseline_sample_can_be_a_raw_citation(prepared):
    _,runtime,day=prepared;attach_baseline(runtime,day)
    ctx=context(runtime);plan=plan_for(ctx);value=reply(ctx)
    sample=ctx.baseline.evidence[0].record.event
    value.evidence.append(type(value.evidence[0])(job_id='normal',event_id=sample.event_id,source_root=sample.source_root,source_file=sample.source_file,line_no=sample.line_no,ts=sample.ts))
    value.observed_facts[0].evidence_refs.append(type(value.selection_evidence_refs[0])(job_id='normal',event_id=sample.event_id))
    verify_response(ctx,plan,value)
    runtime.database.write(lambda u:u.execute("UPDATE baseline_execution SET included=0 WHERE baseline_id='b1'"))
    with pytest.raises(ApiError) as raised:context(runtime)
    assert raised.value.code=='BASELINE_SCOPE_MISMATCH'
    assert [(d.field,d.reason) for d in raised.value.details]==[('baseline.check','no_samples')]  # -608


def test_many_citations_are_shared_out_instead_of_refusing_ai_evidence(prepared,monkeypatch):
    """-608: a baseline citing more lines than the AI evidence holds keeps an even share per item; statistics stay."""
    import api.evidence_repository as repository
    _,runtime,day=prepared;attach_baseline(runtime,day,variant='two_samples')
    assert len(context(runtime).baseline.items[0].sample_refs)==2
    monkeypatch.setattr(repository,'MAX_CITATIONS',1)
    b=context(runtime).baseline
    assert len(b.items[0].sample_refs)==1 and len(b.evidence)==1
    assert (b.items[0].mean,b.items[0].sample_count)==(10.0,2)
    plan_for(context(runtime))


def test_deleted_sample_analysis_keeps_the_applied_baseline_for_ai_evidence(prepared):
    """-372: a sample analysis deleted after the warning. The applied baseline keeps its values and the other sample's
    raw lines; an AI input citing it only through the baseline does not block; with every sample gone no raw line is left."""
    client,runtime,day=prepared;attach_baseline(runtime,day,variant='two_samples')
    accepted=create(client);assert accepted.status_code==202
    done=finish(client,accepted.headers['location'])
    with runtime.database.reader() as u:
        assert u.scalar("SELECT count(*) FROM ai_analysis,json_tree(input_json) AS r WHERE r.key='job_id' AND r.value='normal'")
    refused=client.delete('/api/jobs/normal');error(refused,409,'RESOURCE_IN_USE')
    assert refused.json()['error']['details'][0]['reason']=='baseline_sample'  # not ai_evidence
    assert client.delete('/api/jobs/normal',params=dict(detach_baselines='true')).status_code==204
    ctx=context(runtime);b=ctx.baseline
    assert ([s.job_id for s in b.included_samples],b.deleted_sample_jobs)==(['normal2'],['normal'])
    assert {e.record.job_id for e in b.evidence}=={r.job_id for r in b.items[0].sample_refs}=={'normal2'}
    assert (b.items[0].mean,b.items[0].sample_count)==(10.0,2)
    assert json.loads(plan_for(ctx).prompt[1].content)['baseline']['deleted_sample_jobs']==['normal']
    assert client.get(accepted.headers['location']).json()==done  # the stored AI result still opens
    assert client.delete('/api/jobs/normal2',params=dict(detach_baselines='true')).status_code==204
    b=context(runtime).baseline
    assert (b.included_samples,b.evidence,b.items[0].sample_refs,b.deleted_sample_jobs)==([],[],[],['normal','normal2'])
    plan_for(context(runtime))


def test_baseline_statistic_is_not_a_summary_only_raw_citation(prepared):
    _,runtime,day=prepared;attach_baseline(runtime,day)
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    ctx=context(runtime);plan=plan_for(ctx);value=reply(ctx)
    value.observed_facts.append(type(value.observed_facts[0]).model_validate(dict(text='정상 평균10 ms',evidence_refs=[],
        statistic_refs=[dict(baseline_id='b1',key='process:duration',occurrence=1)],
        measurements=[dict(kind='baseline_statistic',baseline_id='b1',key='process:duration',occurrence=1,field='mean',value=10.0,unit='ms')])))
    verify_response(ctx,plan,value)
    value.observed_facts[-1].measurements[0].value=11.0
    with pytest.raises(EvidenceInvalid):verify_response(ctx,plan,value)


@pytest.mark.parametrize('change', ['profile','module','recipe','rules','frozen_choice','excluded_event'])
def test_baseline_profile_recipe_rules_choice_and_sample_scope_are_enforced(prepared,change):
    _,runtime,day=prepared;attach_baseline(runtime,day,variant=change)
    def save(u):
        if change=='profile':
            other=profile(version=2);other['status']='approved'
            u.execute('INSERT INTO parsing_profile(profile_version,profile_json) VALUES (?,?)',('synthetic-v2',encode_json(other)))
            u.execute("UPDATE analysis_job SET profile_version='synthetic-v2' WHERE job_id='normal'")
        elif change=='module':
            u.execute("UPDATE analysis_job SET module_id='other-module' WHERE job_id='normal'")
        elif change=='frozen_choice':
            c=json.loads(u.scalar("SELECT config_json FROM analysis_job WHERE job_id='j1'"));c['baselines']=[]
            u.execute("UPDATE analysis_job SET config_json=? WHERE job_id='j1'",(encode_json(c),))
    runtime.database.write(save)
    with pytest.raises(ApiError) as raised:context(runtime)
    assert raised.value.code=='BASELINE_SCOPE_MISMATCH'
    # -608: each check names itself instead of one sentence for all
    expected=dict(profile='sample_analysis',module='sample_analysis',recipe='recipe_or_type',rules='rules_version',
                  frozen_choice='not_chosen',excluded_event='citation')[change]
    assert [(d.field,d.reason) for d in raised.value.details]==[('baseline.check',expected)]
    assert raised.value.message!='적용 정상 기준과 포함 표본의 출처·호환성을 확인하세요.' and raised.value.action


class ModelAdapter:
    """A synthetic character vocabulary/model, never a production tokenizer."""
    def __init__(self):
        self.counted=[];self.sent=None;self.review_mode='supported'

    async def count_input_tokens(self,*,model,prompt):
        values=[p.model_dump() for p in prompt];self.counted.append((model,values))
        return sum(len(v['content'])+len(v['role']) for v in values)+len(model)

    async def generate(self,*,model,prompt,max_output_tokens):
        self.sent=(model,[p.model_dump() for p in prompt])
        assert self.sent==self.counted[-1]
        body=json.loads(prompt[1].content);record=body['included_raw'][0]['record'];event=record['event']
        ref=dict(job_id=record['job_id'],event_id=event['event_id'])
        return dict(classification='core_error',selection_reason='근거에 따른 분류',
            observed_facts=[dict(text='기록된 사건',evidence_refs=[ref])],suspected_points=[],
            evidence=[dict(**ref,source_root=event['source_root'],source_file=event['source_file'],line_no=event['line_no'],ts=event['ts'])],
            limitations=['합성 응답'],next_checks=[],usage=dict(input_tokens=None,output_tokens=None),selection_evidence_refs=[ref])

    async def review_claims(self,*,prompt,response,claims):
        if self.review_mode=='missing':return []
        return [dict(section=v['section'],index=v['index'],verdict='requires_review' if self.review_mode=='unsupported' else 'supported',
                     physical_cause_assertion=self.review_mode=='physical') for v in claims]


@pytest.mark.parametrize('review', ['supported','missing','unsupported','physical'])
def test_exact_transmitted_snapshot_and_explicit_semantic_gate_in_http_pipeline(prepared,review):
    client,runtime,_=prepared;model=ModelAdapter();model.review_mode=review
    runtime.analyses.provider=EvidenceAnalysisProvider(EvidenceProviderConfig(model='synthetic-vocabulary',prompt_version='test-v1',tokenizer_version='character-test-v1',review_version='synthetic-review-v1',system_prompt='PRIVATE_PROMPT_MARKER'),model)
    accepted=create(client);assert accepted.status_code==202,accepted.text
    value=finish(client,accepted.headers['location'],'completed' if review=='supported' else 'failed')
    if review=='supported':
        assert value['validation']['numbers']==value['validation']['claims']=='passed'
        assert value['response']['usage']['input_tokens'] is None
        assert 'reviews' not in value['validation']
    else:
        assert value['response'] is None and value['validation']['claims']=='failed'
    with runtime.database.reader() as u:
        snapshot=json.loads(u.scalar('SELECT input_json FROM ai_analysis'))
        stored_report=json.loads(u.scalar('SELECT validation_json FROM ai_analysis'))
    if review=='supported':assert len(stored_report['reviews'])==len(targets(AnalysisResponse.model_validate(value['response'])))
    assert [v for v in snapshot['prompt']]==model.sent[1]
    assert 'PRIVATE_PROMPT_MARKER' not in json.dumps(value)


def test_legacy_completed_response_requires_revalidation_without_overwriting_history(prepared):
    client,runtime,_=prepared
    runtime.database.write(lambda u:analysis(u,'old',validation=dict(schema='passed',citations='passed')))
    value=client.get('/api/jobs/j1/analyses/old').json()
    assert value['status']=='failed' and value['response'] is None and 'REVALIDATION_REQUIRED' in value['error_message']
    assert client.get(BASE).json()['items'][0]['status']=='failed'
    assert client.get('/api/jobs/j1/incidents/i1').json()['incident']['classification'] is None
    with runtime.database.reader() as u:assert u.scalar("SELECT status FROM ai_analysis WHERE analysis_id='old'")=='completed'


def test_an_accepted_request_keeps_its_provider_when_configuration_is_replaced(prepared):
    client,runtime,_=prepared;provider=runtime.analyses.provider;provider.generate_gate=asyncio.Event()
    accepted=create(client);assert provider.generated.wait(2)
    runtime.analyses.provider=None
    signal(client,provider.generate_gate)
    finish(client,accepted.headers['location'])
    error(create(client),503,'AI_UNAVAILABLE')


def test_review_from_a_different_version_cannot_mark_a_response_complete(prepared):
    client,runtime,_=prepared;provider=runtime.analyses.provider;provider.generate_gate=asyncio.Event()
    accepted=create(client);assert provider.generated.wait(2)
    provider.report['review_version']='different-reviewer'
    signal(client,provider.generate_gate)
    result=finish(client,accepted.headers['location'],'failed')
    assert result['validation']['claims']=='failed'


def test_changed_baseline_membership_during_generation_prevents_publication(prepared):
    client,runtime,day=prepared;attach_baseline(runtime,day)
    provider=runtime.analyses.provider;provider.generate_gate=asyncio.Event()
    accepted=create(client);assert accepted.status_code==202
    assert provider.generated.wait(2)
    runtime.database.write(lambda u:u.execute("UPDATE baseline_execution SET included=0 WHERE baseline_id='b1'"))
    signal(client,provider.generate_gate)
    result=finish(client,accepted.headers['location'],'failed')
    assert result['response'] is None and 'SOURCE_CHANGED' in result['error_message']


def test_mandatory_prompt_over_budget_is_rejected_before_creating_history(prepared):
    client,runtime,_=prepared
    class OverBudget(ModelAdapter):
        async def count_input_tokens(self,*,model,prompt):return 30000
    runtime.analyses.provider=EvidenceAnalysisProvider(EvidenceProviderConfig(model='synthetic-only',
        prompt_version='test-v1',tokenizer_version='test-only',review_version='test-review',system_prompt='test'),OverBudget())
    error(create(client),413,'EVIDENCE_BUDGET_EXCEEDED')
    assert client.get(BASE).json()['items']==[]


def test_summary_counts_keep_unparsed_events_without_inventing_a_data_event_type(prepared):
    _,runtime,_=prepared
    def save(u):
        for kind in ('info',None):
            key=event(u,owner='p1',kind=kind or 'info')
            if kind is None:
                u.execute("UPDATE parsed_event SET event_type=NULL,parse_status='unparsed',unparsed_reason='no_rule_matched' WHERE job_id='j1' AND event_id=?",(key,))
            u.execute('INSERT INTO incident_evidence VALUES (?,?,?,?)',('j1','i1',key,'related'))
    runtime.database.write(save)
    settings,tag=runtime.settings.get();settings.defaults.max_evidence_lines=1;runtime.settings.replace(settings,tag)
    ctx=context(runtime);plan=plan_for(ctx)
    counts=json.loads(plan.prompt[1].content)['included_summary']['event_counts']
    assert counts=={'info':1,'unknown':1}
    assert any(row.record.event.event_type is None for row in ctx.evidence)
