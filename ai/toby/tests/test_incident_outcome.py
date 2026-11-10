"""Selected-error outcomes, identity boundaries and non-causal echo fallback."""
from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from ai.toby.incident_interpretation import add_outcome_evidence
from ai.toby.llm_tools import event_dict
from ai.toby.log_pipeline import connect
from ai.toby.parallel_evidence_tools import InvestigationToolsV3
from ai.toby.service import analyze_incident_from_db
from ai.toby.signal_lifecycle import classify_signal_ids


@pytest.fixture
def case(tmp_path):
    db = connect(tmp_path / 'outcome.sqlite')
    db.execute("INSERT INTO executions VALUES (17,'function','PM-A','CTRL','operate',NULL,NULL,1,5,?,?, 'SUCCESS','paired')",
               ('2026-11-10T10:00:00.000', '2026-11-10T10:00:04.000'))
    rows = [(1, 0, 'run', '===> Run operate mode.'),
            (2, 1, 'error', 'ERROR : Timeout Error'),
            (3, 2, 'error', 'WARNING : retry after Timeout Error'),
            (4, 3, 'warning', 'Retry SUCCESS.'),
            (5, 4, 'end', '===> End operate mode [SUCCESS]')]
    for eid, second, kind, message in rows:
        db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (eid, f'2026-11-10T10:00:{second:02d}.000', 'PM-A', 'CTRL', message, message,
                    kind, 'controller.log', eid, None, None, 17, 'paired'))
    incident = dict(incident_id='test-incident',kind='EXPLICIT_ERROR',anchor_event_id=2,
                    process_id=None,execution_id=17)
    normal = dict(metrics=[],templates=[],source=None,source_policy='not_available')
    yield db, incident, normal
    db.close()


def tools(case):
    return InvestigationToolsV3(*case)


def state(case):
    return classify_signal_ids(tools(case), [2])[2]


def response():
    return dict(primary_event_id=2, findings=[dict(event_id=2,evidence_event_ids=[],
                counter_event_ids=[],observation_status='directly_observed',incident_relation='direct_log_link',
                recovery_status='not_observed',description='명시적인 Timeout Error입니다.')],
                physical_cause_confirmed=False,limitations=[],roles=dict(first_observed_signal_id=2,
                last_observed_event_id=None,abort_observation_event_ids=[],parallel_context_event_ids=[],
                cause_status='direct_log_evidence'))


def run(case, value=None):
    value = value or response()
    with patch('ai.toby.incident_analyzer._json_response', side_effect=[
            dict(phase='finish',requests=[],reason='done'), deepcopy(value), deepcopy(value)]) as model:
        result = analyze_incident_from_db(*case,base_url='mock',model='mock',rounds=1)
    return result, model


def test_selected_error_checks_recovery_after_anchor_and_records_scope(case):
    result = state(case)
    assert result['status'] == 'recovered_after_incident'
    assert result['recovery_event_id'] == 4
    assert result['terminal_event_id'] == 5
    assert result['observed_until'] == '2026-11-10T10:00:04.000'


def test_other_execution_cannot_supply_recovery(case):
    case[0].execute('UPDATE events SET execution_id=99 WHERE id=4')
    assert state(case)['status'] == 'not_observed'


def test_successful_end_alone_does_not_prove_recovery(case):
    case[0].execute('DELETE FROM events WHERE id=4')
    assert state(case)['status'] == 'not_observed'


def test_conflicting_request_not_overridden_by_shared_channel(case):
    case[0].execute("UPDATE events SET message=message||' request_id=A channel_id=C' WHERE id=2")
    case[0].execute("UPDATE events SET message=message||' request_id=B channel_id=C' WHERE id=4")
    assert state(case)['status'] == 'not_observed'


def test_unlabelled_recovery_does_not_resolve_identified_request(case):
    case[0].execute("UPDATE events SET message=message||' request_id=A' WHERE id=2")
    assert state(case)['status'] == 'not_observed'


def test_recovery_after_execution_end_is_not_borrowed(case):
    case[0].execute("UPDATE executions SET end_ts='2026-11-10T10:00:02.000' WHERE id=17")
    assert state(case)['status'] == 'not_observed'


def test_negated_recovery_is_not_confirmed(case):
    case[0].execute("UPDATE events SET message='Not fully recovered' WHERE id=4")
    assert state(case)['status'] == 'not_observed'


def test_open_execution_uses_own_observed_tail(case):
    case[0].execute("UPDATE executions SET end_event_id=NULL,end_ts=NULL,status='OPEN' WHERE id=17")
    case[0].execute('DELETE FROM events WHERE id=5')
    result=state(case)
    assert result['status']=='recovered_after_incident'
    assert result['terminal_event_id'] is None
    assert result['observed_until']=='2026-11-10T10:00:03.000'


def test_multiple_unidentified_errors_do_not_share_a_retry_success(case):
    case[0].execute("UPDATE events SET message='ERROR : Different operation failed' WHERE id=3")
    assert state(case)['status']=='not_observed'


def test_unassigned_error_does_not_guess_execution(case):
    case[0].execute('UPDATE events SET execution_id=NULL WHERE id=2')
    assert state(case)['status']=='not_observed'


def test_prior_signal_only_checks_up_to_later_incident(case):
    # Selecting the last End: this recovery is before the incident as before.
    case[1].update(anchor_event_id=5,kind='ABORTED_EXECUTION')
    assert state(case)['status']=='recovered_before_incident'
    # Selecting an earlier boundary must not look into its future.
    case[1].update(anchor_event_id=3)
    assert state(case)['status']=='not_observed'


def test_recurrence_is_not_overwritten_by_earlier_recovery(case):
    case[0].execute("UPDATE events SET message=message||' request_id=A' WHERE id IN (2,4)")
    case[0].execute("UPDATE events SET kind='error',message='ERROR failed again request_id=A' WHERE id=5")
    result=state(case)
    assert result['status']=='recurred_after_recovery'
    assert result['recurrence_event_id']==5


def test_final_context_keeps_recovery_and_terminal_raw_without_search(case):
    t=tools(case)
    packet=dict(anchor=event_dict(t.anchor),raw_events=[])
    required=set()
    add_outcome_evidence(t,packet,required)
    assert {4,5} <= {r['id'] for r in packet['raw_events']}
    assert {4,5} <= required


def test_pipeline_repairs_then_keeps_recovered_observation_not_cause(case):
    result,model=run(case)
    assert model.call_count==3
    final_packet=json.loads(model.call_args_list[1].args[3])
    assert {4,5} <= {r['id'] for r in final_packet['raw_events']}
    finding=result['answer']['findings'][0]
    assert finding['recovery_status']=='recovered'
    assert {4,5} <= set(finding['counter_event_ids'])
    assert 'SUCCESS' in finding['description'] and '원인' in finding['description']
    assert result['answer']['cause_candidates']==[]
    assert result['answer']['roles']['cause_status']=='unknown'
    assert result['answer']['roles']['first_observed_signal_id']==2
    assert {2,4,5} <= {s['event_id'] for s in result['sources']}
    assert result['status']=='VALID_CITATIONS'


def test_echo_without_recovery_returns_unknown_cause_not_an_error(case):
    case[0].execute('DELETE FROM events WHERE id IN (3,4)')
    result,model=run(case)
    assert model.call_count==3
    assert result['status']=='VALID_CITATIONS'
    assert result['answer']['cause_candidates']==[]
    assert '추가 근거' in result['answer']['findings'][0]['description']
    assert result['answer']['roles']['cause_status']=='unknown'


def test_independent_causal_evidence_is_preserved(case):
    case[0].execute("UPDATE events SET message='Measurement below requested target',kind='detail',ts='2026-11-10T10:00:00.500' WHERE id=3")
    case[0].execute('DELETE FROM events WHERE id=4')
    value=response()
    value['findings'][0].update(evidence_event_ids=[3],description='측정값과 요청값 차이를 추가로 확인했습니다.',
                               relation_reason='같은 실행에서 오류 전에 요청값 미달이 관측됐습니다.')
    result,model=run(case,value)
    assert model.call_count==2
    assert result['answer']['cause_candidates']
    assert result['answer']['findings'][0]['description']==value['findings'][0]['description']


def test_recurrence_prevents_final_claim_of_recovery(case):
    case[0].execute("UPDATE events SET kind='error',message='ERROR failed again' WHERE id=5")
    value=response()
    value['findings'][0].update(recovery_status='recovered',counter_event_ids=[4])
    result,_=run(case,value)
    assert result['answer']['findings'][0]['recovery_status']=='unknown'
    assert 5 in result['answer']['findings'][0]['counter_event_ids']


def test_listing_unexplained_surrounding_ids_does_not_make_a_cause(case):
    case[0].execute("UPDATE events SET kind='detail',message='Ordinary surrounding data',ts='2026-11-10T10:00:00.500' WHERE id=3")
    case[0].execute('DELETE FROM events WHERE id=4')
    value=response()
    value['findings'][0]['evidence_event_ids']=[3]
    result,model=run(case,value)
    assert model.call_count==3
    assert result['answer']['cause_candidates']==[]
    assert result['answer']['roles']['cause_status']=='unknown'


def test_retry_success_then_abort_is_not_reported_as_successful_resolution(case):
    case[0].execute("UPDATE events SET message='===> End operate mode [ABORTED]' WHERE id=5")
    value=response()
    value['findings'][0].update(recovery_status='recovered',counter_event_ids=[4])
    result,_=run(case,value)
    finding=result['answer']['findings'][0]
    assert finding['recovery_status']=='unknown'
    assert {4,5} <= set(finding['counter_event_ids'])
    assert 'ABORTED' in finding['description']
