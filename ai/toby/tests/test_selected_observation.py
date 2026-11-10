"""Computed facts must survive unrelated model findings and schema repairs."""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from ai.toby.selected_observation import (build_observation, explanation_issues,
    retain_unexplained_measurements, align_deviation_conclusion)
from ai.toby.incident_analyzer_v2 import analyze_v2
from ai.toby.log_pipeline import connect, ingest
from ai.toby.normal_baseline import load
from ai.toby.parallel_evidence_tools import InvestigationToolsV3


def incident(rule='duration_deviation'):
    item = dict(item_key='process', occurrence=1, value=-90, observed_ms=200,
                mean_ms=2000, evidence_event_ids=[1, 4])
    if rule == 'parameter_out_of_range':
        item = dict(item_key='param:temperature', occurrence=1, value=110, lower=98,
                    upper=102, mean=100, unit='C', readings=3, evidence_event_ids=[2])
    return dict(incident_id='test', kind=rule.upper(), anchor_event_id=1, process_id=1,
        execution_id=1, selected_rule_observation=dict(rule_id=rule, baseline_id='normal',
            baseline_version=1, evidence=[{'event_id': 1}, {'event_id': 4}], items=[item]))


def explanation(item_id='metric-1', **kwargs):
    return dict(item_id=item_id, status='unknown', deviation_role='undetermined',
                explanation='선택한 편차의 원인을 연결할 기록이 부족합니다.',
                supporting_event_ids=[], counter_event_ids=[], **kwargs)


@pytest.mark.parametrize('rule', ['duration_deviation', 'parameter_out_of_range'])
def test_facts_do_not_depend_on_the_model_or_change_the_aggregation(rule):
    selected = incident(rule)
    before = deepcopy(selected)
    result = build_observation(selected)
    assert selected == before
    metric = result['metrics'][0]
    assert metric['observed'] == (200 if rule == 'duration_deviation' else 110)
    if rule == 'parameter_out_of_range':
        assert metric['comparison_scope'] == 'function_execution_mean'
        assert metric['readings'] == 3
        assert '실행 평균' in metric['summary']
    assert explanation_issues({'selected_observation_explanations': [explanation()]}, result, {1,2,4}) == []
    assert 'selected_observation_explanations_required' in explanation_issues({'findings': []}, result, {1,2,4})


def test_each_metric_needs_its_own_explanation_and_real_evidence():
    value = incident()
    value['selected_rule_observation']['items'].append(dict(
        value['selected_rule_observation']['items'][0], item_key='Step2'))
    obs = build_observation(value)
    answer = {'selected_observation_explanations': [explanation()]}
    assert 'selected_explanation_metric_coverage_incomplete' in explanation_issues(answer,obs,{1,4})
    answer['selected_observation_explanations'].append(explanation('metric-2'))
    assert not explanation_issues(answer,obs,{1,4})
    first = answer['selected_observation_explanations'][0]
    first.update(status='possible', supporting_event_ids=[999])
    assert 'selected_explanation_citation_invalid' in explanation_issues(answer,obs,{1,4})
    first['supporting_event_ids']=[]
    assert 'selected_explanation_support_required' in explanation_issues(answer,obs,{1,3,4})
    # Link to the metric via item_id; the cause can be in a different raw event.
    # Valid references alone do not certify causal correctness.
    first['supporting_event_ids']=[3]
    assert not explanation_issues(answer,obs,{1,3,4})


def test_unknown_cause_does_not_become_a_known_consequence():
    item = explanation()
    item['deviation_role'] = 'possible_consequence'
    assert 'unknown_explanation_must_have_undetermined_role' in explanation_issues(
        {'selected_observation_explanations': [item]}, build_observation(incident()), {1,4})


def test_measurement_alone_is_kept_but_does_not_become_its_own_cause():
    observation=build_observation(incident('parameter_out_of_range'))
    item=explanation();item.update(status='possible',deviation_role='possible_cause',supporting_event_ids=[2])
    answer={'selected_observation_explanations':[item], 'roles':{'cause_status':'plausible'},
            'physical_cause_confirmed':True,'cause_candidates':[{'lead_event_id':2}],
            'findings':[{'event_id':2,'description':'Measured deviation'}]}
    assert any('only the deviating' in issue for issue in explanation_issues(answer,observation,{1,2,4}))
    withheld=retain_unexplained_measurements(answer,observation)
    assert withheld[0]['status']=='possible'
    assert item['status']=='unknown' and not item['supporting_event_ids']
    assert not explanation_issues(answer,observation,{1,2,4})
    result={'answer':answer,'selected_observation':observation}
    align_deviation_conclusion(result)
    assert answer['roles']['cause_status']=='unknown' and answer['cause_candidates']==[]
    assert not answer['physical_cause_confirmed']
    assert observation['metrics'][0]['observed']==110 and answer['findings']


def test_duration_end_can_explain_shortened_elapsed_time_without_another_error():
    observation=build_observation(incident())
    item=explanation();item.update(status='possible',deviation_role='possible_consequence',supporting_event_ids=[4])
    answer={'selected_observation_explanations':[item]}
    assert not explanation_issues(answer,observation,{1,4})
    assert not retain_unexplained_measurements(answer,observation)


def test_exact_duplicate_metrics_collapsed_but_distinct_evidence_kept():
    value = incident()
    metrics = value['selected_rule_observation']['items']
    metrics.extend([deepcopy(metrics[0]), dict(metrics[0], evidence_event_ids=[5,6])])
    assert len(build_observation(value)['metrics']) == 2


def test_missing_explanation_is_repaired_while_fixed_facts_survive(tmp_path):
    lines = ['[FNC_PROC] ===> Run PROCESS mode A.rcp.', 'Temperature = 110 C',
             'ERROR : unrelated controller error', '[FNC_PROC] ===> End mode [ABORTED]']
    (tmp_path/'run.log').write_text('\n'.join(
        f'[2026/11/09 10:00:00.{n*100:03d}][PM] ( 42-I-source.cpp ) {line}'
        for n,line in enumerate(lines)),encoding='utf-8')
    db=connect(tmp_path/'test.sqlite')
    try:
        ingest(db,tmp_path)
        tools=InvestigationToolsV3(db,incident(),load(None))
        wrong=dict(primary_event_id=3, findings=[], physical_cause_confirmed=False,limitations=[],
            roles=dict(first_observed_signal_id=None,last_observed_event_id=None,
                abort_observation_event_ids=[4],parallel_context_event_ids=[],cause_status='unknown'))
        fixed=dict(wrong,selected_observation_explanations=[explanation()])
        with patch('ai.toby.incident_analyzer._json_response', side_effect=[
                {'phase':'finish','requests':[],'reason':'complete'},wrong,fixed]) as model:
            result=analyze_v2(tools,base_url='http://local/v1',model='mock',rounds=1)
        assert result['status']=='VALID_CITATIONS',result
        assert model.call_count==3
        assert result['raw_schema_issues']==['selected_observation_explanations_required']
        assert result['selected_observation']['metrics'][0]['observed']==200
        assert {1,4} <= {source['event_id'] for source in result['sources']}
        prompt=json.loads(model.call_args_list[1].args[3])
        assert prompt['selected_observation']==build_observation(incident())
    finally:
        db.close()


def test_raw_metric_evidence_after_first_twelve_events_is_protected(tmp_path):
    lines=['[FNC_PROC] ===> Run PROCESS mode A.rcp.', *[f'Value = {i} C' for i in range(15)],
           '[FNC_PROC] ===> End mode [SUCCESS]']
    (tmp_path/'run.log').write_text('\n'.join(
        f'[2026/11/09 10:00:{n:02d}.000][PM] ( 42-I-source.cpp ) {line}'
        for n,line in enumerate(lines)),encoding='utf-8')
    db=connect(tmp_path/'test.sqlite')
    try:
        ingest(db,tmp_path)
        selected=incident('parameter_out_of_range')
        selected['selected_rule_observation']['evidence']=[{'event_id':n} for n in range(1,15)]
        selected['selected_rule_observation']['items'][0]['evidence_event_ids']=[16]
        tools=InvestigationToolsV3(db,selected,load(None))
        assert 16 in {row['id'] for row in tools.initial()['protected_raw_events']}
    finally:
        db.close()
