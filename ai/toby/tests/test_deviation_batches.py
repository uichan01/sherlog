"""Large incidents keep computed facts and isolate supplementary failures."""
from copy import deepcopy
import json
import time
from unittest.mock import patch

import pytest

from ai.toby.deviation_batches import prepare, complete, fit_primary
from ai.toby.failures import TobyFailure
from ai.toby.incident_analyzer import _REQUEST_DEADLINE, _TOKEN_COUNTER
from ai.toby.log_pipeline import connect, ingest
from ai.toby.normal_baseline import load
from ai.toby.parallel_evidence_tools import InvestigationToolsV3
from ai.toby.parameter_history import deviation_episodes, series_identity
from ai.toby.selected_observation import build_observation
from ai.toby.tests.test_selected_observation import incident, explanation


@pytest.fixture
def dataset(tmp_path):
    lines = ['[FNC_PROC] ===> Run PROCESS mode A.rcp.',
             *[f'Value = {i} C channel_id=x' for i in range(1, 610)],
             '[FNC_PROC] ===> End mode [SUCCESS]']
    (tmp_path/'run.log').write_text('\n'.join(
        f'[2026/11/09 10:{n//60:02}:{n%60:02}.000][PM] ( 42-I-source.cpp ) {line}'
        for n,line in enumerate(lines)),encoding='utf-8')
    db = connect(tmp_path/'test.sqlite')
    ingest(db,tmp_path)
    try:
        yield db
    finally:
        db.close()


def many(count=30):
    value=incident('parameter_out_of_range')
    value['selected_rule_observation']['items'] = [dict(item_key=f'param:sensor-{n}',
        occurrence=1,value=110,lower=98,upper=102,mean=100,unit='C',readings=1,
        evidence_event_ids=[n+2]) for n in range(count)]
    return value


def setup(db,count=30):
    plan=prepare(db,many(count))
    tools=InvestigationToolsV3(db,plan['incident'],load(None))
    ids=[1,*[m['evidence_event_ids'][0] for m in plan['incident']['selected_rule_observation']['items']]]
    result=dict(status='VALID_CITATIONS',sources=[dict(event_id=i) for i in ids],
        final_input_raw_event_ids=ids,answer=dict(primary_event_id=1,
            selected_observation_explanations=[explanation(key) for key in plan['primary']]))
    return plan,tools,result


def respond(url,model,system,user,**kwargs):
    packet=json.loads(user)
    assert kwargs['retry_truncated'] is False
    assert 'JSON' in system  # OpenAI-compatible JSON mode requires this instruction.
    return dict(selected_observation_explanations=[explanation(m['item_id']) for m in packet['selected_observation']['metrics']])


def test_small_incident_and_exact_duplicates_keep_original_flow(dataset):
    value=many(12)
    value['selected_rule_observation']['items'].append(deepcopy(value['selected_rule_observation']['items'][0]))
    original=deepcopy(value)
    assert prepare(dataset,value) is None
    assert value==original


def test_thirty_items_are_not_truncated_and_batches_keep_ids(dataset):
    plan,tools,result=setup(dataset)
    with patch('ai.toby.incident_analyzer._json_response', side_effect=respond) as model:
        result=complete(tools,result,plan,base_url='mock',model='mock')
    selected=result['selected_observation']
    assert len(selected['metrics'])==30 and not selected['items_truncated']
    assert selected['batch_summary']['reviewed_items']==30
    assert selected['batch_summary']['extra_calls']==model.call_count==3
    assert result['answer']['primary_event_id']==1
    assert {m['item_id'] for m in selected['metrics']}=={f'metric-{n+1}' for n in range(30)}


def test_server_error_does_not_erase_primary_or_claim_remaining_normal(dataset):
    plan,tools,result=setup(dataset)
    with patch('ai.toby.incident_analyzer._json_response',side_effect=TobyFailure('AI_SERVER_ERROR')):
        result=complete(tools,result,plan,base_url='mock',model='mock')
    assert result['status']=='VALID_CITATIONS'
    coverage=result['selected_observation']['batch_summary']
    assert (coverage['reviewed_items'],coverage['failed_items'],coverage['not_reviewed_items'])==(8,8,14)
    unreviewed=[e for e in result['answer']['selected_observation_explanations'] if e['review_status']!='reviewed']
    assert all(e['status']=='unknown' and not e['supporting_event_ids'] for e in unreviewed)


def test_bad_repair_keeps_valid_items_from_previous_response(dataset):
    plan,tools,result=setup(dataset,13)
    first=dict(selected_observation_explanations=[explanation('metric-9')])
    bad=explanation('metric-10');bad.update(status='possible',supporting_event_ids=[9999])
    with patch('ai.toby.incident_analyzer._json_response',side_effect=[first,dict(selected_observation_explanations=[bad])]):
        result=complete(tools,result,plan,base_url='mock',model='mock')
    coverage=result['selected_observation']['batch_summary']
    assert coverage['reviewed_items']==9 and coverage['failed_items']==4 and coverage['extra_calls']==2
    assert 9999 not in {s['event_id'] for s in result['sources']}


@pytest.mark.parametrize('limit',['time','tokens'])
def test_no_budget_retains_facts_and_marks_unreviewed(dataset,limit):
    plan,tools,result=setup(dataset)
    var=_REQUEST_DEADLINE if limit=='time' else _TOKEN_COUNTER
    token=var.set(time.monotonic()+30 if limit=='time' else lambda *args:30001)
    try:
        with patch('ai.toby.incident_analyzer._json_response') as model:
            result=complete(tools,result,plan,base_url='mock',model='mock')
            model.assert_not_called()
        assert result['selected_observation']['batch_summary']['not_reviewed_items']==22
    finally:
        var.reset(token)


def test_more_than_six_batches_stops_and_500_display_limit_is_explicit(dataset):
    plan,tools,result=setup(dataset,550)
    with patch('ai.toby.incident_analyzer._json_response',side_effect=respond) as model:
        result=complete(tools,result,plan,base_url='mock',model='mock')
    coverage=result['selected_observation']['batch_summary']
    assert model.call_count==coverage['extra_calls']==6
    assert coverage['reviewed_items']==56 and coverage['not_reviewed_items']==494
    assert 56<=coverage['displayed_items']<=500 and result['selected_observation']['items_truncated']


def test_first_packet_moves_oversize_measurements_to_later_batches(dataset):
    value=many()
    dataset.execute("UPDATE events SET message=? WHERE id BETWEEN 2 AND 9",('Value = 110 C '+('x'*5000),))
    plan=prepare(dataset,value)
    tools=fit_primary(dataset,plan,load(None))
    assert 0<=len(plan['primary'])<8
    assert len(plan['full']['metrics'])==30
    assert len(tools.incident['selected_rule_observation']['items'])==len(plan['primary'])


def point(n,state='outside',**kwargs):
    return dict(event_id=n,value=110 if state=='outside' else 100,state=state,
                normal_min=98,normal_max=102,execution_id=1,step_id=1,**kwargs)


def test_hundred_readings_compressed_but_numeric_return_and_recurrence_split():
    points=[point(n) for n in range(100)]+[point(100,'within'),point(101)]
    groups=deviation_episodes(points)
    assert len(groups)==2 and groups[0]['observed_readings']==100
    assert groups[0]['return_event_id']==100 and groups[0]['end_reason']=='numeric_return'
    assert groups[1]['first_event_id']==101


@pytest.mark.parametrize('change',['execution','reference','missing_identity','direction','ready'])
def test_episode_boundaries_do_not_merge_distinct_observations(change):
    a,b=point(1),point(2)
    if change=='execution':b['execution_id']=2
    if change=='reference':b['normal_max']=105
    if change=='missing_identity':a['execution_id']=b['execution_id']=None
    if change=='direction':b['value']=90
    if change=='ready':b['recovery_before_event_id']=3
    assert len(deviation_episodes([a,b]))==2


def test_normal_reading_in_another_execution_does_not_prove_return():
    a,b=point(1),point(2,'within');b['execution_id']=2
    group=deviation_episodes([a,b])[0]
    assert group['return_event_id'] is None
    assert group['end_reason']=='execution_or_reference_changed'


def test_missing_execution_and_channel_do_not_invent_series():
    a=dict(id=1,message='Pressure = 10',execution_id=None)
    b=dict(a,id=2)
    assert series_identity(a)!=series_identity(b)


def test_different_channels_units_and_ambiguous_metadata_not_grouped(dataset):
    value=many(15)
    for item in value['selected_rule_observation']['items']:
        item['item_key']='param:value'
    dataset.execute("UPDATE events SET message='Value = 110 C channel_id=y' WHERE id=3")
    value['selected_rule_observation']['items'][2]['unit']='K'
    value['selected_rule_observation']['items'][3]['unpositioned_evidence_count']=1
    plan=prepare(dataset,value)
    groups=[next(g['group_id'] for g in plan['groups'] if f'metric-{n}' in g['item_ids']) for n in range(1,5)]
    assert len(set(groups))==4


def test_huge_tool_metadata_is_explicitly_limited_without_crashing_or_erasing_raw():
    from ai.toby.incident_analyzer import _bounded
    value=dict(tool_results=[dict(request=dict(tool='get_normal_comparison'),result=dict(
        summary=dict(deviation_count=300),deviations=[dict(event_id=n,value=n,description='x'*100) for n in range(300)],
        raw_events=[dict(id=1,message='Pressure = 110')]))])
    packed=json.loads(_bounded(value,16000))
    assert packed['tool_metadata_complete'] is False and packed['omitted_tool_metadata']
    assert packed['tool_results'][0]['result']['raw_events']==value['tool_results'][0]['result']['raw_events']
    assert value['tool_results'][0]['result']['summary']['deviation_count']==300


def test_one_oversize_item_does_not_block_other_batches(dataset):
    plan,tools,result=setup(dataset)
    dataset.execute('UPDATE events SET message=? WHERE id=10',('x'*60000,))
    with patch('ai.toby.incident_analyzer._json_response',side_effect=respond):
        result=complete(tools,result,plan,base_url='mock',model='mock')
    reviews={r['item_id']:r['review_status'] for r in result['answer']['selected_observation_explanations']}
    assert reviews['metric-9']=='not_reviewed' and reviews['metric-10']=='reviewed'
