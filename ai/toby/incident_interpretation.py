"""Keep selected-error observations separate from additional cause evidence.

These guards check evidence roles, not the semantic truth of a diagnosis.
"""
from copy import deepcopy

from .llm_tools import event_dict
from .signal_lifecycle import classify_signal_ids


def add_outcome_evidence(tools, packet, required_ids):
    """Preserve observed recovery/recurrence and the selected execution End."""
    rows = [packet['anchor'], *packet.get('raw_events', [])]
    ids = {r['id'] for r in rows if r.get('kind') in ('error', 'alarm', 'warning')}
    states = classify_signal_ids(tools, ids)
    packet['signal_lifecycles'] = [dict(event_id=eid, **state) for eid, state in sorted(states.items())]
    known = {r['id'] for r in packet.get('raw_events', [])}
    for state in states.values():
        for key in ('recovery_event_id', 'recurrence_event_id', 'terminal_event_id'):
            eid = state.get(key)
            if type(eid) is not int:
                continue
            row = tools.db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone()
            if row is not None:
                if eid not in known:
                    packet['raw_events'].append(event_dict(row))
                    known.add(eid)
                required_ids.add(eid)
    return states


def _selected(packet):
    anchor = packet['anchor']
    if packet.get('selected_observation') or anchor.get('kind') not in ('error', 'alarm', 'warning'):
        return None
    return next((s for s in packet.get('signal_lifecycles', []) if s['event_id'] == anchor['id']), {})


def _refs(finding):
    return {x for k in ('evidence_event_ids', 'counter_event_ids')
            for x in (finding.get(k) if isinstance(finding.get(k), list) else []) if type(x) is int}


def _verified_recovered(state, visible):
    return (state.get('status') == 'recovered_after_incident'
            and state.get('terminal_status') != 'ABORTED'
            and state.get('recovery_event_id') in visible
            and state.get('recovery_basis') in ('matching_identifier', 'same_execution_retry_success',
                                               'same_pm_alarm_id_clear'))


def interpretation_issues(answer, packet, visible):
    state = _selected(packet)
    if state is None or not isinstance(answer.get('findings'), list):
        return []
    aid = packet['anchor']['id']
    issues = []
    for finding in answer['findings']:
        if not isinstance(finding, dict) or finding.get('event_id') != aid:
            continue
        refs = (_refs(finding) & visible) - {aid}
        if not refs and finding.get('incident_relation') in ('direct_log_link', 'plausible'):
            issues.append('selected_error_restated_without_additional_evidence_or_unknown_cause')
        if refs and not str(finding.get('relation_reason') or '').strip():
            issues.append('selected_error_requires_relation_reason_explaining_additional_evidence')
        if _verified_recovered(state, visible) and (
                finding.get('recovery_status') != 'recovered' or state['recovery_event_id'] not in refs):
            issues.append('selected_error_recovery_after_incident_not_acknowledged_or_cited')
        if (state.get('alarm_id') and state.get('recovery_event_id') is None
                and finding.get('recovery_status') == 'recovered'):
            issues.append('alarm_recovery_requires_an_unambiguous_same_pm_code_clear_record')
        if (state.get('recurrence_event_id') in visible and finding.get('recovery_status') == 'recovered'):
            issues.append('selected_error_later_signal_requires_recurrence_or_uncertainty')
        if (state.get('recurrence_basis') == 'same_pm_alarm_id'
                and (finding.get('recovery_status') != 'unknown'
                     or not {state['recovery_event_id'], state['recurrence_event_id']} <= refs)):
            issues.append('alarm_clear_and_later_activation_require_both_records_and_uncertainty')
        if (state.get('recovery_event_id') in visible and state.get('terminal_event_id') in visible
                and state.get('terminal_status') == 'ABORTED'
                and (finding.get('recovery_status') != 'unknown' or not {state['recovery_event_id'], state['terminal_event_id']} <= refs)):
            issues.append('retry_success_followed_by_abort_requires_both_records_and_uncertainty')
    return issues


def retain_observed_interpretation(answer, packet, visible):
    """If repair still fails, publish bounded facts instead of a guessed cause."""
    state = _selected(packet)
    if state is None:
        return None
    before = deepcopy(answer)
    aid = packet['anchor']['id']
    raw = {r['id']: r for r in [packet['anchor'], *packet.get('boundary_events', []), *packet.get('raw_events', [])]}
    outcome_ids = {state.get(k) for k in ('recovery_event_id', 'recurrence_event_id', 'terminal_event_id')}
    observation_only = []
    corrected = []
    for finding in answer.get('findings', []):
        if finding.get('event_id') != aid:
            continue
        refs = (_refs(finding) & visible) - {aid}
        independent = {eid for eid in refs - outcome_ids
                       if raw[eid].get('kind') not in ('run', 'end', 'step_start')}
        if not str(finding.get('relation_reason') or '').strip():
            independent = set()
        if _verified_recovered(state, visible):
            recovery = state['recovery_event_id']
            terminal = state.get('terminal_event_id')
            if finding.get('recovery_status') != 'recovered' or recovery not in refs:
                finding['recovery_status'] = 'recovered'
                finding['description'] = '오류 이후 같은 실행에서 재시도 성공 또는 복구 기록이 확인됐습니다. 오류를 유발한 원인은 현재 근거만으로 확인할 수 없습니다.'
                if state.get('recovery_basis') == 'same_pm_alarm_id_clear':
                    finding['description'] = '같은 PM·알람 코드의 발생(ACT) 이후 해제(CLR)가 기록됐습니다. 알람 해제는 관측됐지만 실제 장비 문제의 해결 여부와 발생 원인은 확인할 수 없습니다.'
                if terminal in visible and '[SUCCESS]' in raw[terminal]['message'].upper():
                    finding['description'] = '오류 이후 같은 실행에서 재시도 성공 또는 복구가 기록됐고 작업이 SUCCESS로 종료됐습니다. 오류를 유발한 원인은 현재 근거만으로 확인할 수 없습니다.'
                corrected.append(aid)
            # Recovery belongs to outcome/counter evidence, not causal support.
            counters = {recovery}
            if terminal in visible and state.get('terminal_status') == 'SUCCESS':
                counters.add(terminal)
            finding['counter_event_ids'] = sorted(set(finding.get('counter_event_ids', [])) | counters)
            finding['evidence_event_ids'] = [eid for eid in finding.get('evidence_event_ids', []) if eid not in counters]
        elif (state.get('alarm_id') and state.get('recovery_event_id') is None
              and finding.get('recovery_status') == 'recovered'):
            finding['recovery_status'] = 'unknown'
            finding['description'] = '알람 발생은 확인했지만 동일 PM·코드의 해제를 유일하게 연결하지 못했습니다. 응답(RCV)이나 확인 동작만으로 알람 또는 장비 문제가 해결됐다고 판단할 수 없습니다.'
            corrected.append(aid)
        elif (state.get('recovery_event_id') in visible and state.get('terminal_event_id') in visible
              and state.get('terminal_status') == 'ABORTED'):
            finding['recovery_status'] = 'unknown'
            finding['counter_event_ids'] = sorted(set(finding.get('counter_event_ids', [])) | (outcome_ids & visible))
            finding['description'] = '재시도 성공 또는 복구 기록은 있지만 이후 같은 작업이 ABORTED로 종료됐습니다. 중단 원인과 이 오류의 최종 해소 여부는 확인할 수 없습니다.'
            corrected.append(aid)
        elif state.get('recurrence_event_id') in visible and (
                finding.get('recovery_status') == 'recovered' or
                state.get('recurrence_basis') == 'same_pm_alarm_id' and (
                    finding.get('recovery_status') != 'unknown'
                    or not {state['recovery_event_id'], state['recurrence_event_id']} <= refs)):
            finding['recovery_status'] = 'unknown'
            finding['counter_event_ids'] = sorted(set(finding.get('counter_event_ids', [])) | (outcome_ids & visible))
            finding['description'] = ('알람 해제(CLR) 이후 같은 PM·알람 코드의 새 발생(ACT)이 기록됐습니다. 최종 해소 여부와 발생 원인은 추가 확인이 필요합니다.'
                                      if state.get('recurrence_basis') == 'same_pm_alarm_id' else
                                      '복구 기록 이후 같은 실행에 추가 이상 신호가 기록됐습니다. 재발 여부와 발생 원인은 추가 확인이 필요합니다.')
            corrected.append(aid)
        if state.get('alarm_id') and state.get('recovery_event_id') in visible:
            # These are outcome observations, not evidence of what caused ACT.
            outcome = outcome_ids & visible
            finding['counter_event_ids'] = sorted(set(finding.get('counter_event_ids', [])) | outcome)
            finding['evidence_event_ids'] = [eid for eid in finding.get('evidence_event_ids', []) if eid not in outcome]
            if not str(finding.get('relation_reason') or '').strip():
                finding['relation_reason'] = '같은 PM·알람 코드의 ACT 이후 CLR이 기록된 시간 순서를 연결했습니다. 발생 원인이나 장비 수리를 입증하는 연결은 아닙니다.'
        if not independent:
            observation_only.append(aid)
            if aid not in corrected and finding.get('recovery_status') != 'recovered':
                finding['description'] = '선택한 오류는 확인했지만 발생 원인을 설명할 추가 근거는 확보하지 못했습니다.'
                finding['relation_reason'] = '선택한 사건 자체의 기록이며, 별도의 원인 단서를 찾았다는 의미는 아닙니다.'
                corrected.append(aid)
    if observation_only or corrected:
        independent_findings = [f for f in answer.get('findings', [])
                                if f.get('event_id') != aid and f.get('incident_relation') in ('direct_log_link', 'plausible')
                                and f.get('recovery_status') != 'recovered']
        if not independent_findings:
            answer.setdefault('roles', {})['cause_status'] = 'unknown'
            answer['physical_cause_confirmed'] = False
        if observation_only:
            answer.setdefault('limitations', []).append('선택한 오류의 존재·후속 경과와 발생 원인은 별개입니다. 이 오류를 유발한 추가 원인 근거는 확보하지 못했습니다.')
        return dict(original_answer=before, observation_only_event_ids=observation_only,
                    corrected_event_ids=corrected, causal_correctness_verified=False)
    return None
