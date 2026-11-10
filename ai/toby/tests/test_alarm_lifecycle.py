"""Alarm clearance must not depend on a reconstructed Function tree."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json

import pytest

from ai.toby.alarm_lifecycle import record_alarm
from ai.toby.log_pipeline import connect, insert_event
from ai.toby.signal_lifecycle import classify_signal_ids
from ai.toby.service import analyze_incident_from_db


@pytest.fixture
def db():
    db = connect(Path(':memory:'))
    yield db
    db.close()


def add(db, action, second, *, code='A-17', pm='PM-A', file='alarms.log', suffix=''):
    line = db.execute('SELECT count(*)+1 FROM events').fetchone()[0]
    return insert_event(db, ts=f'2026-11-10T10:00:{second:02d}.000', pm=pm,
                        message=f'[SCAMS] [{action}][{code}][{pm}] {suffix}',
                        source_file=file, source_line=line)


def state(db, aid, anchor=None):
    tools = SimpleNamespace(db=db, anchor=db.execute('SELECT * FROM events WHERE id=?', (anchor or aid,)).fetchone())
    return classify_signal_ids(tools, [aid])[aid]


def test_clear_without_execution_is_observed(db):
    aid = add(db, 'ACT', 0, suffix='Warning!')
    cid = add(db, 'CLR', 1)
    add(db, 'RCV', 2, suffix='RID:0002->Clear')
    result = state(db, aid)
    assert result['status'] == 'recovered_after_incident'
    assert result['recovery_event_id'] == cid
    assert result['recovery_basis'] == 'same_pm_alarm_id_clear'
    assert result['terminal_event_id'] is None


@pytest.mark.parametrize('other', [{'code':'OTHER'}, {'pm':'PM-B'}])
def test_other_identity_clear_not_borrowed(db, other):
    aid = add(db, 'ACT', 0)
    add(db, 'CLR', 1, **other)
    assert state(db, aid)['status'] == 'not_observed'


def test_operator_clear_request_alone_is_not_clearance(db):
    aid = add(db, 'ACT', 0)
    add(db, 'RCV', 1, suffix='RID:0002->Clear')
    assert state(db, aid)['recovery_event_id'] is None


def test_earlier_clear_is_not_reused(db):
    add(db, 'CLR', 0)
    aid = add(db, 'ACT', 1)
    assert state(db, aid)['status'] == 'not_observed'


def test_second_activation_prevents_borrowing_its_clear(db):
    aid = add(db, 'ACT', 0)
    next_id = add(db, 'ACT', 1)
    cid = add(db, 'CLR', 2)
    assert state(db, aid)['recovery_event_id'] is None
    assert state(db, next_id)['recovery_event_id'] == cid


def test_recurrence_preserves_first_clear_and_next_activation(db):
    aid = add(db, 'ACT', 0)
    cid = add(db, 'CLR', 1)
    next_id = add(db, 'ACT', 2)
    add(db, 'CLR', 3)
    result = state(db, aid)
    assert result['status'] == 'recurred_after_recovery'
    assert result['recovery_event_id'] == cid
    assert result['recurrence_event_id'] == next_id


@pytest.mark.parametrize('file,expected', [('alarms.log','recovered_after_incident'), ('other.log','not_observed')])
def test_timestamp_tie_requires_physical_order(db, file, expected):
    aid = add(db, 'ACT', 0)
    add(db, 'CLR', 0, file=file)
    assert state(db, aid)['status'] == expected


def test_prior_alarm_only_uses_evidence_before_selected_incident(db):
    aid = add(db, 'ACT', 0)
    anchor = add(db, 'ACT', 1, code='OTHER')
    add(db, 'CLR', 2)
    assert state(db, aid, anchor)['status'] == 'not_observed'


def test_structured_parser_identity_supports_other_message_formats(db):
    aid = insert_event(db, ts='2026-11-10T10:00:00.000', pm='PM-A', message='Warning leak',
                       source_file='a.log', source_line=1)
    cid = insert_event(db, ts='2026-11-10T10:00:01.000', pm='PM-A', message='Alarm cleared',
                       source_file='a.log', source_line=2)
    record_alarm(db, aid, 'Warning leak', event_type='alarm_act', attrs={'alarm_id':'Z99'})
    record_alarm(db, cid, 'Alarm cleared', event_type='alarm_clr', attrs={'alarm_id':'Z99'})
    assert state(db, aid)['recovery_event_id'] == cid


def test_conflicting_raw_and_parser_alarm_code_is_not_linked(db):
    aid = add(db, 'ACT', 0)
    cid = add(db, 'CLR', 1)
    record_alarm(db, cid, '[CLR][A-17]', event_type='alarm_clr', attrs={'alarm_id':'OTHER'})
    assert state(db, aid)['recovery_event_id'] is None


@pytest.mark.parametrize('recurrence', [False, True])
def test_final_guard_does_not_claim_clearance_without_unique_clear_or_ignore_recurrence(db, recurrence):
    from ai.toby.incident_interpretation import interpretation_issues, retain_observed_interpretation
    aid = add(db, 'ACT', 0)
    add(db, 'CLR' if recurrence else 'RCV', 1, suffix='RID:0002->Clear')
    if recurrence:
        add(db, 'ACT', 2)
    lifecycle = state(db, aid)
    rows = [dict(r) for r in db.execute('SELECT * FROM events')]
    packet = dict(anchor=rows[0],raw_events=rows,signal_lifecycles=[dict(event_id=aid,**lifecycle)])
    visible = {r['id'] for r in rows}
    answer = dict(findings=[dict(event_id=aid,evidence_event_ids=[],counter_event_ids=[],
                  incident_relation='direct_log_link',recovery_status='not_observed' if recurrence else 'recovered')],
                  roles={},limitations=[])
    assert interpretation_issues(answer,packet,visible)
    retain_observed_interpretation(answer,packet,visible)
    finding = answer['findings'][0]
    assert finding['recovery_status'] == 'unknown'
    assert not interpretation_issues(answer,packet,visible) or not recurrence  # Unknown cause echo can remain limited.
    if recurrence:
        assert set(finding['counter_event_ids']) == {2,3}


def test_pipeline_keeps_clear_raw_and_corrects_anchor_outcome(db):
    aid = add(db, 'ACT', 0)
    cid = add(db, 'CLR', 1)
    incident = dict(incident_id='a',kind='EXPLICIT_ALARM',anchor_event_id=aid,process_id=None,execution_id=None)
    normal = dict(metrics=[],templates=[],source=None,source_policy='not_available')
    response = dict(primary_event_id=aid, findings=[dict(event_id=aid,evidence_event_ids=[],counter_event_ids=[],
        observation_status='directly_observed',incident_relation='direct_log_link',recovery_status='not_observed',
        description='Alarm occurred.')], physical_cause_confirmed=False,limitations=[],roles=dict(
        first_observed_signal_id=aid,last_observed_event_id=None,abort_observation_event_ids=[],
        parallel_context_event_ids=[],cause_status='direct_log_evidence'))
    with patch('ai.toby.incident_analyzer._json_response', side_effect=[
            dict(phase='finish',requests=[],reason='done'),response,response]) as model:
        result = analyze_incident_from_db(db, incident, normal, base_url='mock', model='mock', rounds=1)
    packet = json.loads(model.call_args_list[1].args[3])
    assert cid in {r['id'] for r in packet['raw_events']}
    finding = result['answer']['findings'][0]
    assert finding['recovery_status'] == 'recovered'
    assert cid in finding['counter_event_ids']
    assert 'CLR' in finding['description'] and '장비' in finding['description']
    assert result['answer']['roles']['cause_status'] == 'unknown'
    assert result['answer']['cause_candidates'] == []
    assert result['status'] == 'VALID_CITATIONS'
