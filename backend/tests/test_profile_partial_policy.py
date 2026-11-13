"""Actual file parsing/API approval with deterministic model responses, no live model."""
import json

import pytest

from api.proposal_provider import ProposalAttempt, ProposalOutput
from parsing.engine import parse_file
from parsing.models import ParseStatus
from parsing.profile import ParsingProfile
from parsing.profile_quality import CoverageChoice, sample_acceptable, sufficient
from test_profile_proposals import prepared, post, body
from test_profiles_api import running, MODULE


@pytest.mark.parametrize('passed,total,expected', [(90,100,True),(89,100,False),(9,10,True),
    (8,9,False),(0,0,False),(0,10,False),(901,1001,True),(900,1001,False)])
def test_exact_threshold(passed,total,expected):
    assert sufficient(total,passed) is expected


@pytest.mark.parametrize('values,chosen,reason', [
    ([90,90],90,'no_improvement'),([90,80],90,'no_improvement'),
    ([89,90,95,94],95,'no_improvement'),([90,95,100],100,'complete'),
    ([90,91,92,93,94,95],95,'repair_limit'),([80,80,85],None,None),
])
def test_best_candidate_progress_and_rollback(values,chosen,reason):
    choice=CoverageChoice()
    for index,value in enumerate(values):
        stop=choice.consider(total=100,passed=value,eligible=sufficient(100,value),
            complete=value==100,attempt=index,payload={'value':value})
        if stop:
            break
    result=choice.finish()
    assert (result['value'] if result else None)==chosen
    assert choice.reason==reason


def test_wrong_capture_and_identifier_probe_are_not_partial_success():
    result=dict(total=100,passed=99,continued=0,probe_total=1,probe_passed=1,
                issues=[dict(problems=['no_rule_matched'])])
    assert sample_acceptable(result)
    result['issues'][0]['problems']=['wrong_capture:submodule']
    assert not sample_acceptable(result)
    result['issues'][0]['problems']=['no_rule_matched']
    result['probe_passed']=0
    assert not sample_acceptable(result)


@pytest.mark.parametrize('strategy,expected_passed,repairs,reason', [
    ('same',90,1,'no_improvement'),('worse',90,1,'no_improvement'),
    ('improve',95,2,'no_improvement'),('complete',100,2,'complete'),
])
def test_full_trial_selects_best_then_validate_approve_and_preserve_raw(prepared,strategy,expected_passed,repairs,reason):
    client,runtime,day,provider=prepared
    source=day/'sequence.log'
    source.write_text('[2026-10-06 18:00:00] OK V1\n'*90+
        '[2026-10-06 18:00:01] OTHER FOO\n'*5+
        '[2026-10-06 18:00:02] NEW BAR\n'*5,encoding='utf-8')
    calls=[]
    async def repair(request,previous,*,max_output_tokens):
        calls.append(request)
        value=previous.model_dump(mode='json')
        rules=value['log_types'][0]['rules']
        if strategy=='worse':
            rules[0]['regex']='^NEVER$'
        if strategy in {'improve','complete'} and len(calls)==1:
            rules.append(dict(id='other',regex='^OTHER FOO$',template='OTHER FOO',event_type='info'))
        if strategy=='complete' and len(calls)==2:
            rules.append(dict(id='new',regex='^NEW BAR$',template='NEW BAR',event_type='info'))
        return ProposalOutput(profile_json=json.dumps(value),model='test',prompt_version='test',reasons=[],
            usage=provider.usage,attempts=[ProposalAttempt(attempt=1,phase='rules',counted_input_tokens=1000,
                usage=provider.usage,outcome='valid')])
    provider.repair=repair
    response=post(client)
    assert response.status_code==201,response.text
    record=response.json()
    assert record['profile']['status']=='draft'
    assert len(calls)==repairs
    assert record['generation']['selection']['reason']==reason
    assert record['generation']['aggregate_usage']['sequence']['input_tokens']==1000*(repairs+1)
    saved=json.loads(runtime.profiles.repository.get('candidate-v1')['generation_json'])
    assert saved['full_trial']['unparsed_lines']==100-expected_passed
    check=client.post('/api/profiles/validate',params={'profile_version':'candidate-v1'},
        headers={'If-Match':response.headers['etag']},json={'selection':{'module_id':MODULE,'target_date':'20261006'},
            'full':True,'allow_alarm_unavailable':True})  # -578: 이 사이트에는 알람 경로가 없다(PM 폴더의 alarm.log는 알람이 아님)
    assert check.status_code==200,check.text
    assert check.json()['full_trial']['can_approve'] is True
    assert ('PARTIAL_PROFILE_ACCEPTED' in check.json()['warnings'])==(expected_passed<100)
    approved=client.post('/api/profiles/approve',params={'profile_version':'candidate-v1'},
                        headers={'If-Match':check.headers['etag']})
    assert approved.status_code==200,approved.text
    parsed=ParsingProfile.model_validate(approved.json()['profile'])
    events,stats=parse_file(source,source_root='Module1',source_file='20261006/sequence.log',
        log_profile=parsed.log_types[0],profile_version=parsed.version_id,pm='Module1')
    assert len(events)==100 and stats.unparsed==100-expected_passed
    remaining=[event for event in events if event.parse_status==ParseStatus.UNPARSED]
    assert all(event.message and event.event_id and event.line_no and event.ts for event in remaining)
    assert source.read_text(encoding='utf-8').count('\n')==100


def test_below_threshold_never_saves_even_after_five_repairs(prepared):
    client,runtime,day,provider=prepared
    (day/'sequence.log').write_text('[2026-10-06 18:00:00] OK V1\n'*89+
        '[2026-10-06 18:00:01] OTHER FOO\n'*11,encoding='utf-8')
    calls=[]
    async def repair(request,previous,*,max_output_tokens):
        calls.append(request)
        return ProposalOutput(profile_json=previous.model_dump_json(),model='test',prompt_version='test',reasons=[],
            usage=provider.usage,attempts=[ProposalAttempt(attempt=1,counted_input_tokens=1000,
                usage=provider.usage,outcome='valid')])
    provider.repair=repair
    response=post(client)
    assert response.status_code==422,response.text
    assert len(calls)==5
    with runtime.database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM parsing_profile')==0


def test_bad_repair_response_preserves_measured_candidate_and_marks_usage_unknown(prepared):
    from api.proposal_provider import InvalidProposalResponse
    client,runtime,day,provider=prepared
    (day/'sequence.log').write_text('[2026-10-06 18:00:00] OK V1\n'*9+
        '[2026-10-06 18:00:01] OTHER FOO\n',encoding='utf-8')
    async def repair(*args,**kwargs):
        raise InvalidProposalResponse('Invalid repair',stage='sample')
    provider.repair=repair
    response=post(client)
    assert response.status_code==201,response.text
    generation=response.json()['generation']
    assert generation['selection']['reason']=='repair_failed'
    assert generation['selection']['attempt']==0
    assert generation['aggregate_usage']['sequence']['input_tokens'] is None


def test_unmatched_alarm_cannot_be_hidden_by_many_valid_other_rows(prepared):
    client,runtime,day,provider=prepared
    for kind in ('sequence','submodule'):
        (day/f'{kind}.log').write_text('[2026-10-06 18:00:00] OK V1\n'*100,encoding='utf-8')
    (day/'alarm.log').write_text('[2026-10-06 18:00:01] UNKNOWN\n',encoding='utf-8')
    response=post(client)
    assert response.status_code==422,response.text
    with runtime.database.reader() as reader:
        assert reader.scalar('SELECT count(*) FROM parsing_profile')==0
