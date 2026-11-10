"""Preserve calculated deviations independently of LLM cause hypotheses."""
from __future__ import annotations

import json
import math
from copy import deepcopy


PROMPT = """
For a selected statistical incident, selected_observation contains authoritative
backend calculations, NOT an established cause. Do not regenerate or change those
facts. Return selected_observation_explanations, one object per metrics.item_id:
{item_id, status: log_supported|possible|unknown,
 deviation_role: possible_cause|possible_consequence|undetermined,
 explanation: Korean string, supporting_event_ids: integer[], counter_event_ids: integer[]}.
Explain WHY THIS metric differs, not merely which nearby ERROR exists. Inspect the
metric's own execution, recorded boundaries, requests/responses, retries, and
recovery/recurrence. An early ABORT can shorten elapsed time as a consequence;
elapsed time after interruption is not successful processing speed. Do not assume
every deviation preceded the failure. Parameter comparisons here are FUNCTION
EXECUTION MEANS, not limits on every individual reading. A returned-to-range
reading alone does not prove recovery of an execution mean or equipment.
log_supported requires raw evidence explicitly supporting the explanation;
possible requires a stated plausible link and its uncertainty. Both must cite
raw evidence for that explanation. item_id binds the explanation to the metric;
its calculation evidence is already preserved by the backend. Repeating the
calculation's boundary IDs in the explanation is not required.
The status is confidence in an explanation of WHY the deviation occurred, NOT
confidence that the measured deviation exists. Merely restating an out-of-range
reading is NOT log_supported or possible. If the only evidence is that reading,
return unknown and undetermined; do not claim it affected a function just because
it occurred inside that function. Investigate independent explanatory evidence.
Time proximity, shared Process, baseline deviation, or an ERROR word alone does
not establish the explanation. Use unknown/undetermined with a concise reason
when evidence is insufficient; never fill that gap with another event's error.
Keep unrelated/recovered warnings separate and cite counter-evidence. Numeric
facts are displayed separately: focus the explanation on the relationship and
limits, without copying numeric values. Physical causes remain unconfirmed unless
the raw evidence establishes them. Cite only raw events in this final input.
Other findings may still describe additional errors, but cannot replace this
required per-metric explanation. Do not copy the selected_observation object.
"""


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _format(value):
    if value is None:
        return '미확인'
    if 0 < abs(value) < 0.000001:
        return f'{value:.6g}'
    return f'{value:,.6f}'.rstrip('0').rstrip('.')


def build_observation(incident):
    recorded = incident.get('selected_rule_observation') or {}
    rule = recorded.get('rule_id')
    if rule not in ('duration_deviation', 'parameter_out_of_range'):
        return None
    metrics, seen = [], set()
    for item in recorded.get('items', []):
        # The same measurement may be joined repeatedly by upstream rules.
        # Only exact duplicate values AND evidence are collapsed.
        identity = json.dumps(item, sort_keys=True)
        if identity in seen:
            continue
        seen.add(identity)
        duration = rule == 'duration_deviation'
        metric = dict(item_id=item.get('_metric_id', f'metric-{len(metrics)+1}'), target=item['item_key'],
            occurrence=item.get('occurrence', 1),
            comparison_scope='elapsed_between_recorded_boundaries' if duration else 'function_execution_mean',
            unit='ms' if duration else item.get('unit', 'unknown'),
            observed=_number(item.get('observed_ms' if duration else 'value')),
            baseline_mean=_number(item.get('mean_ms' if duration else 'mean')),
            baseline_lower=None if duration else _number(item.get('lower')),
            baseline_upper=None if duration else _number(item.get('upper')),
            change_percent=_number(item.get('value')) if duration else None,
            readings=None if duration else item.get('readings'),
            evidence_event_ids=list(dict.fromkeys(item.get('evidence_event_ids', []))),
            evidence_truncated=bool(item.get('evidence_truncated') or item.get('unpositioned_evidence_count')))
        if duration:
            text = (f"{metric['target']} #{metric['occurrence']}: 기록된 시작–종료 시간 "
                    f"{_format(metric['observed'])} ms · 정상 평균 {_format(metric['baseline_mean'])} ms"
                    f" · 편차 {_format(metric['change_percent'])}%")
        else:
            unit = '' if metric['unit'] == 'unknown' else ' '+metric['unit']
            text = (f"{metric['target']} #{metric['occurrence']}: Function 실행 평균 "
                    f"{_format(metric['observed'])}{unit} · 정상 실행 평균 범위 "
                    f"{_format(metric['baseline_lower'])}–{_format(metric['baseline_upper'])}{unit}")
            if metric['unit'] == 'unknown':
                text += ' · 단위 미확인'
        metric['summary'] = text
        metrics.append(metric)
    return dict(rule_id=rule, baseline_id=recorded.get('baseline_id'),
        baseline_version=recorded.get('baseline_version'),
        evidence_event_ids=list(dict.fromkeys(x['event_id'] for x in recorded.get('evidence', []))),
        items_truncated=bool(recorded.get('items_truncated')),
        evidence_truncated=bool(recorded.get('evidence_truncated') or recorded.get('unpositioned_evidence_count')),
        metrics=metrics)


def explanation_issues(answer, observation, visible):
    if observation is None:
        return []
    explanations = answer.get('selected_observation_explanations')
    if not isinstance(explanations, list):
        return ['selected_observation_explanations_required']
    expected = {m['item_id']: m for m in observation['metrics']}
    seen, issues = set(), []
    for item in explanations:
        if not isinstance(item, dict) or not isinstance(item.get('item_id'), str):
            issues.append('selected_explanation_item_invalid')
            continue
        key = item['item_id']
        if key not in expected or key in seen:
            issues.append('selected_explanation_item_unknown_or_duplicate')
            continue
        seen.add(key)
        status = item.get('status')
        if status not in ('log_supported', 'possible', 'unknown'):
            issues.append('selected_explanation_status_invalid')
        if item.get('deviation_role') not in ('possible_cause', 'possible_consequence', 'undetermined'):
            issues.append('selected_deviation_role_invalid')
        if status == 'unknown' and item.get('deviation_role') != 'undetermined':
            issues.append('unknown_explanation_must_have_undetermined_role')
        if not isinstance(item.get('explanation'), str) or not 1 <= len(item['explanation'].strip()) <= 4000:
            issues.append('selected_explanation_text_invalid')
        for field in ('supporting_event_ids', 'counter_event_ids'):
            ids = item.get(field)
            if (not isinstance(ids, list) or len(ids) > 100
                    or any(type(eid) is not int or eid not in visible for eid in ids)):
                issues.append('selected_explanation_citation_invalid')
        support = item.get('supporting_event_ids')
        if status in ('log_supported', 'possible') and not support:
            issues.append('selected_explanation_support_required')
        if numeric_only_explanation(item, expected[key]):
            issues.append(f"{key}: explanation cites only the deviating measurements; cite independent "
                          "explanatory raw evidence or return status unknown and deviation_role undetermined")
    if seen != set(expected):
        issues.append('selected_explanation_metric_coverage_incomplete')
    return sorted(set(issues))


def numeric_only_explanation(explanation, metric):
    support = explanation.get('supporting_event_ids')
    return (metric['comparison_scope'] == 'function_execution_mean'
            and explanation.get('status') in ('log_supported', 'possible')
            and isinstance(support, list) and bool(support)
            and all(type(eid) is int and eid in metric['evidence_event_ids'] for eid in support))


def retain_unexplained_measurements(answer, observation):
    """After one repair, withhold unsupported hypotheses, never lose the facts.

    This conservative rule does not declare the events unrelated. A single raw
    reading may contain further semantics, but needs review before publication
    as an explanation of why that reading changed.
    """
    if observation is None:
        return []
    metrics = {m['item_id']: m for m in observation['metrics']}
    withheld = []
    items = answer.get('selected_observation_explanations')
    for item in items if isinstance(items, list) else []:
        if (not isinstance(item, dict) or not isinstance(item.get('item_id'), str) or item['item_id'] not in metrics
                or not numeric_only_explanation(item, metrics[item['item_id']])):
            continue
        withheld.append(deepcopy(item))
        item.update(status='unknown', deviation_role='undetermined', supporting_event_ids=[],
                    explanation='수치 이탈은 확인되지만, 그 이탈이 생긴 이유를 뒷받침하는 별도 로그 근거를 확보하지 못했습니다.')
    return withheld


def align_deviation_conclusion(result):
    observation = result.get('selected_observation')
    if observation is None:
        return
    answer = result['answer']
    explanations = answer.get('selected_observation_explanations') or []
    if not isinstance(explanations, list):
        explanations = []
    supported = [e for e in explanations if isinstance(e, dict) and e.get('status') in ('log_supported','possible')]
    result['pre_selected_observation_conclusion'] = dict(
        cause_status=answer.get('roles', {}).get('cause_status'),
        cause_candidates=deepcopy(answer.get('cause_candidates', [])))
    answer.setdefault('roles', {})['cause_status'] = (
        'direct_log_evidence' if any(e['status']=='log_supported' for e in supported)
        else 'plausible' if supported else 'unknown')
    if not supported:
        answer['physical_cause_confirmed'] = False
    support_ids = {eid for e in supported for eid in e.get('supporting_event_ids', []) if type(eid) is int}
    # Keep other errors in findings/sources, but do not promote them to causes
    # of the selected deviation without its explanatory link.
    answer['cause_candidates'] = [c for c in answer.get('cause_candidates', [])
                                  if c.get('lead_event_id') in support_ids]


def referenced_ids(observation, explanations):
    if observation is None:
        return []
    ids = list(observation['evidence_event_ids'])
    for metric in observation['metrics']:
        ids.extend(metric['evidence_event_ids'])
    for item in explanations if isinstance(explanations, list) else []:
        if isinstance(item, dict):
            for key in ('supporting_event_ids', 'counter_event_ids'):
                if isinstance(item.get(key), list):
                    ids.extend(item[key])
    return ids
