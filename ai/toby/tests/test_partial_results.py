from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from ai.toby.partial_output import issues, retain_valid_parts
from ai.toby.native_bridge import build_snapshot, approved_normal_reference
from ai.toby.service import analyze_incident_from_db
from ai.toby.input_quality import TobyInputError


def finding(eid, support=None):
    return dict(event_id=eid, evidence_event_ids=support or [], counter_event_ids=[],
        observation_status='directly_observed', incident_relation='plausible',
        recovery_status='unknown', description='관측한 오류입니다.')


def answer():
    return dict(primary_event_id=7, findings=[finding(7)], physical_cause_confirmed=False,
        limitations=[], roles=dict(first_observed_signal_id=7,last_observed_event_id=None,
            abort_observation_event_ids=[9],parallel_context_event_ids=[],cause_status='plausible'))


@pytest.fixture
def native():
    from ai.toby.tests.test_native_input import NativeInputTest as _NativeFixture
    fixture = _NativeFixture()
    fixture.setUp()
    try:
        yield fixture
    finally:
        fixture.doCleanups()


def test_valid_answer_is_unchanged():
    value=answer(); before=deepcopy(value)
    assert not issues(value,{7,9},'ABORTED_EXECUTION')
    assert retain_valid_parts(value,{7,9},'ABORTED_EXECUTION') is None
    assert value==before


@pytest.mark.parametrize('bad', [999, '7', None, True, {}, []])
def test_bad_citation_drops_whole_claim_and_transitive_dependents(bad):
    value=answer()
    value['findings'] += [finding(2,[bad]),finding(3,[2]),finding(4,[3])]
    assert issues(value,{2,3,4,7,9},'ABORTED_EXECUTION')
    report=retain_valid_parts(value,{2,3,4,7,9},'ABORTED_EXECUTION')
    assert report and value['findings']==[finding(7)]
    assert value['roles']['cause_status']=='unknown'
    assert not value['physical_cause_confirmed']
    assert not issues(value,{2,3,4,7,9},'ABORTED_EXECUTION')


def test_complete_pipeline_repairs_once_then_keeps_valid_claim(native):
    snapshot=build_snapshot(native.be,'j','incident',max_events=100)
    try:
        value=answer();value['findings'].append(finding(9,[999]))
        with patch('ai.toby.incident_analyzer._json_response', side_effect=[
            dict(phase='finish',requests=[],reason='done'),deepcopy(value),deepcopy(value)]) as model:
            result=analyze_incident_from_db(snapshot.db,snapshot.incident,base_url='mock',model='mock',rounds=1)
        assert model.call_count==3
        assert result['status']=='VALID_CITATIONS',result
        assert result['result_quality']=='limited'
        assert [f['event_id'] for f in result['answer']['findings']]==[7]
        assert result['partial_result']['original_answer']['findings'][1]['evidence_event_ids']==[999]
        assert all(s['event_id']!=999 for s in result['sources'])
    finally:
        snapshot.close()


def test_unreadable_repair_does_not_erase_original_valid_part(native):
    snapshot=build_snapshot(native.be,'j','incident',max_events=100)
    try:
        value=answer();value['findings'].append(finding(9,[999]))
        with patch('ai.toby.incident_analyzer._json_response', side_effect=[
            dict(phase='finish',requests=[],reason='done'),value,
            ValueError('LLM returned invalid JSON (test)')]):
            result=analyze_incident_from_db(snapshot.db,snapshot.incident,base_url='mock',model='mock',rounds=1)
        assert result['status']=='VALID_CITATIONS'
        assert result['result_quality']=='limited'
        assert [f['event_id'] for f in result['answer']['findings']]==[7]
    finally:
        snapshot.close()


def test_verified_backend_error_without_native_keyword_is_analyzable(native):
    native.be.execute("UPDATE parsed_event SET message='Controller refused operation',event_type='error' WHERE event_id='PM/run.log:7'")
    native.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:7'")
    native.be.execute("UPDATE incident SET metrics_json=?",(json.dumps({'rule_id':'error'}),))
    snapshot=build_snapshot(native.be,'j','incident',max_events=100)
    try:
        assert snapshot.incident['kind']=='EXPLICIT_ERROR'
        assert snapshot.incident['execution_id'] is None
        assert snapshot.incident['process_id'] is None
        result=analyze_incident_from_db(snapshot.db,snapshot.incident,dry_run=True)
        assert result['initial_context']['anchor']['message']=='Controller refused operation'
        assert result['tool_probes']['time_window']['raw_events']
        assert snapshot.incident['analysis_constraints']
    finally:
        snapshot.close()


def test_unknown_backend_claim_is_still_rejected(native):
    native.be.execute("UPDATE incident_evidence SET event_id='PM/run.log:2'")
    native.be.execute("UPDATE incident SET metrics_json=?",(json.dumps({'rule_id':'error'}),))
    with pytest.raises(TobyInputError):
        build_snapshot(native.be,'j','incident',max_events=100)


def test_unpositioned_start_keeps_positioned_error_without_inventing_tree(native):
    native.be.execute("UPDATE parsed_event SET ts=NULL WHERE event_id='PM/run.log:4'")
    snapshot=build_snapshot(native.be,'j','incident',max_events=100)
    try:
        assert snapshot.incident['process_id'] is None
        assert snapshot.incident['execution_id'] is None
        context=analyze_incident_from_db(snapshot.db,snapshot.incident,dry_run=True)['initial_context']
        assert context['input_quality']['unpositioned_count']==1
        assert context['incident']['analysis_constraints']
        assert context['execution_graph']==[]
    finally:
        snapshot.close()


def test_missing_anchor_timestamp_still_cannot_be_guessed(native):
    native.be.execute("UPDATE parsed_event SET ts=NULL WHERE event_id='PM/run.log:9'")
    with pytest.raises(TobyInputError):
        build_snapshot(native.be,'j','incident',max_events=100)


def test_incomplete_normal_raw_preserves_approved_statistics(native):
    native.be.execute("ALTER TABLE parsed_event ADD COLUMN parse_status DEFAULT 'ok'")
    native.be.execute("UPDATE parsed_event SET parse_status='unparsed' WHERE event_id='PM/run.log:2'")
    approved=dict(baseline_id='baseline',included_samples=[1],deleted_sample_jobs=[],items=[],
                  recipe='NORMAL.rcp',process_type='PROC')
    result=approved_normal_reference(native.be,'baseline',approved,max_events=100)
    assert result['metrics']==[]
    assert result['native_sample_status']=='training_raw_cannot_be_reconstructed'
    assert result['source']=='baseline' and result['approved_statistics']==[]


def test_unparsed_body_is_retained_and_reported_in_prompt(native):
    native.be.execute("ALTER TABLE parsed_event ADD COLUMN parse_status DEFAULT 'ok'")
    native.be.execute("UPDATE parsed_event SET parse_status='unparsed' WHERE event_id='PM/run.log:6'")
    snapshot=build_snapshot(native.be,'j','incident',max_events=100)
    try:
        context=analyze_incident_from_db(snapshot.db,snapshot.incident,dry_run=True)['initial_context']
        assert context['parsing_quality']['incomplete_rows']==1
        eid=next(k for k,v in snapshot.event_ids.items() if v=='PM/run.log:6')
        assert snapshot.db.execute('SELECT message FROM events WHERE id=?',(eid,)).fetchone()[0].startswith('Flow = 0.2')
    finally:
        snapshot.close()
