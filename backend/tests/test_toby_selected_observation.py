"""Public statistical observations retain identity and evidence on disk/HTTP."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from api.analysis_models import TobyExplanation
from ai.toby.selected_observation import build_observation


def response():
    selected=build_observation({'selected_rule_observation':dict(rule_id='duration_deviation',
        baseline_id='b1',baseline_version=1,evidence=[{'event_id':'start'},{'event_id':'end'}],
        items=[dict(item_key='process',value=-90,observed_ms=10,mean_ms=100,
                    evidence_event_ids=['start','end'])])})
    selected['explanations']=[dict(item_id='metric-1',status='unknown',deviation_role='undetermined',
        explanation='편차는 확인되지만 원인은 미확인입니다.',supporting_event_ids=[],counter_event_ids=[])]
    return dict(incident_kind='DURATION_DEVIATION',anchor_event_id='start',process_execution_id='p1',
        incident_execution_id='p1',baseline_id='b1',primary_event_id=None,first_observed_signal_id=None,
        last_observed_event_id=None,abort_observation_event_ids=[],parallel_context_event_ids=[],
        cause_status='unknown',findings=[],cause_candidates=[],physical_cause_confirmed=False,
        sources=[dict(job_id='j1',event_id=e,source_root='PM',source_file='run.log',line_no=n,
                      ts='2026-11-09T10:00:00.000',source_module='module') for n,e in enumerate(['start','end'],1)],
        selected_observation=selected)


def test_unknown_cause_preserves_facts_and_old_results_still_load():
    value=response()
    result=TobyExplanation.model_validate(value)
    assert result.selected_observation.metrics[0].observed==10
    assert result.selected_observation.explanations[0].status=='unknown'
    assert TobyExplanation.model_validate_json(result.model_dump_json())==result
    value.pop('selected_observation')
    assert TobyExplanation.model_validate(value).selected_observation is None


@pytest.mark.parametrize('change',['source','baseline','kind','scope','missing_explanation','duplicate_explanation','support','role','nonfinite'])
def test_invalid_selected_observation_cannot_be_published(change):
    value=response();s=value['selected_observation']
    if change=='source':s['metrics'][0]['evidence_event_ids']=['foreign']
    if change=='baseline':s['baseline_id']='wrong'
    if change=='kind':value['incident_kind']='ABORTED_EXECUTION'
    if change=='scope':s['metrics'][0]['comparison_scope']='function_execution_mean'
    if change=='missing_explanation':s['explanations']=[]
    if change=='duplicate_explanation':s['explanations'].append(deepcopy(s['explanations'][0]))
    if change=='support':s['explanations'][0]['status']='possible'
    if change=='role':s['explanations'][0]['deviation_role']='possible_consequence'
    if change=='nonfinite':s['metrics'][0]['observed']=float('inf')
    with pytest.raises(ValidationError):TobyExplanation.model_validate(value)


def test_batched_coverage_and_unreviewed_are_not_normal_or_causal():
    value=response();selected=value['selected_observation']
    selected['explanations'][0]['review_status']='not_reviewed'
    selected['batch_summary']=dict(total_items=100,displayed_items=1,group_count=100,
        reviewed_items=0,failed_items=0,not_reviewed_items=100,extra_calls=0,stop_reason='time_budget')
    selected['items_truncated']=True
    assert TobyExplanation.model_validate(value).selected_observation.batch_summary.not_reviewed_items==100
    selected['explanations'][0]['status']='possible'
    selected['explanations'][0]['supporting_event_ids']=['end']
    with pytest.raises(ValidationError):TobyExplanation.model_validate(value)


def test_batch_totals_must_match_displayed_items():
    value=response();selected=value['selected_observation']
    selected['batch_summary']=dict(total_items=1,displayed_items=1,group_count=1,
        reviewed_items=0,failed_items=0,not_reviewed_items=1,extra_calls=0,stop_reason='time_budget')
    with pytest.raises(ValidationError):TobyExplanation.model_validate(value)
