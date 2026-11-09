"""Quarantine invalid claims after one repair, preserving only verified parts.

This checks structure and raw-reference visibility, not causal correctness.
No invalid ID is replaced by a guessed ID, and no rejected claim is published.
"""
from copy import deepcopy

FINDING_KEYS = frozenset(('event_id','evidence_event_ids','counter_event_ids','observation_status',
                          'incident_relation','recovery_status','description','relation_reason'))


def invalid_model_response(error):
    from .failures import TobyFailure
    return ((isinstance(error, TobyFailure) and error.code == 'AI_RESPONSE_INVALID')
            or isinstance(error, ValueError) and str(error).startswith('LLM returned invalid JSON'))


def text_ok(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 4000


def ids_ok(value, visible):
    return (isinstance(value, list) and len(value) <= 100
            and all(type(v) is int and v in visible for v in value))


def finding_ok(item, visible):
    return (isinstance(item, dict) and type(item.get('event_id')) is int and item['event_id'] in visible
        and ids_ok(item.get('evidence_event_ids'), visible)
        and ids_ok(item.get('counter_event_ids', []), visible)
        and item.get('observation_status') in ('directly_observed', 'inferred', 'unknown')
        and item.get('incident_relation') in ('direct_log_link', 'plausible', 'not_established', 'unrelated')
        and item.get('recovery_status') in ('recovered', 'not_observed', 'unknown')
        and text_ok(item.get('description'))
        and (item.get('relation_reason') is None or text_ok(item['relation_reason'])))


def issues(answer, visible, kind, *, require_roles=True):
    if not isinstance(answer, dict):
        return ['answer_not_object']
    out = []
    limits = answer.get('limitations')
    if not isinstance(limits, list) or len(limits) > 30 or any(not text_ok(s) for s in limits):
        out.append('limitations_invalid')
    findings = answer.get('findings')
    if not isinstance(findings, list) or len(findings) > 100:
        out.append('findings_invalid')
    else:
        out.extend(f'finding_{n}_fields_or_raw_ids_invalid' for n, item in enumerate(findings)
                   if not finding_ok(item, visible))
        out.extend(f'finding_{n}_unknown_fields' for n, item in enumerate(findings)
                   if isinstance(item, dict) and set(item) - FINDING_KEYS)
    primary = answer.get('primary_event_id')
    if primary is not None and (type(primary) is not int or primary not in visible):
        out.append('primary_event_not_visible')
    if not require_roles:
        return out
    roles = answer.get('roles')
    if not isinstance(roles, dict):
        out.append('roles_invalid')
    else:
        for key in ('first_observed_signal_id', 'last_observed_event_id'):
            value = roles.get(key)
            if value is not None and (type(value) is not int or value not in visible):
                out.append(key + '_not_visible')
        for key in ('abort_observation_event_ids', 'parallel_context_event_ids'):
            if not ids_ok(roles.get(key), visible):
                out.append(key + '_invalid')
        if roles.get('cause_status') not in ('direct_log_evidence', 'plausible', 'unknown'):
            out.append('cause_status_invalid')
        if roles.get('last_observed_event_id') is not None and kind not in ('END_NOT_RECORDED', 'OPEN_AT_CAPTURE_END'):
            out.append('last_observed_event_not_applicable')
    return out


def retain_valid_parts(answer, visible, kind, observation=None):
    """Mutate a JSON object only; totally unreadable API responses still fail."""
    from .selected_observation import explanation_issues
    before = deepcopy(answer)
    raw = answer.get('findings')
    raw = raw if isinstance(raw, list) else []
    rejected = {f['event_id'] for f in raw if isinstance(f, dict) and type(f.get('event_id')) is int
                and not finding_ok(f, visible)}
    kept = [f for f in raw if finding_ok(f, visible)]
    # A claim that cited a rejected lead must not survive just because its own
    # lead ID is valid. Apply this transitively to all dependent findings.
    while True:
        dependent = [f for f in kept if set([f['event_id'], *f['evidence_event_ids'],
                                           *f.get('counter_event_ids', [])]) & rejected]
        if not dependent:
            break
        rejected.update(f['event_id'] for f in dependent)
        kept = [f for f in kept if f not in dependent]
    answer['findings'] = [{k: v for k,v in f.items() if k in FINDING_KEYS} for f in kept[:100]]
    safe = visible - rejected
    primary = answer.get('primary_event_id')
    answer['primary_event_id'] = primary if type(primary) is int and primary in safe else None
    roles = answer.get('roles') if isinstance(answer.get('roles'), dict) else {}
    for key in ('first_observed_signal_id', 'last_observed_event_id'):
        value = roles.get(key)
        roles[key] = value if type(value) is int and value in safe else None
    if kind not in ('END_NOT_RECORDED', 'OPEN_AT_CAPTURE_END'):
        roles['last_observed_event_id'] = None
    for key in ('abort_observation_event_ids', 'parallel_context_event_ids'):
        values = roles.get(key)
        roles[key] = [v for v in values if type(v) is int and v in safe][:100] if isinstance(values, list) else []
    if roles.get('cause_status') not in ('direct_log_evidence', 'plausible', 'unknown'):
        roles['cause_status'] = 'unknown'
    answer['roles'] = roles
    if observation:
        raw_items = answer.get('selected_observation_explanations')
        raw_items = raw_items if isinstance(raw_items, list) else []
        selected = []
        for metric in observation['metrics']:
            items = [e for e in raw_items if isinstance(e, dict) and e.get('item_id') == metric['item_id']]
            item = items[0] if len(items) == 1 else None
            if item is None or explanation_issues({'selected_observation_explanations':[item]},
                                                  {**observation, 'metrics':[metric]}, safe):
                item = dict(item_id=metric['item_id'], status='unknown', deviation_role='undetermined',
                    supporting_event_ids=[], counter_event_ids=[],
                    explanation='편차 계산값은 보존했지만 AI의 원인 설명이 근거 검증을 통과하지 못해 원인은 확인할 수 없습니다.')
            selected.append(item)
        answer['selected_observation_explanations'] = selected
    if type(answer.get('physical_cause_confirmed')) is not bool:
        answer['physical_cause_confirmed'] = False
    limits = answer.get('limitations')
    answer['limitations'] = [s for s in limits if text_ok(s)][:30] if isinstance(limits, list) else []
    changed = before != answer
    if changed:
        # The global conclusion can depend on the rejected item. Keep local
        # verified findings but do not carry its aggregate certainty forward.
        answer['roles']['cause_status'] = 'unknown'
        answer['physical_cause_confirmed'] = False
        answer['limitations'].append('AI 응답 일부가 필드·원문 근거 검증을 통과하지 못해 해당 항목과 의존 판단을 제외했습니다. 검증된 항목만 표시하는 부분 결과입니다.')
    return {'original_answer': before, 'rejected_lead_ids': sorted(rejected)} if changed else None
